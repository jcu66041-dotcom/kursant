"""Events Telegram handlers: user registration and admin management."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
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
from app.modules.events.keyboards import (
    admin_event_keyboard,
    admin_menu_keyboard,
    cancel_keyboard,
    event_keyboard,
    event_picker_keyboard,
    groups_keyboard,
    image_keyboard,
    publish_choice_keyboard,
    user_menu_keyboard,
    waitlist_keyboard,
)
from app.modules.events.repositories import (
    EventParticipantRepository,
    EventRepository,
)
from app.modules.events.services import events_service
from app.modules.events.texts import (
    event_detail,
    event_summary,
    format_dt,
    participants_text,
)
from app.shared.keyboards import grid

router = Router(name="events")


class CreateEventForm(StatesGroup):
    title = State()
    description = State()
    starts_at = State()
    ends_at = State()
    location = State()
    groups = State()
    deadline = State()
    capacity = State()
    waitlist = State()
    image = State()
    confirm = State()


class EditEventForm(StatesGroup):
    title = State()
    description = State()
    time = State()
    location = State()
    capacity = State()


class CancelEventForm(StatesGroup):
    reason = State()


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "events.manage"):
        return
    raise PermissionDeniedError()


async def _is_manager(session: Any, user: Any) -> bool:
    return user.is_superadmin or await has_permission(session, user, "events.manage")


def _parse_dt(text: str) -> datetime:
    raw = text.strip()
    for fmt in ("%d.%m.%Y %H:%M", "%d.%m.%Y %H.%M", "%d.%m.%y %H:%M"):
        try:
            local = datetime.strptime(raw, fmt).replace(tzinfo=settings.tz)
            return local.astimezone(UTC).replace(tzinfo=None)
        except ValueError:
            continue
    raise ValidationError("Введите дату и время в формате ДД.ММ.ГГГГ ЧЧ:ММ.")


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


# ===========================================================================
# User menu
# ===========================================================================


@router.callback_query(F.data == "events:menu")
async def on_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    is_admin = await _is_manager(session, user)
    markup = user_menu_keyboard()
    if is_admin:
        from aiogram.types import InlineKeyboardButton

        markup.inline_keyboard.append(
            [
                InlineKeyboardButton(
                    text="🛠 Управление мероприятиями",
                    callback_data="events:admin:menu",
                )
            ]
        )
    await query.message.edit_text(
        "🎯 <b>Мероприятия</b>\n\n"
        "Смотрите афишу, записывайтесь на события и получайте напоминания.",
        reply_markup=markup,
    )
    await query.answer()


@router.message(Command("events"))
async def on_events_command(message: Message, session: Any, user: Any) -> None:
    is_admin = await _is_manager(session, user)
    markup = user_menu_keyboard()
    if is_admin:
        from aiogram.types import InlineKeyboardButton

        markup.inline_keyboard.append(
            [
                InlineKeyboardButton(
                    text="🛠 Управление мероприятиями",
                    callback_data="events:admin:menu",
                )
            ]
        )
    await message.answer("🎯 <b>Мероприятия</b>", reply_markup=markup)


@router.callback_query(F.data == "events:list")
async def on_list(query: CallbackQuery, session: Any, user: Any) -> None:
    events = await EventRepository.list_published(session, user_id=user.id)
    if not events:
        await query.message.edit_text(
            "Афиша пока пуста.", reply_markup=user_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📋 <b>Афиша мероприятий</b>", ""]
    buttons: list[tuple[str, str]] = []
    for event in events:
        lines.append(event_summary(event))
        lines.append("")
        buttons.append((f"👁 {event.title}", f"events:view:{event.id}"))
    buttons.append(("◀️ Назад", "events:menu"))
    await query.message.edit_text(
        "\n".join(lines).strip(), reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data == "events:my")
async def on_my(query: CallbackQuery, session: Any, user: Any) -> None:
    events = await EventRepository.list_for_user(session, user.id)
    if not events:
        await query.message.edit_text(
            "Вы пока не записаны ни на одно мероприятие.",
            reply_markup=user_menu_keyboard(),
        )
        await query.answer()
        return
    lines = ["📄 <b>Мои мероприятия</b>", ""]
    buttons: list[tuple[str, str]] = []
    for event in events:
        lines.append(event_summary(event))
        lines.append("")
        buttons.append((f"👁 {event.title}", f"events:view:{event.id}"))
    buttons.append(("◀️ Назад", "events:menu"))
    await query.message.edit_text(
        "\n".join(lines).strip(), reply_markup=grid(buttons, columns=1)
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:view:"))
async def on_view(query: CallbackQuery, session: Any, user: Any) -> None:
    event_id = int(query.data.split(":")[2])
    event = await EventRepository.get(session, event_id)
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    is_admin = await _is_manager(session, user)
    participant = await EventParticipantRepository.get_for_user(
        session, event.id, user.id
    )
    allowed = is_admin or participant is not None or await events_service.is_visible_to_user(
        session, event, user.id
    )
    if not allowed:
        await query.answer("Мероприятие недоступно.", show_alert=True)
        return
    await query.message.edit_text(
        event_detail(event, participant=participant),
        reply_markup=event_keyboard(event, participant=participant, is_admin=is_admin),
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:register:"))
async def on_register(query: CallbackQuery, session: Any, user: Any) -> None:
    event = await EventRepository.get(session, int(query.data.split(":")[2]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    try:
        participant = await events_service.register(session, event, user_id=user.id)
    except ValidationError as exc:
        await query.answer(str(exc), show_alert=True)
        return
    event = await EventRepository.get(session, event.id)
    participant = await EventParticipantRepository.get_for_user(
        session, event.id, user.id
    )
    if participant is not None and participant.status == "waitlist":
        message = "⏳ Вы добавлены в лист ожидания."
    else:
        message = "✅ Вы записаны на мероприятие."
    await query.message.edit_text(
        f"{message}\n\n{event_detail(event, participant=participant)}",
        reply_markup=event_keyboard(event, participant=participant),
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:cancel:"))
async def on_cancel_registration(query: CallbackQuery, session: Any, user: Any) -> None:
    event = await EventRepository.get(session, int(query.data.split(":")[2]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    try:
        await events_service.cancel_registration(session, event, user_id=user.id)
    except ValidationError as exc:
        await query.answer(str(exc), show_alert=True)
        return
    event = await EventRepository.get(session, event.id)
    await query.message.edit_text(
        f"❌ Запись отменена.\n\n{event_detail(event)}",
        reply_markup=event_keyboard(event),
    )
    await query.answer()


# ===========================================================================
# Admin
# ===========================================================================


@router.callback_query(F.data == "events:admin:menu")
async def on_admin_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    await query.message.edit_text(
        "🛠 <b>Мероприятия — управление</b>", reply_markup=admin_menu_keyboard()
    )
    await query.answer()


@router.message(Command("newevent"))
async def on_newevent(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    await _start_create(message, state)


@router.callback_query(F.data == "events:admin:create")
async def on_create(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    await state.clear()
    await state.set_state(CreateEventForm.title)
    await query.message.edit_text(
        "➕ <b>Новое мероприятие</b>\n\nВведите название:",
        reply_markup=cancel_keyboard(),
    )
    await query.answer()


async def _start_create(message: Message, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(CreateEventForm.title)
    await message.answer("➕ <b>Новое мероприятие</b>\n\nВведите название:")


@router.callback_query(F.data == "events:fsm:cancel")
async def on_cancel(query: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await query.message.edit_text("Действие отменено.", reply_markup=admin_menu_keyboard())
    await query.answer()


@router.message(CreateEventForm.title)
async def on_title(message: Message, state: FSMContext) -> None:
    title = (message.text or "").strip()
    if not title:
        await message.answer("Название не может быть пустым.")
        return
    await state.update_data(title=title)
    await state.set_state(CreateEventForm.description)
    await message.answer("Введите описание или <b>-</b>:")


@router.message(CreateEventForm.description)
async def on_description(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    await state.update_data(description="" if text == "-" else text)
    await state.set_state(CreateEventForm.starts_at)
    await message.answer("Введите дату и время начала: <b>ДД.ММ.ГГГГ ЧЧ:ММ</b>")


@router.message(CreateEventForm.starts_at)
async def on_starts(message: Message, state: FSMContext) -> None:
    starts = _parse_dt(message.text or "")
    await state.update_data(starts_at=starts.isoformat())
    await state.set_state(CreateEventForm.ends_at)
    await message.answer(
        "Введите дату и время окончания или <b>-</b> (по умолчанию +2 часа):"
    )


@router.message(CreateEventForm.ends_at)
async def on_ends(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    text = (message.text or "").strip()
    starts = _dt(data["starts_at"])
    ends = starts + timedelta(hours=2) if text == "-" else _parse_dt(text)
    if ends <= starts:
        raise ValidationError("Окончание должно быть позже начала.")
    await state.update_data(ends_at=ends.isoformat())
    await state.set_state(CreateEventForm.location)
    await message.answer("Введите место проведения:")


@router.message(CreateEventForm.location)
async def on_location(message: Message, session: Any, state: FSMContext) -> None:
    await state.update_data(location=(message.text or "").strip(), selected_groups=[])
    await state.set_state(CreateEventForm.groups)
    groups = await GroupRepository.list_groups(session, limit=100)
    await message.answer(
        "Выберите целевые группы (или ни одной — для всех):",
        reply_markup=groups_keyboard(groups, set()),
    )


@router.callback_query(CreateEventForm.groups, F.data.startswith("events:fsm:group:"))
async def on_toggle_group(query: CallbackQuery, session: Any, state: FSMContext) -> None:
    group_id = int(query.data.split(":")[3])
    data = await state.get_data()
    selected = set(data.get("selected_groups", []))
    if group_id in selected:
        selected.discard(group_id)
    else:
        selected.add(group_id)
    await state.update_data(selected_groups=sorted(selected))
    groups = await GroupRepository.list_groups(session, limit=100)
    await query.message.edit_reply_markup(reply_markup=groups_keyboard(groups, selected))
    await query.answer()


@router.callback_query(CreateEventForm.groups, F.data == "events:fsm:groups_done")
async def on_groups_done(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CreateEventForm.deadline)
    await query.message.edit_text(
        "Введите срок регистрации (ДД.ММ.ГГГГ ЧЧ:ММ) или <b>-</b>:",
        reply_markup=cancel_keyboard(),
    )
    await query.answer()


@router.message(CreateEventForm.deadline)
async def on_deadline(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    data = await state.get_data()
    deadline = None
    if text != "-":
        deadline = _parse_dt(text)
        if deadline > _dt(data["starts_at"]):
            raise ValidationError("Срок регистрации не может быть позже начала.")
    await state.update_data(deadline=deadline.isoformat() if deadline else None)
    await state.set_state(CreateEventForm.capacity)
    await message.answer("Введите ограничение участников или <b>-</b> (без ограничения):")


@router.message(CreateEventForm.capacity)
async def on_capacity(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    capacity: int | None = None
    if text != "-":
        try:
            capacity = int(text)
        except ValueError as exc:
            raise ValidationError("Введите число или <b>-</b>.") from exc
        if capacity <= 0:
            raise ValidationError("Количество мест должно быть положительным.")
    await state.update_data(capacity=capacity)
    await state.set_state(CreateEventForm.waitlist)
    await message.answer("Включить лист ожидания при переполнении?", reply_markup=waitlist_keyboard())


@router.callback_query(CreateEventForm.waitlist, F.data == "events:fsm:waitlist:yes")
async def on_waitlist_yes(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(waitlist_enabled=True)
    await _ask_image(query, state)


@router.callback_query(CreateEventForm.waitlist, F.data == "events:fsm:waitlist:no")
async def on_waitlist_no(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(waitlist_enabled=False)
    await _ask_image(query, state)


async def _ask_image(query: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(CreateEventForm.image)
    await query.message.edit_text(
        "Пришлите афишу/изображение или нажмите «Без афиши»:",
        reply_markup=image_keyboard(),
    )
    await query.answer()


@router.message(CreateEventForm.image, F.photo)
async def on_image(message: Message, state: FSMContext) -> None:
    await state.update_data(image_file_id=message.photo[-1].file_id)
    await _show_preview(message, state)


@router.callback_query(CreateEventForm.image, F.data == "events:fsm:skip_image")
async def on_skip_image(query: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(image_file_id=None)
    await _show_preview(query, state)


@router.message(CreateEventForm.image)
async def on_image_text(message: Message, state: FSMContext) -> None:
    await state.update_data(image_file_id=None)
    await _show_preview(message, state)


async def _show_preview(target: Message | CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(CreateEventForm.confirm)
    lines = [
        "🎯 <b>Предпросмотр мероприятия</b>",
        f"Название: {data.get('title')}",
        f"📅 {format_dt(_dt(data['starts_at']))} — {format_dt(_dt(data['ends_at']))}",
        f"📍 {data.get('location') or '—'}",
    ]
    if data.get("deadline"):
        lines.append(f"⏳ Регистрация до {format_dt(_dt(data['deadline']))}")
    lines.append(
        "👥 Мест: не ограничено"
        if data.get("capacity") is None
        else f"👥 Мест: {data['capacity']}"
    )
    lines.append(f"Лист ожидания: {'да' if data.get('waitlist_enabled') else 'нет'}")
    if data.get("image_file_id"):
        lines.append("🖼 Афиша приложена")
    if data.get("description"):
        lines += ["", data["description"]]
    lines += ["", "Создать мероприятие?"]
    text = "\n".join(lines)
    if isinstance(target, CallbackQuery):
        await target.message.edit_text(text, reply_markup=publish_choice_keyboard())
        await target.answer()
    else:
        await target.answer(text, reply_markup=publish_choice_keyboard())


@router.callback_query(CreateEventForm.confirm, F.data == "events:fsm:create_draft")
async def on_create_draft(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _finalize_create(query, session, user, state, published=False)


@router.callback_query(CreateEventForm.confirm, F.data == "events:fsm:create_published")
async def on_create_published(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _finalize_create(query, session, user, state, published=True)


async def _finalize_create(
    query: CallbackQuery, session: Any, user: Any, state: FSMContext, *, published: bool
) -> None:
    data = await state.get_data()
    await state.clear()
    event = await events_service.create_event(
        session,
        title=data["title"],
        description=data.get("description") or "",
        starts_at=_dt(data["starts_at"]),
        ends_at=_dt(data["ends_at"]),
        location=data.get("location") or "",
        group_ids=list(data.get("selected_groups") or []),
        created_by=user.id,
        registration_deadline=_dt(data["deadline"]) if data.get("deadline") else None,
        capacity=data.get("capacity"),
        waitlist_enabled=bool(data.get("waitlist_enabled")),
        image_file_id=data.get("image_file_id"),
        status="published" if published else "draft",
    )
    await query.message.edit_text(
        f"✅ Мероприятие {'опубликовано' if published else 'сохранено черновиком'}.\n\n"
        f"{event_detail(event)}",
        reply_markup=admin_event_keyboard(event),
    )
    await query.answer()


@router.callback_query(F.data == "events:admin:all")
async def on_admin_all(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    events = await EventRepository.list_all(session, limit=50)
    if not events:
        await query.message.edit_text(
            "Мероприятий пока нет.", reply_markup=admin_menu_keyboard()
        )
        await query.answer()
        return
    lines = ["📋 <b>Все мероприятия</b>", ""]
    for event in events:
        lines.append(event_summary(event))
        lines.append(f"Статус: {event.status_label}")
        lines.append("")
    await query.message.edit_text(
        "\n".join(lines).strip(),
        reply_markup=event_picker_keyboard(events, "events:admin:item"),
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:admin:item:"))
async def on_admin_item(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    event = await EventRepository.get(session, int(query.data.split(":")[3]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    await query.message.edit_text(
        event_detail(event), reply_markup=admin_event_keyboard(event)
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:admin:publish:"))
async def on_publish(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    event = await EventRepository.get(session, int(query.data.split(":")[3]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    event = await events_service.publish_event(session, event, actor_id=user.id)
    await query.message.edit_text(
        f"🔔 Мероприятие опубликовано.\n\n{event_detail(event)}",
        reply_markup=admin_event_keyboard(event),
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:admin:complete:"))
async def on_complete(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    event = await EventRepository.get(session, int(query.data.split(":")[3]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    event = await events_service.complete_event(session, event, actor_id=user.id)
    await query.message.edit_text(
        f"✅ Мероприятие завершено.\n\n{event_detail(event)}",
        reply_markup=admin_event_keyboard(event),
    )
    await query.answer()


@router.callback_query(F.data.startswith("events:admin:cancel_event:"))
async def on_cancel_event(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    event = await EventRepository.get(session, int(query.data.split(":")[3]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(cancel_event_id=event.id)
    await state.set_state(CancelEventForm.reason)
    await query.message.edit_text(
        "⛔ Укажите причину отмены:",
        reply_markup=cancel_keyboard(),
    )
    await query.answer()


@router.message(CancelEventForm.reason)
async def on_cancel_reason(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    data = await state.get_data()
    await state.clear()
    event = await EventRepository.get(session, int(data["cancel_event_id"]))
    if event is None:
        await message.answer("Мероприятие не найдено.")
        return
    event = await events_service.cancel_event(
        session, event, actor_id=user.id, reason=(message.text or "").strip()
    )
    await message.answer(
        f"⛔ Мероприятие отменено.\n\n{event_detail(event)}",
        reply_markup=admin_event_keyboard(event),
    )


@router.callback_query(F.data.startswith("events:admin:participants:"))
async def on_participants(query: CallbackQuery, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    event = await EventRepository.get(session, int(query.data.split(":")[3]))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    participants = list(
        await EventParticipantRepository.list_for_event(session, event.id)
    )
    await query.message.edit_text(
        participants_text(event, participants),
        reply_markup=grid(
            [("◀️ К мероприятию", f"events:admin:item:{event.id}")], columns=1
        ),
    )
    await query.answer()


# ---------------------------------------------------------------------------
# Admin: field editing
# ---------------------------------------------------------------------------


@router.callback_query(F.data.startswith("events:admin:edit:"))
async def on_edit(query: CallbackQuery, session: Any, user: Any, state: FSMContext) -> None:
    await _require_manage(session, user)
    _, _, _, field, event_id = query.data.split(":")
    event = await EventRepository.get(session, int(event_id))
    if event is None:
        await query.answer("Мероприятие не найдено.", show_alert=True)
        return
    await state.clear()
    await state.update_data(edit_event_id=event.id, edit_field=field)
    state_map = {
        "title": EditEventForm.title,
        "description": EditEventForm.description,
        "time": EditEventForm.time,
        "location": EditEventForm.location,
        "capacity": EditEventForm.capacity,
    }
    await state.set_state(state_map[field])
    prompts = {
        "title": "Введите новое название:",
        "description": "Введите новое описание:",
        "time": "Введите новую дату и время начала (ДД.ММ.ГГГГ ЧЧ:ММ):",
        "location": "Введите новое место:",
        "capacity": "Введите новое количество мест или <b>-</b>:",
    }
    await query.message.edit_text(prompts[field], reply_markup=cancel_keyboard())
    await query.answer()


async def _apply_edit(message: Message, session: Any, user: Any, state: FSMContext, **overrides: Any) -> None:
    data = await state.get_data()
    await state.clear()
    event = await EventRepository.get(session, int(data["edit_event_id"]))
    if event is None:
        await message.answer("Мероприятие не найдено.")
        return
    values = {
        "title": event.title,
        "description": event.description,
        "starts_at": event.starts_at,
        "ends_at": event.ends_at,
        "location": event.location,
        "group_ids": [g.id for g in event.groups],
        "actor_id": user.id,
        "registration_deadline": event.registration_deadline,
        "capacity": event.capacity,
        "waitlist_enabled": event.waitlist_enabled,
        "image_file_id": event.image_file_id,
    }
    values.update(overrides)
    event = await events_service.update_event(session, event, **values)
    await message.answer(
        f"✅ Мероприятие обновлено.\n\n{event_detail(event)}",
        reply_markup=admin_event_keyboard(event),
    )


@router.message(EditEventForm.title)
async def on_edit_title(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    await _apply_edit(message, session, user, state, title=(message.text or "").strip())


@router.message(EditEventForm.description)
async def on_edit_description(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    await _apply_edit(message, session, user, state, description=(message.text or "").strip())


@router.message(EditEventForm.time)
async def on_edit_time(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    data = await state.get_data()
    event = await EventRepository.get(session, int(data["edit_event_id"]))
    if event is None:
        await message.answer("Мероприятие не найдено.")
        return
    new_start = _parse_dt(message.text or "")
    duration = event.ends_at - event.starts_at
    await _apply_edit(
        message,
        session,
        user,
        state,
        starts_at=new_start,
        ends_at=new_start + duration,
    )


@router.message(EditEventForm.location)
async def on_edit_location(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    await _apply_edit(message, session, user, state, location=(message.text or "").strip())


@router.message(EditEventForm.capacity)
async def on_edit_capacity(message: Message, session: Any, user: Any, state: FSMContext) -> None:
    text = (message.text or "").strip()
    capacity: int | None = None
    if text != "-":
        try:
            capacity = int(text)
        except ValueError as exc:
            raise ValidationError("Введите число или <b>-</b>.") from exc
    await _apply_edit(message, session, user, state, capacity=capacity)
