"""User-facing Telegram handlers (registration, profile, main menu).

Business logic lives in :class:`~app.users.services.UserService`; these
handlers only parse input, call services and format replies.
"""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, Message

from app.bot.menu import PROFILE_CALLBACK, SETTINGS_CALLBACK, build_main_menu
from app.core.exceptions import AppError
from app.users.services import UserService

router = Router(name="users")

user_service = UserService()


@router.message(CommandStart())
async def on_start(
    message: Message, command: CommandObject, session: Any, user: Any
) -> None:
    tg = message.from_user
    user, created = await user_service.register_or_update(
        session,
        telegram_id=tg.id,
        username=tg.username,
        first_name=tg.first_name or "",
        last_name=tg.last_name,
    )

    lines = [
        "👋 Добро пожаловать в KURSANT BOT!",
        f"Вы зарегистрированы как: {user.full_name}.",
        "Выберите раздел в меню ниже.",
    ]

    # Deep-link invitation: /start invite_<token>
    if command.args and command.args.startswith("invite_"):
        token = command.args.removeprefix("invite_")
        try:
            invitation = await user_service.redeem_invitation(session, user, token)
            lines.append(f"✅ Приглашение принято. Роль: {invitation.role.title}.")
        except AppError as exc:
            lines.append(f"⚠️ {exc.user_message}")

    await message.answer("\n".join(lines), reply_markup=await build_main_menu(session, user))


@router.message(Command("menu"))
async def on_menu(message: Message, session: Any, user: Any) -> None:
    await message.answer("📱 Главное меню:", reply_markup=await build_main_menu(session, user))


@router.message(Command("profile"))
async def on_profile(message: Message, session: Any, user: Any) -> None:
    await message.answer(_profile_text(user), reply_markup=await build_main_menu(session, user))


@router.message(Command("help"))
async def on_help(message: Message) -> None:
    await message.answer(
        "ℹ️ <b>KURSANT BOT</b> — платформа для курсантов и сотрудников.\n\n"
        "Используйте /menu для открытия главного меню.\n"
        "По вопросам доступа обращайтесь к администратору.",
    )


@router.callback_query(F.data == PROFILE_CALLBACK)
async def on_profile_callback(query: CallbackQuery, session: Any, user: Any) -> None:
    await query.message.edit_text(
        _profile_text(user), reply_markup=await build_main_menu(session, user)
    )
    await query.answer()


@router.callback_query(F.data == SETTINGS_CALLBACK)
async def on_settings_callback(query: CallbackQuery, user: Any) -> None:
    await query.message.edit_text(
        "⚙️ <b>Настройки</b>\n\n"
        f"Часовой пояс: <code>{user.timezone}</code>\n"
        "Дополнительные настройки появятся в следующих этапах.",
    )
    await query.answer()


def _profile_text(user: Any) -> str:
    roles = ", ".join(r.title for r in user.roles) or "—"
    status = "⛔ заблокирован" if user.is_blocked else "✅ активен"
    return (
        "👤 <b>Мой профиль</b>\n\n"
        f"Имя: {user.full_name}\n"
        f"Telegram ID: <code>{user.telegram_id}</code>\n"
        f"Логин: @{user.username or '—'}\n"
        f"Роли: {roles}\n"
        f"Статус: {status}"
    )
