"""Administration handlers: modules, invitations, groups, users, CSV import.

Every action checks permissions server-side via :func:`require_permission`;
the ``ErrorHandlerMiddleware`` turns a ``PermissionDeniedError`` into a friendly
reply, so handlers stay declarative.
"""

from __future__ import annotations

import csv
import io
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message

from app.admin.keyboards import admin_menu_keyboard
from app.core.authorization import has_permission
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.core.modules.registry import module_registry
from app.core.permissions.constants import Permissions, Roles
from app.groups.services import GroupService
from app.shared.keyboards import grid
from app.users.repositories import InvitationRepository, UserRepository
from app.users.schemas import UserImportRow
from app.users.services import UserService

router = Router(name="admin")

user_service = UserService()
group_service = GroupService()


async def require_permission(session: Any, user: Any, code: str) -> None:
    if user.is_superadmin or await has_permission(session, user, code):
        return
    raise PermissionDeniedError()


# --- entry point -----------------------------------------------------------------


@router.message(Command("admin"))
async def on_admin(message: Message, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.MODULE_MANAGE)
    await message.answer("🛠 <b>Админ-панель</b>", reply_markup=admin_menu_keyboard())


@router.callback_query(F.data == "admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.MODULE_MANAGE)
    await query.message.edit_text("🛠 <b>Админ-панель</b>", reply_markup=admin_menu_keyboard())
    await query.answer()


# --- module management --------------------------------------------------------------


async def _modules_text_and_keyboard(session: Any) -> tuple[str, Any]:
    enabled = await module_registry.get_enabled_names(session)
    lines = ["🧩 <b>Модули</b>", ""]
    buttons: list[tuple[str, str]] = []
    for module in module_registry.all():
        state = "✅ включён" if module.name in enabled else "⭕ отключён"
        lines.append(f"{module.title} — {state}")
        action = "отключить" if module.name in enabled else "включить"
        buttons.append((f"{'⭕' if module.name in enabled else '✅'} {action} {module.title}",
                        f"module:toggle:{module.name}"))
    buttons.append(("◀️ Назад", "admin:menu"))
    return "\n".join(lines), grid(buttons, columns=1)


@router.callback_query(F.data == "admin:modules")
async def on_modules(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.MODULE_MANAGE)
    text, kb = await _modules_text_and_keyboard(session)
    await query.message.edit_text(text, reply_markup=kb)
    await query.answer()


@router.callback_query(F.data.startswith("module:toggle:"))
async def on_module_toggle(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.MODULE_MANAGE)
    name = query.data.split(":", 2)[2]
    enabled = await module_registry.get_enabled_names(session)
    await module_registry.set_enabled(session, name, name not in enabled)
    await session.commit()
    text, kb = await _modules_text_and_keyboard(session)
    await query.message.edit_text(text, reply_markup=kb)
    await query.answer(f"Модуль {name} {'включён' if name not in enabled else 'отключён'}")


# --- invitations ---------------------------------------------------------------------


@router.message(Command("invite"))
async def on_invite(
    message: Message, command: CommandObject, session: Any, user: Any, bot: Any
) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    args = (command.args or "").split()
    role_name = args[0] if args else Roles.USER
    invitation = await user_service.create_invitation(
        session, created_by=user.id, role_name=role_name
    )
    me = await bot.get_me()
    link = f"https://t.me/{me.username}?start=invite_{invitation.token}" if me.username else ""
    await message.answer(
        "✉️ <b>Приглашение создано</b>\n\n"
        f"Код: <code>{invitation.token}</code>\n"
        f"Роль: {invitation.role.title}\n"
        + (f"Ссылка: {link}\n" if link else "")
        + "Пользователь вводит /start с этим кодом, либо переходит по ссылке."
    )


@router.message(Command("invites"))
async def on_invites(message: Message, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    invites = await InvitationRepository.list_invitations(session)
    if not invites:
        await message.answer("Нет созданных приглашений.")
        return
    lines = ["✉️ <b>Приглашения</b>", ""]
    for inv in invites:
        state = "✅" if inv.is_active and not inv.is_expired and not inv.is_consumed else "⭕"
        lines.append(f"{state} <code>{inv.token}</code> — {inv.role.title} "
                     f"({inv.uses}/{inv.max_uses})")
    await message.answer("\n".join(lines))


# --- groups ----------------------------------------------------------------------------


@router.message(Command("addgroup"))
async def on_add_group(message: Message, command: CommandObject, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.GROUP_MANAGE)
    name = (command.args or "").strip()
    if not name:
        raise ValidationError("Укажите название группы: /addgroup 211")
    group = await group_service.create_group(session, name=name, actor_id=user.id)
    await message.answer(f"✅ Группа <b>{group.name}</b> создана.")


@router.message(Command("groups"))
async def on_groups(message: Message, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.GROUP_MANAGE)
    groups = await group_service.repo.list_groups(session)
    if not groups:
        await message.answer("Группы не созданы. Создайте: /addgroup <имя>")
        return
    lines = ["👥 <b>Группы</b>", ""]
    for group in groups:
        lines.append(f"{group.id}. {group.name}")
    await message.answer("\n".join(lines))


@router.message(Command("addmember"))
async def on_add_member(message: Message, command: CommandObject, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.GROUP_MANAGE)
    args = (command.args or "").split()
    if len(args) < 2:
        raise ValidationError("Использование: /addmember <group_id> <telegram_id>")
    group_id, tg_id = int(args[0]), int(args[1])
    target = await UserRepository.get_by_telegram_id(session, tg_id)
    if target is None:
        raise ValidationError("Пользователь не найден (сначала он должен запустить бота).")
    await group_service.add_member(session, group_id, target.id, actor_id=user.id)
    await message.answer(f"✅ Пользователь {target.full_name} добавлен в группу.")


# --- users -------------------------------------------------------------------------------


@router.message(Command("block"))
async def on_block(message: Message, command: CommandObject, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    tg_id = int((command.args or "").strip())
    target = await UserRepository.get_by_telegram_id(session, tg_id)
    if target is None:
        raise ValidationError("Пользователь не найден.")
    await user_service.set_blocked(session, target, True, actor_id=user.id)
    await session.commit()
    await message.answer(f"⛔ Пользователь {target.full_name} заблокирован.")


@router.message(Command("unblock"))
async def on_unblock(message: Message, command: CommandObject, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    tg_id = int((command.args or "").strip())
    target = await UserRepository.get_by_telegram_id(session, tg_id)
    if target is None:
        raise ValidationError("Пользователь не найден.")
    await user_service.set_blocked(session, target, False, actor_id=user.id)
    await session.commit()
    await message.answer(f"✅ Пользователь {target.full_name} разблокирован.")


@router.message(Command("users"))
async def on_users(message: Message, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    users = await UserRepository.list_users(session, limit=50)
    total = await UserRepository.count(session)
    lines = [f"👤 <b>Пользователи</b> (показано {len(users)} из {total})", ""]
    for u in users:
        flag = "⛔" if u.is_blocked else "✅"
        lines.append(f"{flag} <code>{u.telegram_id}</code> {u.full_name}")
    await message.answer("\n".join(lines))


# --- CSV import (send a .csv document to the bot) ------------------------------------------


@router.message(F.document)
async def on_csv_document(message: Message, session: Any, user: Any, bot: Any) -> None:
    await require_permission(session, user, Permissions.USER_IMPORT)
    document = message.document
    if not (document.file_name or "").lower().endswith(".csv"):
        await message.answer("📄 Отправьте файл в формате CSV для импорта пользователей.")
        return

    data = await bot.download(document)
    text = data.read().decode("utf-8-sig")
    rows = [
        UserImportRow.from_mapping(row)
        for row in csv.DictReader(io.StringIO(text))
        if row
    ]
    if not rows:
        raise ValidationError("CSV-файл пуст или не содержит данных.")

    result = await user_service.import_users_csv(session, rows, actor_id=user.id)
    await message.answer(
        "📥 <b>Импорт завершён</b>\n\n"
        f"Создано: {result.created}\n"
        f"Обновлено: {result.updated}\n"
        f"Пропущено: {result.skipped}\n"
        + (f"Ошибки: {', '.join(result.errors[:5])}" if result.errors else "")
    )


# --- list placeholder for the admin menu buttons -------------------------------------------

@router.callback_query(F.data == "admin:invitations")
async def on_invitations_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    invites = await InvitationRepository.list_invitations(session, limit=20)
    lines = ["✉️ <b>Приглашения</b>", ""] if invites else ["✉️ Нет приглашений.", ""]
    for inv in invites:
        lines.append(f"<code>{inv.token}</code> — {inv.role.title} ({inv.uses}/{inv.max_uses})")
    lines.append("\nСоздать: /invite [роль]")
    await query.message.edit_text("\n".join(lines), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(F.data == "admin:groups")
async def on_groups_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.GROUP_MANAGE)
    groups = await group_service.repo.list_groups(session, limit=30)
    lines = ["👥 <b>Группы</b>", ""] if groups else ["👥 Группы не созданы.", ""]
    for group in groups:
        lines.append(f"{group.id}. {group.name}")
    lines.append("\nСоздать: /addgroup <имя>")
    await query.message.edit_text("\n".join(lines), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(F.data == "admin:users")
async def on_users_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await require_permission(session, user, Permissions.USER_MANAGE)
    total = await UserRepository.count(session)
    await query.message.edit_text(
        f"👤 Всего пользователей: <b>{total}</b>\n\n"
        "Список: /users\nБлокировка: /block <tg_id>\n"
        "Разблокировка: /unblock <tg_id>\nИмпорт: отправьте CSV-файл.",
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()
