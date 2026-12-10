"""Schedule changes Telegram handlers.

Business logic lives in :class:`~app.modules.schedule_changes.services.ScheduleChangeService`;
handlers parse input, manage FSM state and format replies.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.core.authorization import has_permission
from app.core.config import settings
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.groups.models import Group, GroupMember
from app.groups.repositories import GroupRepository
from app.modules.schedule.models import Schedule
from app.modules.schedule.repositories import ScheduleRepository
from app.modules.schedule_changes.keyboards import (
    admin_menu_keyboard,
    back_to_admin_keyboard,
    change_list_keyboard,
    change_type_keyboard,
    confirm_keyboard,
    groups_keyboard,
    user_menu_keyboard,
)
from app.modules.schedule_changes.models import ChangeType, ScheduleChange
from app.modules.schedule_changes.repositories import ScheduleChangeRepository
from app.modules.schedule_changes.services import (
    ChangeStatus,
    schedule_change_service,
)
from app.modules.schedule_changes.texts import (
    change_detail,
    change_notification_text,
    change_summary,
    format_dt,
    history_entry_text,
)
from app.shared.keyboards import grid
from app.users.models import User

router = Router(name="schedule_changes")


class CreateChangeForm(StatesGroup):
    change_type = State()
    title = State()
    description = State()
    original_lesson = State()
    starts_at = State()
    ends_at = State()
    location = State()
    teacher = State()
    subject = State()
    groups = State()
    comment = State()
    is_urgent = State()
    confirm = State()


class ViewChangeForm(StatesGroup):
    viewing = State()


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "schedule_changes.manage"):
        return
    raise PermissionDeniedError()


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "schedule_changes:menu")
async def on_user_menu(query: CallbackQuery) -> None:
    await query.message.edit_text(
        "🔔 <b>Изменения расписания</b>", reply_markup=user_menu_keyboard()
    )
    await query.answer()


@router.message(Command("schedule_changes"))
async def on_schedule_changes_command(message: Message) -> None:
    await message.answer(
        "🔔 <b>Изменения расписания</b>", reply_markup=user_menu_keyboard()
    )


@router.callback_query(F.data == "schedule_changes:my")
async def on_my_changes(query: CallbackQuery, session: Any, user: Any) -> None:
    changes = await ScheduleChangeRepository.list_for_user(session, user.id)
    if not changes:
        await query.message.edit_text(
            "Нет опубликованных изменений для ваших групп. 🎉",
            reply_markup=user_menu_keyboard(),
        )
        await query.answer()
        return
    lines = ["🔔 <b>Ваши изменения расписания</b>", ""]
    buttons: list[tuple[str, str]] = []
    for c in changes:
        lines.append(change_summary(c))
        lines.append("")
        buttons.append((f"👁 {c.title}", f"schedule_changes:view:{c.id}"))
    buttons.append(("◀️ Назад", "schedule_changes:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data.startswith("schedule_changes:view:"))
async def on_change_view(query: CallbackQuery, session: Any, user: Any) -> None:
    change_id = int(query.data.split(":")[2])
    change = await ScheduleChangeRepository.get(session, change_id)
    if change is None:
        await query.answer("Изменение не найдено.", show_alert=True)
        return
    # Check access: user must be in one of the change's groups or be admin.
    is_admin = user.is_superadmin or await has_permission(session, user, "schedule_changes.manage")
    if not is_admin:
        user_group_ids = {
            gm.group_id
            for gm in (
                await session.execute(
                    select(GroupMember).where(GroupMember.user_id == user.id)
                )
            ).scalars().all()
        }
        change_group_ids = {g.id for g in change.groups}
        if not (user_group_ids & change_group_ids):
            await query.answer("У вас нет доступа к этому изменению.", show_alert=True)
            return
    text = change_detail(change)
    buttons: list[tuple[str, str]] = []
    buttons.append(("◀️ Назад", "schedule_changes:my"))
    await query.message.edit_text(text, reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# Admin menu
# ===========================================================================


@router.callback_query(F.data == "schedule_changes:admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    await query.message.edit_text(
        "🔔 <b>Изменения расписания — администрирование</b>",
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()


@router.message(Command("schedule_change"))
async def on_schedule_change_command(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    await _start_create(message, state)


async def _start_create(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(CreateChangeForm.change_type)
    text = (
        "➕ <b>Создание изменения расписания</b>\n\n"
        "Шаг 1/11. Выберите тип изменения."
    )
    if isinstance(target, Message):
        await target.answer(text, reply_markup=change_type_keyboard())
    else:
        await target.message.edit_text(text, reply_markup=change_type_keyboard())
        await target.answer()


@router.callback_query(F.data == "schedule_changes:admin:create")
async def on_admin_create(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    await _start_create(query, state)


@router.callback_query(
    CreateChangeForm.change_type, F.data.startswith("schedule_changes:fsm:type:")
)
async def step_change_type(query: CallbackQuery, state: FSMContext) -> None:
    code = query.data.split(":")[3]
    try:
        ChangeType(code)
    except ValueError:
        await query.answer("Неверный тип изменения.", show_alert=True)
        return
    await state.update_data(change_type=code)
    await state.set_state(CreateChangeForm.title)
    await query.message.edit_text(
        f"Шаг 2/11. Введите название изменения (тип: <b>{ChangeType(code)}</b>)."
    )
    await query.answer()


@router.message(CreateChangeForm.title)
async def step_title(message: Message, state: FSMContext) -> None:
    if message.text:
        await state.update_data(title=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateChangeForm.description)
    await message.answer("Шаг 3/11. Введите описание изменения.")


@router.message(CreateChangeForm.description)
async def step_description(message: Message, state: FSMContext) -> None:
    if message.text:
        await state.update_data(description=message.text.strip())
    await state.set_state(CreateChangeForm.original_lesson)
    await message.answer(
        "Шаг 4/11. Введите ID исходного занятия (или «-», если это внеплановое занятие)."
    )


@router.message(CreateChangeForm.original_lesson)
async def step_original_lesson(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text != "-":
        try:
            await state.update_data(original_schedule_id=int(text))
        except ValueError:
            await message.answer("Неверный ID. Введите число или «-».")
            return
    await state.set_state(CreateChangeForm.starts_at)
    await message.answer(
        "Шаг 5/11. Введите дату и время начала в формате ГГГГ-ММ-ДД ЧЧ:ММ."
    )


@router.message(CreateChangeForm.starts_at)
async def step_starts_at(message: Message, state: FSMContext) -> None:
    try:
        dt = datetime.strptime((message.text or "").strip(), "%Y-%m-%d %H:%M")
        await state.update_data(starts_at=dt.replace(tzinfo=settings.tz))
    except ValueError:
        await message.answer("Неверный формат. Используйте ГГГГ-ММ-ДД ЧЧ:ММ.")
        return
    await state.set_state(CreateChangeForm.ends_at)
    await message.answer(
        "Шаг 6/11. Введите дату и время окончания в формате ГГГГ-ММ-ДД ЧЧ:ММ."
    )


@router.message(CreateChangeForm.ends_at)
async def step_ends_at(message: Message, state: FSMContext) -> None:
    try:
        dt = datetime.strptime((message.text or "").strip(), "%Y-%m-%d %H:%M")
        await state.update_data(ends_at=dt.replace(tzinfo=settings.tz))
    except ValueError:
        await message.answer("Неверный формат. Используйте ГГГГ-ММ-ДД ЧЧ:ММ.")
        return
    await state.set_state(CreateChangeForm.location)
    await message.answer("Шаг 7/11. Введите аудиторию (или «-»).")


@router.message(CreateChangeForm.location)
async def step_location(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(location=message.text.strip())
    await state.set_state(CreateChangeForm.teacher)
    await message.answer("Шаг 8/11. Введите преподавателя (или «-»).")


@router.message(CreateChangeForm.teacher)
async def step_teacher(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(teacher=message.text.strip())
    await state.set_state(CreateChangeForm.subject)
    await message.answer("Шаг 9/11. Введите предмет (или «-»).")


@router.message(CreateChangeForm.subject)
async def step_subject(message: Message, session: Any, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(subject=message.text.strip())
    await state.set_state(CreateChangeForm.groups)
    data = await state.get_data()
    await message.answer(
        "Шаг 10/11. Выберите группы (нажмите для выбора/снятия, затем «Готово»):",
        reply_markup=await _groups_keyboard(session, data.get("group_ids", [])),
    )


async def _groups_keyboard(session: Any, selected: list[int]) -> Any:
    groups = await GroupRepository.list_groups(session)
    selected_set = set(selected or [])
    buttons = [
        (f"{'✅' if g.id in selected_set else '⭕'} {g.name}", f"schedule_changes:fsm:group:{g.id}")
        for g in groups
    ]
    buttons.append(("✅ Готово", "schedule_changes:fsm:groups_done"))
    return grid(buttons, columns=1)


@router.callback_query(CreateChangeForm.groups, F.data.startswith("schedule_changes:fsm:group:"))
async def step_groups_toggle(query: CallbackQuery, session: Any, state: FSMContext) -> None:
    group_id = int(query.data.split(":")[3])
    data = await state.get_data()
    selected = set(data.get("group_ids", []))
    selected.symmetric_difference_update({group_id})
    await state.update_data(group_ids=sorted(selected))
    await query.message.edit_reply_markup(
        reply_markup=await _groups_keyboard(session, sorted(selected))
    )
    await query.answer()


@router.callback_query(CreateChangeForm.groups, F.data == "schedule_changes:fsm:groups_done")
async def step_groups_done(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CreateChangeForm.comment)
    await query.message.edit_text("Шаг 11/11. Введите комментарий администратора (или «-»).")
    await query.answer()


@router.message(CreateChangeForm.comment)
async def step_comment(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(comment=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateChangeForm.is_urgent)
    await message.answer("Пометить изменение как срочное? (да/нет)")


@router.message(CreateChangeForm.is_urgent)
async def step_is_urgent(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip().lower()
    is_urgent = text in ("да", "yes", "y", "1", "true")
    await state.update_data(is_urgent=is_urgent)
    data = await state.get_data()
    await state.set_state(CreateChangeForm.confirm)
    summary = await _summary_text(data)
    await message.answer(
        "📋 <b>Проверьте сводку изменения</b>\n\n" + summary + "\nОпубликовать?",
        reply_markup=confirm_keyboard(),
    )


@router.callback_query(CreateChangeForm.confirm, F.data == "schedule_changes:fsm:publish")
async def step_publish(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    try:
        change = await schedule_change_service.create_change(
            session,
            change_type=data.get("change_type", ChangeType.OTHER),
            title=data.get("title", ""),
            description=data.get("description", ""),
            group_ids=data.get("group_ids", []),
            created_by=user.id,
            original_schedule_id=data.get("original_schedule_id"),
            starts_at=data.get("starts_at"),
            ends_at=data.get("ends_at"),
            location=data.get("location"),
            teacher=data.get("teacher"),
            subject=data.get("subject"),
            comment=data.get("comment"),
            is_urgent=data.get("is_urgent", False),
            status="published",
        )
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await query.message.edit_text(
        "✅ Изменение опубликовано:\n\n" + change_detail(change),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer("Изменение опубликовано.")


@router.callback_query(F.data == "schedule_changes:fsm:cancel")
async def step_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text(
        "Создание изменения отменено.", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


# ===========================================================================
# Admin: list, history
# ===========================================================================


@router.callback_query(F.data == "schedule_changes:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    changes = await ScheduleChangeRepository.list_changes(session, limit=50)
    if not changes:
        await query.message.edit_text(
            "Нет изменений.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"{c.title[:40]}", f"schedule_changes:view:{c.id}") for c in changes]
    buttons.append(("◀️ Назад", "schedule_changes:admin:menu"))
    await query.message.edit_text(
        "📋 <b>Все изменения</b>", reply_markup=change_list_keyboard(
            [(c.id, c.title) for c in changes], back_callback="schedule_changes:admin:menu"
        )
    )
    await query.answer()


@router.callback_query(F.data == "schedule_changes:admin:urgent")
async def on_admin_urgent(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    changes = await ScheduleChangeRepository.list_changes(session, is_urgent=True, limit=50)
    if not changes:
        await query.message.edit_text(
            "Нет срочных изменений.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"🚨 {c.title[:40]}", f"schedule_changes:view:{c.id}") for c in changes]
    buttons.append(("◀️ Назад", "schedule_changes:admin:menu"))
    await query.message.edit_text(
        "⚠️ <b>Срочные изменения</b>",
        reply_markup=change_list_keyboard(
            [(c.id, f"🚨 {c.title}") for c in changes],
            back_callback="schedule_changes:admin:menu",
        ),
    )
    await query.answer()


@router.callback_query(F.data == "schedule_changes:admin:history")
async def on_admin_history(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    # Show history for the most recent lessons
    changes = await ScheduleChangeRepository.list_changes(session, limit=10)
    if not changes:
        await query.message.edit_text(
            "Нет истории изменений.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📜 <b>История изменений</b>", ""]
    for c in changes:
        lines.append(f"• {c.title} — {c.change_type} — {format_dt(c.created_at)}")
    buttons = [("◀️ Назад", "schedule_changes:admin:menu")]
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# Helpers
# ===========================================================================


async def _summary_text(data: dict) -> str:
    starts_at = data.get("starts_at")
    ends_at = data.get("ends_at")
    start_str = format_dt(starts_at) if starts_at else "—"
    end_str = format_dt(ends_at) if ends_at else "—"
    groups_count = len(data.get("group_ids", []))
    return (
        f"Тип: {data.get('change_type', '')}\n"
        f"Название: <b>{data.get('title', '')}</b>\n"
        f"Описание: {data.get('description', '') or '—'}\n"
        f"Исходное занятие: {data.get('original_schedule_id') or '—'}\n"
        f"Начало: {start_str}\n"
        f"Окончание: {end_str}\n"
        f"Аудитория: {data.get('location') or '—'}\n"
        f"Преподаватель: {data.get('teacher') or '—'}\n"
        f"Предмет: {data.get('subject') or '—'}\n"
        f"Групп: {groups_count}\n"
        f"Комментарий: {data.get('comment') or '—'}\n"
        f"Срочное: {'Да' if data.get('is_urgent') else 'Нет'}"
    )
