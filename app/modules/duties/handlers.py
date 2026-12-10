"""Duties Telegram handlers: FSM create/edit, user menu, admin menu, ack.

Business logic lives in :class:`~app.modules.duties.services.DutyService`; these
handlers parse input, manage FSM state and format replies. Permission checks are
server-side via :func:`_require_manage`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time
from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.authorization import has_permission
from app.core.config import settings
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.groups.repositories import GroupRepository
from app.modules.duties.keyboards import admin_menu_keyboard, user_menu_keyboard
from app.modules.duties.models import Duty
from app.modules.duties.repositories import DutyRepository
from app.modules.duties.services import DutyConflictError, duty_service
from app.modules.duties.texts import duty_detail, duty_summary
from app.shared.keyboards import grid
from app.users.repositories import UserRepository

router = Router(name="duties")


class CreateDutyForm(StatesGroup):
    title = State()
    date = State()
    start_time = State()
    end_time = State()
    location = State()
    groups = State()
    members = State()
    responsible = State()
    instructions = State()
    confirm = State()


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "duty.manage"):
        return
    raise PermissionDeniedError()


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "duties:menu")
async def on_user_menu(query: CallbackQuery) -> None:
    await query.message.edit_text("📋 <b>Мои наряды</b>", reply_markup=user_menu_keyboard())
    await query.answer()


@router.message(Command("duties"))
async def on_duties_command(message: Message) -> None:
    await message.answer("📋 <b>Мои наряды</b>", reply_markup=user_menu_keyboard())


@router.callback_query(F.data == "duty:my:upcoming")
async def on_my_upcoming(query: CallbackQuery, session: Any, user: Any) -> None:
    duties = await DutyRepository.list_for_user(session, user.id, upcoming_only=True, limit=5)
    if not duties:
        await query.message.edit_text("У вас нет предстоящих нарядов. 🎉", reply_markup=user_menu_keyboard())
        await query.answer()
        return
    lines = ["🕐 <b>Ближайшие наряды</b>", ""]
    buttons: list[tuple[str, str]] = []
    for duty in duties:
        lines.append(duty_summary(duty))
        lines.append("")
        buttons.append((f"👁 {duty.title}", f"duty:view:{duty.id}"))
    buttons.append(("◀️ Назад", "duties:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "duty:my:all")
async def on_my_all(query: CallbackQuery, session: Any, user: Any) -> None:
    duties = await DutyRepository.list_for_user(session, user.id, limit=20)
    if not duties:
        await query.message.edit_text("У вас нет нарядов.", reply_markup=user_menu_keyboard())
        await query.answer()
        return
    buttons: list[tuple[str, str]] = []
    lines = ["📋 <b>Все мои наряды</b>", ""]
    for duty in duties:
        lines.append(duty_summary(duty))
        lines.append("")
        buttons.append((f"👁 {duty.title}", f"duty:view:{duty.id}"))
    buttons.append(("◀️ Назад", "duties:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "duty:my:history")
async def on_my_history(query: CallbackQuery, session: Any, user: Any) -> None:
    duties = await DutyRepository.list_for_user(session, user.id, limit=30)
    past = [d for d in duties if not d.is_scheduled]
    if not past:
        await query.message.edit_text("История пуста.", reply_markup=user_menu_keyboard())
        await query.answer()
        return
    lines = ["📚 <b>История</b>", ""]
    buttons: list[tuple[str, str]] = []
    for duty in past:
        lines.append(duty_summary(duty))
        lines.append("")
        buttons.append((f"👁 {duty.title}", f"duty:view:{duty.id}"))
    buttons.append(("◀️ Назад", "duties:menu"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data.startswith("duty:ack:"))
async def on_acknowledge(query: CallbackQuery, session: Any, user: Any) -> None:
    duty_id = int(query.data.split(":")[2])
    duty = await DutyRepository.get(session, duty_id)
    if duty is None:
        await query.answer("Наряд не найден.", show_alert=True)
        return
    try:
        await duty_service.acknowledge(session, duty, user)
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await query.message.edit_reply_markup(reply_markup=None)
    await query.answer("✅ Ознакомление подтверждено.")


# ===========================================================================
# Admin menu
# ===========================================================================


@router.callback_query(F.data == "duty:admin")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    await query.message.edit_text("📋 <b>Наряды — администрирование</b>", reply_markup=admin_menu_keyboard())
    await query.answer()


@router.message(Command("newduty"))
async def on_newduty_command(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    await _start_create(message, state)


async def _start_create(target: Message | CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(CreateDutyForm.title)
    text = "➕ <b>Создание наряда</b>\n\nШаг 1/9. Введите название наряда."
    if isinstance(target, Message):
        await target.answer(text)
    else:
        await target.message.edit_text(text)
        await target.answer()


@router.callback_query(F.data == "duty:admin:create")
async def on_admin_create(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    await _start_create(query, state)


@router.callback_query(F.data == "duty:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duties = await DutyRepository.list_duties(session, status="scheduled", limit=20)
    await _render_admin_list(query, "📋 Все наряды", duties)


@router.callback_query(F.data == "duty:admin:upcoming")
async def on_admin_upcoming(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duties = await DutyRepository.list_duties(
        session, status="scheduled", from_date=datetime.now(), limit=20
    )
    await _render_admin_list(query, "🕐 Ближайшие наряды", duties)


@router.callback_query(F.data == "duty:admin:groups")
async def on_admin_groups(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    groups = await GroupRepository.list_groups(session)
    buttons = [(f"👥 {g.name}", f"duty:admin:group:{g.id}") for g in groups]
    buttons.append(("◀️ Назад", "duty:admin"))
    await query.message.edit_text("Выберите группу:", reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data.startswith("duty:admin:group:"))
async def on_admin_group_duties(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    group_id = int(query.data.split(":")[3])
    group = await GroupRepository.get(session, group_id)
    duties = await DutyRepository.list_duties(session, group_id=group_id, limit=20)
    await _render_admin_list(query, f"👥 Наряды группы {group.name if group else group_id}", duties)


async def _render_admin_list(query: CallbackQuery, header: str, duties: Any) -> None:
    if not duties:
        await query.message.edit_text(f"{header}\n\nНет нарядов.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    lines = [f"<b>{header}</b>", ""]
    buttons: list[tuple[str, str]] = []
    for duty in duties:
        lines.append(duty_summary(duty))
        lines.append("")
        buttons.append((f"👁 {duty.title}", f"duty:view:{duty.id}"))
    buttons.append(("◀️ Назад", "duty:admin"))
    await query.message.edit_text("\n".join(lines), reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "duty:admin:edit")
async def on_admin_edit(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duties = await DutyRepository.list_duties(session, status="scheduled", limit=20)
    if not duties:
        await query.message.edit_text("Нет нарядов для изменения.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    buttons = [(f"✏️ {d.title}", f"duty:edit:{d.id}") for d in duties]
    buttons.append(("◀️ Назад", "duty:admin"))
    await query.message.edit_text("Выберите наряд для изменения:", reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "duty:admin:cancel")
async def on_admin_cancel_list(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duties = await DutyRepository.list_duties(session, status="scheduled", limit=20)
    if not duties:
        await query.message.edit_text("Нет нарядов для отмены.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    buttons = [(f"⛔ {d.title}", f"duty:cancel:{d.id}") for d in duties]
    buttons.append(("◀️ Назад", "duty:admin"))
    await query.message.edit_text("Выберите наряд для отмены:", reply_markup=grid(buttons, columns=1))
    await query.answer()


@router.callback_query(F.data == "duty:admin:stats")
async def on_admin_stats(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duties = await DutyRepository.list_duties(session, status="scheduled", limit=50)
    if not duties:
        await query.message.edit_text("Нет запланированных нарядов.", reply_markup=admin_menu_keyboard())
        await query.answer()
        return
    lines = ["📊 <b>Статистика ознакомления</b>", ""]
    for duty in duties:
        acks = await DutyRepository.list_acknowledgements(session, duty.id)
        total = len(duty.assignments)
        acked = len(acks)
        lines.append(f"{duty.title}: {acked}/{total} ознакомлены")
    await query.message.edit_text("\n".join(lines), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(F.data.startswith("duty:cancel:"))
async def on_cancel_duty(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    duty_id = int(query.data.split(":")[2])
    duty = await DutyRepository.get(session, duty_id)
    if duty is None:
        await query.answer("Наряд не найден.", show_alert=True)
        return
    try:
        await duty_service.cancel_duty(session, duty, actor_id=user.id)
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await query.message.edit_text("⛔ Наряд отменён:\n\n" + duty_detail(duty), reply_markup=admin_menu_keyboard())
    await query.answer("Наряд отменён.")


# ===========================================================================
# Duty detail view
# ===========================================================================


@router.callback_query(F.data.startswith("duty:view:"))
async def on_duty_view(query: CallbackQuery, session: Any, user: Any) -> None:
    duty_id = int(query.data.split(":")[2])
    duty = await DutyRepository.get(session, duty_id)
    if duty is None:
        await query.answer("Наряд не найден.", show_alert=True)
        return

    is_admin = user.is_superadmin or await has_permission(session, user, "duty.manage")
    assigned = any(a.user_id == user.id for a in duty.assignments)
    ack = await DutyRepository.get_acknowledgement(session, duty.id, user.id)

    text = duty_detail(duty)
    history = await _audit_history_text(session, duty.id)
    if history and is_admin:
        text += "\n📜 <b>История изменений</b>\n" + history

    buttons: list[tuple[str, str]] = []
    if assigned and ack is None and duty.is_scheduled:
        buttons.append(("✅ Ознакомлен", f"duty:ack:{duty.id}"))
    if is_admin and duty.is_scheduled:
        buttons.append(("✏️ Изменить", f"duty:edit:{duty.id}"))
        buttons.append(("⛔ Отменить", f"duty:cancel:{duty.id}"))
    buttons.append(("◀️ Назад", "duties:menu"))
    await query.message.edit_text(text, reply_markup=grid(buttons, columns=1))
    await query.answer()


async def _audit_history_text(session: Any, duty_id: int) -> str:
    rows = (
        await session.execute(
            select(AuditLog)
            .where(AuditLog.entity_type == "duty", AuditLog.entity_id == str(duty_id))
            .order_by(AuditLog.created_at.desc())
            .limit(10)
        )
    ).scalars().all()
    if not rows:
        return ""
    return "\n".join(f"• {r.action} — {r.created_at:%d.%m.%Y %H:%M}" for r in rows)


# ===========================================================================
# FSM: create / edit flow
# ===========================================================================


@router.callback_query(F.data.startswith("duty:edit:"))
async def on_edit_start(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    duty_id = int(query.data.split(":")[2])
    duty = await DutyRepository.get(session, duty_id)
    if duty is None:
        await query.answer("Наряд не найден.", show_alert=True)
        return
    local = _to_local(duty.starts_at)
    local_end = _to_local(duty.ends_at)
    await state.clear()
    await state.update_data(
        duty_id=duty.id,
        title=duty.title,
        date_str=local.strftime("%Y-%m-%d"),
        start_str=local.strftime("%H:%M"),
        end_str=local_end.strftime("%H:%M"),
        location=duty.location,
        group_ids=[g.id for g in duty.groups],
        member_ids=[a.user_id for a in duty.assignments],
        responsible_tg=duty.responsible.telegram_id if duty.responsible else None,
        instructions=duty.description,
        allow_conflicts=False,
    )
    await state.set_state(CreateDutyForm.title)
    await query.message.edit_text(f"✏️ <b>Изменение наряда</b>\n\nНазвание (текущее: <b>{duty.title}</b>, «-» — оставить):")
    await query.answer()


@router.message(CreateDutyForm.title)
async def step_title(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(title=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateDutyForm.date)
    current = data.get("date_str", "")
    hint = f" (текущая: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 2/9. Введите дату наряда в формате ГГГГ-ММ-ДД{hint}.")


@router.message(CreateDutyForm.date)
async def step_date(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_date(message.text)
        await state.update_data(date_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateDutyForm.start_time)
    current = data.get("start_str", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 3/9. Введите время начала в формате ЧЧ:ММ{hint}.")


@router.message(CreateDutyForm.start_time)
async def step_start(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_time(message.text)
        await state.update_data(start_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateDutyForm.end_time)
    current = data.get("end_str", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 4/9. Введите время окончания в формате ЧЧ:ММ{hint}.")


@router.message(CreateDutyForm.end_time)
async def step_end(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        _validate_time(message.text)
        await state.update_data(end_str=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateDutyForm.location)
    current = data.get("location", "")
    hint = f" (текущее: {current}, «-» — оставить)" if current else ""
    await message.answer(f"Шаг 5/9. Введите место несения службы{hint}.")


@router.message(CreateDutyForm.location)
async def step_location(message: Message, session: Any, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(location=message.text.strip())
    await state.set_state(CreateDutyForm.groups)
    data = await state.get_data()
    await message.answer(
        "Шаг 6/9. Выберите группы (нажмите для выбора/снятия, затем «Готово»):",
        reply_markup=await _groups_keyboard(session, data.get("group_ids", [])),
    )


@router.callback_query(CreateDutyForm.groups, F.data.startswith("duty:fsm:group:"))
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


@router.callback_query(CreateDutyForm.groups, F.data == "duty:fsm:groups_done")
async def step_groups_done(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CreateDutyForm.members)
    await query.message.edit_text(
        "Шаг 7/9. Введите Telegram ID курсантов через запятую,\n"
        "или «all» — все участники групп, или «-» — назначить позже."
    )
    await query.answer()


@router.message(CreateDutyForm.members)
async def step_members(message: Message, session: Any, state: FSMContext) -> None:
    data = await state.get_data()
    try:
        member_ids = await _resolve_members(session, message.text or "", data.get("group_ids", []))
    except ValidationError as exc:
        await message.answer(f"⚠️ {exc.user_message}\nПопробуйте ещё раз.")
        return
    await state.update_data(member_ids=member_ids)
    await state.set_state(CreateDutyForm.responsible)
    await message.answer("Шаг 8/9. Введите Telegram ID ответственного (или «-», если нет).")


@router.message(CreateDutyForm.responsible)
async def step_responsible(message: Message, session: Any, state: FSMContext) -> None:
    try:
        responsible = await _resolve_responsible(session, message.text or "")
    except ValidationError as exc:
        await message.answer(f"⚠️ {exc.user_message}\nПопробуйте ещё раз.")
        return
    await state.update_data(responsible_tg=responsible)
    await state.set_state(CreateDutyForm.instructions)
    await message.answer("Шаг 9/9. Введите дополнительные инструкции (или «-»).")


@router.message(CreateDutyForm.instructions)
async def step_instructions(message: Message, state: FSMContext) -> None:
    if message.text and message.text.strip() != "-":
        await state.update_data(instructions=message.text.strip())
    data = await state.get_data()
    await state.set_state(CreateDutyForm.confirm)
    summary = await _summary_text(data)
    await message.answer(
        "📋 <b>Проверьте сводку наряда</b>\n\n" + summary + "\nПодтвердить сохранение?",
        reply_markup=grid(
            [("✅ Сохранить", "duty:fsm:confirm"), ("❌ Отмена", "duty:fsm:cancel")], columns=2
        ),
    )


@router.callback_query(CreateDutyForm.confirm, F.data == "duty:fsm:confirm")
async def step_confirm(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    try:
        duty = await _save(session, data, user.id, allow_conflicts=False)
    except DutyConflictError as exc:
        conflicts = "\n".join(f"• {duty_summary(d)}" for d in exc.conflicts[:5])
        await state.update_data(allow_conflicts=True)
        await query.message.edit_text(
            f"⚠️ <b>Найдены конфликтующие наряды:</b>\n{conflicts}\n\nПодтвердить назначение?",
            reply_markup=grid(
                [("✅ Подтвердить", "duty:fsm:force_confirm"), ("❌ Отмена", "duty:fsm:cancel")],
                columns=2,
            ),
        )
        await query.answer()
        return
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await query.message.edit_text("✅ Наряд сохранён:\n\n" + duty_detail(duty), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(CreateDutyForm.confirm, F.data == "duty:fsm:force_confirm")
async def step_force_confirm(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    data = await state.get_data()
    try:
        duty = await _save(session, data, user.id, allow_conflicts=True)
    except ValidationError as exc:
        await query.answer(exc.user_message, show_alert=True)
        return
    await state.clear()
    await query.message.edit_text("✅ Наряд сохранён:\n\n" + duty_detail(duty), reply_markup=admin_menu_keyboard())
    await query.answer()


@router.callback_query(F.data == "duty:fsm:cancel")
async def step_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text("Создание наряда отменено.", reply_markup=admin_menu_keyboard())
    await query.answer()


# ===========================================================================
# Helpers
# ===========================================================================


async def _save(session: Any, data: dict, actor_id: int, allow_conflicts: bool) -> Duty:
    starts_at, ends_at = _parse_datetime(data["date_str"], data["start_str"], data["end_str"])
    kwargs = {
        "title": data.get("title", ""),
        "description": data.get("instructions", ""),
        "location": data.get("location", ""),
        "starts_at": starts_at,
        "ends_at": ends_at,
        "group_ids": data.get("group_ids", []),
        "member_ids": data.get("member_ids", []),
        "responsible_id": await _resolve_responsible_id(session, data.get("responsible_tg")),
    }
    if data.get("duty_id") is None:
        return await duty_service.create_duty(
            session, **kwargs, created_by=actor_id, allow_conflicts=allow_conflicts
        )
    duty = await DutyRepository.get(session, data["duty_id"])
    if duty is None:
        raise ValidationError("Наряд не найден.")
    return await duty_service.update_duty(
        session, duty, **kwargs, actor_id=actor_id, allow_conflicts=allow_conflicts
    )


async def _resolve_responsible_id(session: Any, tg_id: int | None) -> int | None:
    if tg_id is None:
        return None
    user = await UserRepository.get_by_telegram_id(session, tg_id)
    return user.id if user else None


async def _summary_text(data: dict) -> str:
    starts_at, ends_at = _parse_datetime(data["date_str"], data["start_str"], data["end_str"])
    member_count = len(data.get("member_ids", []))
    return (
        f"Название: <b>{data.get('title', '')}</b>\n"
        f"Дата: {starts_at:%d.%m.%Y}\n"
        f"Начало: {starts_at:%H:%M} (МСК)\n"
        f"Окончание: {ends_at:%H:%M} (МСК)\n"
        f"Место: {data.get('location') or '—'}\n"
        f"Групп: {len(data.get('group_ids', []))}\n"
        f"Назначено курсантов: {member_count}\n"
        f"Инструкции: {data.get('instructions') or '—'}"
    )


async def _groups_keyboard(session: Any, selected: list[int]) -> Any:
    groups = await GroupRepository.list_groups(session)
    selected_set = set(selected)
    buttons = [
        (f"{'✅' if g.id in selected_set else '⭕'} {g.name}", f"duty:fsm:group:{g.id}")
        for g in groups
    ]
    buttons.append(("✅ Готово", "duty:fsm:groups_done"))
    return grid(buttons, columns=1)


async def _resolve_members(session: Any, text: str, group_ids: list[int]) -> list[int]:
    text = text.strip()
    if text in ("", "-"):
        return []
    if text.lower() == "all":
        ids: list[int] = []
        for group_id in group_ids:
            members = await GroupRepository.list_members(session, group_id)
            ids.extend(m.user_id for m in members)
        return list(dict.fromkeys(ids))
    result: list[int] = []
    for part in text.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            tg_id = int(part)
        except ValueError as exc:
            raise ValidationError(f"Некорректный Telegram ID: {part}") from exc
        user = await UserRepository.get_by_telegram_id(session, tg_id)
        if user is None:
            raise ValidationError(f"Пользователь с Telegram ID {tg_id} не найден.")
        result.append(user.id)
    return result


async def _resolve_responsible(session: Any, text: str) -> int | None:
    text = text.strip()
    if text in ("", "-"):
        return None
    try:
        tg_id = int(text)
    except ValueError as exc:
        raise ValidationError("Некорректный Telegram ID.") from exc
    user = await UserRepository.get_by_telegram_id(session, tg_id)
    if user is None:
        raise ValidationError(f"Пользователь с Telegram ID {tg_id} не найден.")
    return user.id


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


def _parse_datetime(date_str: str, start_str: str, end_str: str) -> tuple[datetime, datetime]:
    d = date.fromisoformat(date_str.strip())
    starts_at = datetime.combine(d, time.fromisoformat(start_str.strip()), tzinfo=settings.tz)
    ends_at = datetime.combine(d, time.fromisoformat(end_str.strip()), tzinfo=settings.tz)
    return starts_at.astimezone(UTC).replace(tzinfo=None), ends_at.astimezone(UTC).replace(tzinfo=None)


def _to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(settings.tz)
