"""Keyboards for the events module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.modules.events.enums import EventStatus
from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("📋 Афиша мероприятий", "events:list"),
            ("📄 Мои мероприятия", "events:my"),
            ("◀️ Назад", "events:menu"),
        ],
        columns=1,
    )


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("➕ Создать мероприятие", "events:admin:create"),
            ("📋 Все мероприятия", "events:admin:all"),
            ("◀️ Назад", "events:menu"),
        ],
        columns=1,
    )


def event_keyboard(event, *, participant=None, is_admin: bool = False) -> InlineKeyboardMarkup:
    buttons: list[tuple[str, str]] = []
    if event.status == EventStatus.PUBLISHED.value:
        if participant is None:
            if event.is_registration_open:
                buttons.append(("✅ Записаться", f"events:register:{event.id}"))
        elif participant.status in {"registered", "waitlist"}:
            buttons.append(("❌ Отменить запись", f"events:cancel:{event.id}"))
    if is_admin:
        buttons.append(("🛠 Управление", f"events:admin:item:{event.id}"))
    buttons.append(("◀️ К афише", "events:list"))
    return grid(buttons, columns=1)


def admin_event_keyboard(event) -> InlineKeyboardMarkup:
    buttons: list[tuple[str, str]] = []
    if event.status == EventStatus.DRAFT.value:
        buttons.append(("🔔 Опубликовать", f"events:admin:publish:{event.id}"))
    if event.status == EventStatus.PUBLISHED.value:
        buttons.append(("✅ Завершить", f"events:admin:complete:{event.id}"))
        buttons.append(("⛔ Отменить", f"events:admin:cancel_event:{event.id}"))
    buttons.append(("👥 Участники", f"events:admin:participants:{event.id}"))
    if event.status not in {EventStatus.CANCELLED.value, EventStatus.COMPLETED.value}:
        buttons.append(("✏️ Название", f"events:admin:edit:title:{event.id}"))
        buttons.append(("📝 Описание", f"events:admin:edit:description:{event.id}"))
        buttons.append(("🕐 Время", f"events:admin:edit:time:{event.id}"))
        buttons.append(("📍 Место", f"events:admin:edit:location:{event.id}"))
        buttons.append(("👥 Мест", f"events:admin:edit:capacity:{event.id}"))
    buttons.append(("◀️ Назад", "events:admin:all"))
    return grid(buttons, columns=2)


def event_picker_keyboard(items, prefix: str, back: str = "events:admin:all") -> InlineKeyboardMarkup:
    buttons = [
        (
            f"{'🟢' if e.status == 'published' else '📝'} {e.title} "
            f"({e.starts_at:%d.%m.%Y})",
            f"{prefix}:{e.id}",
        )
        for e in items
    ]
    buttons.append(("◀️ Назад", back))
    return grid(buttons, columns=1)


def groups_keyboard(groups, selected: set[int]) -> InlineKeyboardMarkup:
    buttons = [
        (f"{'✅' if g.id in selected else '⬜'} {g.name}", f"events:fsm:group:{g.id}")
        for g in groups
    ]
    buttons.append(("✔️ Готово", "events:fsm:groups_done"))
    buttons.append(("❌ Отмена", "events:fsm:cancel"))
    return grid(buttons, columns=2)


def waitlist_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("✅ Да, включить", "events:fsm:waitlist:yes"),
            ("❌ Нет", "events:fsm:waitlist:no"),
            ("❌ Отмена", "events:fsm:cancel"),
        ],
        columns=1,
    )


def image_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("⏭ Без афиши", "events:fsm:skip_image"),
            ("❌ Отмена", "events:fsm:cancel"),
        ],
        columns=1,
    )


def publish_choice_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("🔔 Создать и опубликовать", "events:fsm:create_published"),
            ("💾 Сохранить черновиком", "events:fsm:create_draft"),
            ("❌ Отмена", "events:fsm:cancel"),
        ],
        columns=1,
    )


def cancel_keyboard() -> InlineKeyboardMarkup:
    return grid([("❌ Отмена", "events:fsm:cancel")], columns=1)
