"""Schedule Telegram handlers: user menu, admin menu, create/edit/cancel/publish/copy.

Business logic lives in :class:`~app.modules.schedule.services.ScheduleService`;
these handlers parse input and format replies. Permission checks are server-side
via :func:`_require_manage`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from app.core.authorization import has_permission
from app.core.config import settings
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.groups.repositories import GroupRepository
from app.modules.schedule.enums import ScheduleType
from app.modules.schedule.keyboards import (
    admin_menu_keyboard,
    back_to_admin_keyboard,
    user_menu_keyboard,
)
from app.modules.schedule.models import Schedule
from app.modules.schedule.repositories import ScheduleRepository
from app.modules.schedule.services import ScheduleConflictError, schedule_service
from app.modules.schedule.texts import schedule_detail, schedule_summary
from app.shared.keyboards import grid

router = Router(name="schedule")


class CreateScheduleForm(StatesGroup):
    title = State()
    subject = State()
    schedule_type = State()
    date = State()
    start_time = State()
    end_time = State()
    location = State()
    teacher = State()
    groups = State()
    note = State()
    confirm = State()


class CopyScheduleForm(StatesGroup):
    new_date = State()
    new_start_time = State()
    new_end_time = State()
    confirm = State()


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "schedule.manage"):
        return
    raise PermissionDeniedError()


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "schedule:menu")
async def on_user_menu(query: CallbackQuery) -> None:
    await query.message.edit_text("📚 <b>Расписание</b>", reply_markup=user_menu_keyboard())
    await query.answer()


@router.message(Command("schedule"))
async def on_schedule_command(message: Message) -> None:
    await message.answer("📚 <b>Расписание</b>", reply_markup=user_menu_keyboard())


@router.callback_query(F.data == "schedule:today")
async def on_today(query: CallbackQuery, session: Any, user: Any) -> None:
    today = datetime.now(settings.tz).date()
    start = datetime.combine(today, time.min, tzinfo=settings.tz)
    end = datetime.combine(today, time.max, tzinfo=settings.tz)
    schedules = await ScheduleRepository.list_for_user(
        session, user.id, from_date=start, to_date=end
    )
    if not schedules:
        await query.message.edit_text(
            "На сегодня занятий нет. 🎉", reply_markup=user_menu_keyboard()
        )
        await query.answer()
        return
    lines = [f"📅 <b>Занятия на сегодня ({today:%d.%m.%Y})</b>", ""]
    buttons: list[tuple[str, str]] = []
    for s in schedules:
        lines.append(schedule_summary(s))
        lines.append("")
        buttons.append((f"👁 {s.title}", f"schedule:view:{s.id}"))
    buttons.append(("◀️ Назад", "schedule:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "schedule:tomorrow")
async def on_tomorrow(query: CallbackQuery, session: Any, user: Any) -> None:
    tomorrow = datetime.now(settings.tz).date() + timedelta(days=1)
    start = datetime.combine(tomorrow, time.min, tzinfo=settings.tz)
    end = datetime.combine(tomorrow, time.max, tzinfo=settings.tz)
    schedules = await ScheduleRepository.list_for_user(
        session, user.id, from_date=start, to_date=end
    )
    if not schedules:
        await query.message.edit_text(
            f"На завтра ({tomorrow:%d.%m.%Y}) занятий нет. 🎉",
            reply_markup=user_menu_keyboard(),
        )
        await query.answer()
        return
    lines = [f"📆 <b>Занятия на завтра ({tomorrow:%d.%m.%Y})</b>", ""]
    buttons: list[tuple[str, str]] = []
    for s in schedules:
        lines.append(schedule_summary(s))
        lines.append("")
        buttons.append((f"👁 {s.title}", f"schedule:view:{s.id}"))
    buttons.append(("◀️ Назад", "schedule:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "schedule:week")
async def on_week(query: CallbackQuery, session: Any, user: Any) -> None:
    today = datetime.now(settings.tz).date()
    start = datetime.combine(today, time.min, tzinfo=settings.tz)
    end = datetime.combine(today + timedelta(days=6), time.max, tzinfo=settings.tz)
    schedules = await ScheduleRepository.list_for_user(
        session, user.id, from_date=start, to_date=end
    )
    if not schedules:
        await query.message.edit_text(
            "На этой неделе занятий нет. 🎉", reply_markup=user_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📆 <b>Занятия на неделю</b>", ""]
    buttons: list[tuple[str, str]] = []
    for s in schedules:
        lines.append(schedule_summary(s))
        lines.append("")
        buttons.append((f"👁 {s.title}", f"schedule:view:{s.id}"))
    buttons.append(("◀️ Назад", "schedule:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "schedule:all")
async def on_all(query: CallbackQuery, session: Any, user: Any) -> None:
    schedules = await ScheduleRepository.list_for_user(session, user.id, limit=50)
    if not schedules:
        await query.message.edit_text("Занятий нет.", reply_markup=user_menu_keyboard())
        await query.answer()
        return
    lines = ["📋 <b>Все занятия</b>", ""]
    buttons: list[tuple[str, str]] = []
    for s in schedules:
        lines.append(schedule_summary(s))
        lines.append("")
        buttons.append((f"👁 {s.title}", f"schedule:view:{s.id}"))
    buttons.append(("◀️ Назад", "schedule:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data.startswith("schedule:view:"))
async def on_schedule_view(query: CallbackQuery, session: Any, user: Any) -> None:
    schedule_id = int(query.data.split(":")[2])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    is_admin = user.is_superadmin or await has_permission(session, user, "schedule.manage")
    text = schedule_detail(schedule)
    buttons: list[tuple[str, str]] = []
    if is_admin and not schedule.is_cancelled:
        if not schedule.is_published:
            buttons.append(("🔔 Опубликовать", f"schedule:admin:publish:{schedule.id}"))
        buttons.append(("✏️ Изменить", f"schedule:edit:{schedule.id}"))
        buttons.append(("⛔ Отменить", f"schedule:admin:cancel:{schedule.id}"))
        buttons.append(("🗑 Удалить", f"schedule:admin:delete:{schedule.id}"))
        buttons.append(("📋 Копировать", f"schedule:admin:copy:{schedule.id}"))
    buttons.append(("◀️ Назад", "schedule:menu"))
    await query.message.edit_text(text, reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# Admin menu
# ===========================================================================


@router.callback_query(F.data == "schedule:admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    await query.message.edit_text(
        "📚 <b>Расписание — администрирование</b>", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.message(Command("newschedule"))
async def on_newschedule_command(
    message: Message, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    await _start_create(message, state)


async def _start_create(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(CreateScheduleForm.title)
    text = "➕ <b>Создание занятия</b>\n\nШаг 1/10. Введите название занятия."
    if isinstance(target, Message):
        await target.answer(text)
    else:
        await target.message.edit_text(text)
        await target.answer()


@router.callback_query(F.data == "schedule:admin:create")
async def on_admin_create(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    await _start_create(query, state)


@router.callback_query(F.data == "schedule:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, limit=50)
    await _render_admin_list(query, "📋 Все занятия", schedules)


@router.callback_query(F.data == "schedule:admin:today")
async def on_admin_today(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    today = datetime.now(settings.tz).date()
    start = datetime.combine(today, time.min, tzinfo=settings.tz)
    end = datetime.combine(today, time.max, tzinfo=settings.tz)
    schedules = await ScheduleRepository.list_schedules(session, from_date=start, to_date=end)
    await _render_admin_list(query, f"📅 Занятия на сегодня ({today:%d.%m.%Y})", schedules)


@router.callback_query(F.data == "schedule:admin:week")
async def on_admin_week(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    today = datetime.now(settings.tz).date()
    start = datetime.combine(today, time.min, tzinfo=settings.tz)
    end = datetime.combine(today + timedelta(days=6), time.max, tzinfo=settings.tz)
    schedules = await ScheduleRepository.list_schedules(session, from_date=start, to_date=end)
    await _render_admin_list(query, f"🗓 Занятия на неделю ({today:%d.%m.%Y})", schedules)


@router.callback_query(F.data == "schedule:admin:publish")
async def on_admin_publish_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, include_cancelled=False, limit=50)
    drafts = [s for s in schedules if not s.is_published]
    if not drafts:
        await query.message.edit_text(
            "Нет неопубликованных занятий.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"🔔 {d.title}", f"schedule:admin:publish:{d.id}") for d in drafts]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите занятие для публикации:", reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:admin:publish:"))
async def on_publish_schedule(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedule_id = int(query.data.split(":")[3])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    try:
        schedule = await schedule_service.publish_schedule(session, schedule, actor_id=user.id)
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await query.message.edit_text(
        "✅ Занятие опубликовано:\n\n" + schedule_detail(schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer("Занятие опубликовано.")


@router.callback_query(F.data == "schedule:admin:cancel")
async def on_admin_cancel_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, include_cancelled=False, limit=50)
    if not schedules:
        await query.message.edit_text(
            "Нет занятий для отмены.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"⛔ {s.title}", f"schedule:admin:cancel:{s.id}") for s in schedules]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите занятие для отмены:", reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:admin:cancel:"))
async def on_cancel_schedule(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedule_id = int(query.data.split(":")[3])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    try:
        schedule = await schedule_service.cancel_schedule(
            session, schedule, actor_id=user.id
        )
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await query.message.edit_text(
        "⛔ Занятие отменено:\n\n" + schedule_detail(schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer("Занятие отменено.")


@router.callback_query(F.data == "schedule:admin:delete")
async def on_admin_delete_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, include_cancelled=False, limit=50)
    if not schedules:
        await query.message.edit_text(
            "Нет занятий для удаления.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"🗑 {s.title}", f"schedule:admin:delete:{s.id}") for s in schedules]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите занятие для удаления:", reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:admin:delete:"))
async def on_delete_schedule(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedule_id = int(query.data.split(":")[3])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    try:
        schedule = await schedule_service.delete_schedule(
            session, schedule, actor_id=user.id
        )
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await query.message.edit_text(
        "🗑 Занятие удалено:\n\n" + schedule_detail(schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer("Занятие удалено.")


@router.callback_query(F.data == "schedule:admin:copy")
async def on_admin_copy_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, include_cancelled=False, limit=50)
    if not schedules:
        await query.message.edit_text(
            "Нет занятий для копирования.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"📋 {s.title}", f"schedule:admin:copy:{s.id}") for s in schedules]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите занятие для копирования:", reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:admin:copy:"))
async def on_copy_start(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    schedule_id = int(query.data.split(":")[3])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(
        source_schedule_id=schedule_id,
        title=schedule.title,
        subject=schedule.subject,
        schedule_type=schedule.schedule_type,
        location=schedule.location,
        teacher=schedule.teacher,
        group_ids=[g.id for g in schedule.groups],
    )
    await state.set_state(CopyScheduleForm.new_date)
    await query.message.edit_text(
        f"📋 <b>Копирование занятия</b>\n\nЗанятие: <b>{schedule.title}</b>\n\n"
        "Введите новую дату в формате ГГГГ-ММ-ДД."
    )
    await query.answer()


@router.message(CopyScheduleForm.new_date)
async def step_copy_date(message: Message, state: FSMContext) -> None:
    try:
        d = date.fromisoformat((message.text or "").strip())
        await state.update_data(new_date_str=d.isoformat())
    except ValueError:
        await message.answer("Неверный формат даты. Используйте ГГГГ-ММ-ДД.")
        return
    await state.set_state(CopyScheduleForm.new_start_time)
    await message.answer("Введите время начала в формате ЧЧ:ММ.")


@router.message(CopyScheduleForm.new_start_time)
async def step_copy_start(message: Message, state: FSMContext) -> None:
    try:
        t = time.fromisoformat((message.text or "").strip())
        await state.update_data(new_start_str=t.isoformat())
    except ValueError:
        await message.answer("Неверный формат времени. Используйте ЧЧ:ММ.")
        return
    await state.set_state(CopyScheduleForm.new_end_time)
    await message.answer("Введите время окончания в формате ЧЧ:ММ.")


@router.message(CopyScheduleForm.new_end_time)
async def step_copy_end(message: Message, state: FSMContext) -> None:
    try:
        t = time.fromisoformat((message.text or "").strip())
        await state.update_data(new_end_str=t.isoformat())
    except ValueError:
        await message.answer("Неверный формат времени. Используйте ЧЧ:ММ.")
        return
    data = await state.get_data()
    await state.set_state(CopyScheduleForm.confirm)
    d = date.fromisoformat(data["new_date_str"])
    st = time.fromisoformat(data["new_start_str"])
    en = time.fromisoformat(data["new_end_str"])
    await message.answer(
        f"📋 <b>Подтверждение копирования</b>\n\n"
        f"Занятие: <b>{data['title']}</b>\n"
        f"Дата: {d:%d.%m.%Y}\n"
        f"Время: {st:%H:%M} — {en:%H:%M}\n"
        f"Групп: {len(data.get('group_ids', []))}\n\n"
        f"Подтвердить копирование?",
        reply_markup=grid(
            [("✅ Копировать", "schedule:admin:copy:confirm"), ("❌ Отмена", "schedule:admin:copy:cancel")],
            columns=2,
        ),
    )


@router.callback_query(CopyScheduleForm.confirm, F.data == "schedule:admin:copy:confirm")
async def step_copy_confirm(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    d = date.fromisoformat(data["new_date_str"])
    st = time.fromisoformat(data["new_start_str"])
    en = time.fromisoformat(data["new_end_str"])
    starts_at = datetime.combine(d, st, tzinfo=settings.tz).astimezone(UTC).replace(tzinfo=None)
    ends_at = datetime.combine(d, en, tzinfo=settings.tz).astimezone(UTC).replace(tzinfo=None)
    source = await ScheduleRepository.get(session, data["source_schedule_id"])
    if source is None:
        await query.answer("Исходное занятие не найдено.", show_alert=True)
        return
    try:
        new_schedule = await schedule_service.copy_schedule(
            session,
            source,
            new_starts_at=starts_at,
            new_ends_at=ends_at,
            group_ids=data.get("group_ids"),
            created_by=user.id,
        )
    except (ValidationError, ScheduleConflictError) as exc:
        await query.answer(getattr(exc, "user_message", str(exc)), show_alert=True)
        return
    await state.clear()
    await query.message.edit_text(
        "✅ Занятие скопировано:\n\n" + schedule_detail(new_schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer("Занятие скопировано.")


@router.callback_query(F.data == "schedule:admin:copy:cancel")
async def step_copy_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text(
        "Копирование отменено.", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.callback_query(F.data == "schedule:admin:edit")
async def on_admin_edit(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    schedules = await ScheduleRepository.list_schedules(session, include_cancelled=False, limit=50)
    if not schedules:
        await query.message.edit_text(
            "Нет занятий для изменения.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"✏️ {s.title}", f"schedule:edit:{s.id}") for s in schedules]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите занятие для изменения:", reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:edit:"))
async def on_edit_start(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    schedule_id = int(query.data.split(":")[2])
    schedule = await ScheduleRepository.get(session, schedule_id)
    if schedule is None:
        await query.answer("Занятие не найдено.", show_alert=True)
        return
    local = _to_local(schedule.starts_at)
    local_end = _to_local(schedule.ends_at)
    await state.clear()
    await state.update_data(
        schedule_id=schedule.id,
        title=schedule.title,
        subject=schedule.subject,
        schedule_type=schedule.schedule_type,
        date_str=local.strftime("%Y-%m-%d"),
        start_str=local.strftime("%H:%M"),
        end_str=local_end.strftime("%H:%M"),
        location=schedule.location,
        teacher=schedule.teacher,
        group_ids=[g.id for g in schedule.groups],
        note=schedule.note,
    )
    await state.set_state(CreateScheduleForm.title)
    await query.message.edit_text(
        f"✏️ <b>Изменение занятия</b>\n\nНазвание (текущее: <b>{schedule.title}</b>, «-» — оставить):"
    )
    await query.answer()


@router.callback_query(F.data == "schedule:admin:free_slots")
async def on_admin_free_slots(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    groups = await GroupRepository.list_groups(session)
    if not groups:
        await query.message.edit_text(
            "Нет групп.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    buttons = [(f"🆓 {g.name}", f"schedule:admin:free_slots:{g.id}") for g in groups]
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text(
        "Выберите группу для просмотра свободных слотов:",
        reply_markup=grid(buttons, columns=1),
    )
    await query.answer()


@router.callback_query(F.data.startswith("schedule:admin:free_slots:"))
async def on_admin_free_slots_group(
    query: CallbackQuery, session: Any, user: Any
) -> None:
    await _require_manage(session, user)
    group_id = int(query.data.split(":")[3])
    today = datetime.now(settings.tz).date()
    slots = await schedule_service.get_free_slots(session, group_id, today)
    if not slots:
        await query.message.edit_text(
            f"Нет свободных слотов на сегодня ({today:%d.%m.%Y}).",
            reply_markup=admin_menu_keyboard(),
        )
        await query.answer()
        return
    lines = [f"🆓 <b>Свободные слоты на сегодня ({today:%d.%m.%Y})</b>", ""]
    for slot in slots:
        lines.append(f"• {slot['start']} — {slot['end']}")
    buttons = [("◀️ Назад", "schedule:admin:menu")]
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


async def _render_admin_list(query: CallbackQuery, header: str, schedules: Any) -> None:
    if not schedules:
        await query.message.edit_text(
            f"{header}\n\nЗанятий нет.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    lines = [f"<b>{header}</b>", ""]
    buttons: list[tuple[str, str]] = []
    for s in schedules:
        lines.append(schedule_summary(s))
        lines.append("")
        buttons.append((f"👁 {s.title}", f"schedule:view:{s.id}"))
    buttons.append(("◀️ Назад", "schedule:admin:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


# ===========================================================================
# FSM: create / edit flow
# ===========================================================================


@router.message(CreateScheduleForm.title)
async def step_title(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(title=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.subject)
    current = data.get("subject", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 2/10. Введите предмет{hint}.")


@router.message(CreateScheduleForm.subject)
async def step_subject(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(subject=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.schedule_type)
    current = data.get("schedule_type", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    types = "\n".join(f"• {k} — {v}" for k, v in ScheduleType.__members__.items())
    await message.answer(
        f"Шаг 3/10. Выберите тип занятия{hint}.\n{types}\n\nВведите код (lecture, practice, lab, exam, consultation)."
    )


@router.message(CreateScheduleForm.schedule_type)
async def step_schedule_type(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text != "-":
        try:
            ScheduleType(text)
        except ValueError:
            await message.answer("Неверный тип занятия. Попробуйте ещё раз.")
            return
        await state.update_data(schedule_type=text)
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.date)
    current = data.get("date_str", "")
    hint = f" (текущая: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 4/10. Введите дату в формате ГГГГ-ММ-ДД{hint}.")


@router.message(CreateScheduleForm.date)
async def step_date(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_date(message.text)
        await state.update_data(date_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.start_time)
    current = data.get("start_str", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 5/10. Введите время начала в формате ЧЧ:ММ{hint}.")


@router.message(CreateScheduleForm.start_time)
async def step_start(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_time(message.text)
        await state.update_data(start_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.end_time)
    current = data.get("end_str", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 6/10. Введите время окончания в формате ЧЧ:ММ{hint}.")


@router.message(CreateScheduleForm.end_time)
async def step_end(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_time(message.text)
        await state.update_data(end_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.location)
    current = data.get("location", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 7/10. Введите аудиторию/место{hint}.")


@router.message(CreateScheduleForm.location)
async def step_location(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(location=message.text.strip())
    await state.set_state(CreateScheduleForm.teacher)
    await message.answer("Шаг 8/10. Введите преподавателя (или «-»).")


@router.message(CreateScheduleForm.teacher)
async def step_teacher(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(teacher=message.text.strip())
    await state.set_state(CreateScheduleForm.groups)
    data = await state.get_data()
    # We need a session for the groups keyboard; it's passed via callback handlers only.
    # For message handlers we show a text prompt instead.
    await message.answer(
        "Шаг 9/10. Введите ID групп через запятую (или «all» для всех групп, «-» для пропуска)."
    )


@router.message(CreateScheduleForm.groups)
async def step_groups(message: Message, session: Any, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if text in ("", "-"):
        await state.update_data(group_ids=[])
    elif text.lower() == "all":
        groups = await GroupRepository.list_groups(session)
        await state.update_data(group_ids=[g.id for g in groups])
    else:
        try:
            group_ids = [int(p.strip()) for p in text.replace(";", ",").split(",") if p.strip()]
            await state.update_data(group_ids=group_ids)
        except ValueError:
            await message.answer("Неверный формат ID групп. Попробуйте ещё раз.")
            return
    await state.set_state(CreateScheduleForm.note)
    await message.answer("Шаг 10/10. Введите дополнительное примечание (или «-»).")


@router.message(CreateScheduleForm.note)
async def step_note(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(note=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateScheduleForm.confirm)
    summary = await _summary_text(data)
    await message.answer(
        "📋 <b>Проверьте сводку занятия</b>\n\n" + summary + "\nПодтвердить сохранение?",
        reply_markup=grid(
            [("✅ Сохранить", "schedule:fsm:confirm"), ("❌ Отмена", "schedule:fsm:cancel")],
            columns=2,
        ),
    )


@router.callback_query(CreateScheduleForm.confirm, F.data == "schedule:fsm:confirm")
async def step_confirm(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    try:
        schedule = await _save(session, data, user.id, allow_conflicts=False)
    except ScheduleConflictError as exc:
        conflicts = "\n".join(
            f"• {schedule_summary(s)}" for s in exc.conflicts[:5]
        )
        await state.update_data(allow_conflicts=True)
        await query.message.edit_text(
            f"⚠️ <b>Найдены конфликтующие занятия:</b>\n{conflicts}\n\nПодтвердить назначение?",
            reply_markup=grid(
                [
                    ("✅ Подтвердить", "schedule:fsm:force_confirm"),
                    ("❌ Отмена", "schedule:fsm:cancel"),
                ],
                columns=2,
            ),
        )
        await query.answer()
        return
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await query.message.edit_text(
        "✅ Занятие сохранено:\n\n" + schedule_detail(schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()


@router.callback_query(CreateScheduleForm.confirm, F.data == "schedule:fsm:force_confirm")
async def step_force_confirm(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext
) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    try:
        schedule = await _save(session, data, user.id, allow_conflicts=True)
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await query.message.edit_text(
        "✅ Занятие сохранено:\n\n" + schedule_detail(schedule),
        reply_markup=admin_menu_keyboard(),
    )
    await query.answer()


@router.callback_query(F.data == "schedule:fsm:cancel")
async def step_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text(
        "Создание занятия отменено.", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


# ===========================================================================
# Helpers
# ===========================================================================


async def _save(
    session: Any, data: dict, actor_id: int, allow_conflicts: bool
) -> Schedule:
    starts_at, ends_at = _parse_datetime(data["date_str"], data["start_str"], data["end_str"])
    kwargs = {
        "title": data.get("title", ""),
        "subject": data.get("subject", ""),
        "schedule_type": data.get("schedule_type", ScheduleType.PRACTICE.value),
        "location": data.get("location", ""),
        "teacher": data.get("teacher", ""),
        "starts_at": starts_at,
        "ends_at": ends_at,
        "group_ids": data.get("group_ids", []),
        "note": data.get("note"),
    }
    if data.get("schedule_id") is None:
        return await schedule_service.create_schedule(
            session, **kwargs, created_by=actor_id, allow_conflicts=allow_conflicts
        )
    schedule = await ScheduleRepository.get(session, data["schedule_id"])
    if schedule is None:
        raise ValidationError("Занятие не найдено.")
    return await schedule_service.update_schedule(
        session, schedule, **kwargs, actor_id=actor_id, allow_conflicts=allow_conflicts
    )


async def _summary_text(data: dict) -> str:
    starts_at, ends_at = _parse_datetime(data["date_str"], data["start_str"], data["end_str"])
    return (
        f"Название: <b>{data.get('title', '')}</b>\n"
        f"Предмет: {data.get('subject', '') or '—'}\n"
        f"Тип: {data.get('schedule_type', '')}\n"
        f"Дата: {starts_at:%d.%m.%Y}\n"
        f"Начало: {starts_at:%H:%M} (МСК)\n"
        f"Окончание: {ends_at:%H:%M} (МСК)\n"
        f"Место: {data.get('location') or '—'}\n"
        f"Преподаватель: {data.get('teacher') or '—'}\n"
        f"Групп: {len(data.get('group_ids', []))}\n"
        f"Примечание: {data.get('note') or '—'}"
    )


def _validate_date(value: str) -> None:
    try:
        date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("Неверный формат даты. Используйте ГГГГ-ММ-ДД.") from exc


def _validate_time(value: str) -> None:
    try:
        time.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("Неверный формат времени. Используйте ЧЧ:ММ.") from exc


def _parse_datetime(
    date_str: str, start_str: str, end_str: str
) -> tuple[datetime, datetime]:
    d = date.fromisoformat(date_str.strip())
    starts_at = datetime.combine(d, time.fromisoformat(start_str.strip()), tzinfo=settings.tz)
    ends_at = datetime.combine(d, time.fromisoformat(end_str.strip()), tzinfo=settings.tz)
    return (
        starts_at.astimezone(UTC).replace(tzinfo=None),
        ends_at.astimezone(UTC).replace(tzinfo=None),
    )


def _to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(settings.tz)
