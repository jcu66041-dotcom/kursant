"""Keyboards for the schedule_changes module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    """User menu for schedule changes."""
    buttons = [
        ("📅 Мои изменения", "schedule_changes:my"),
        ("◀️ Назад", "schedule_changes:menu"),
    ]
    return grid(buttons, columns=1)


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """Admin menu for schedule changes."""
    buttons = [
        ("📋 Все изменения", "schedule_changes:admin:all"),
        ("⚠️ Срочные", "schedule_changes:admin:urgent"),
        ("📜 История изменений", "schedule_changes:admin:history"),
        ("◀️ Назад", "schedule_changes:admin:menu"),
    ]
    return grid(buttons, columns=1)


def change_type_keyboard() -> InlineKeyboardMarkup:
    """Keyboard to select the type of change."""
    from app.modules.schedule_changes.models import CHANGE_TYPE_LABELS

    buttons = [
        (label, f"schedule_changes:fsm:type:{code}")
        for code, label in CHANGE_TYPE_LABELS.items()
    ]
    buttons.append(("❌ Отмена", "schedule_changes:fsm:cancel"))
    return grid(buttons, columns=1)


def groups_keyboard(selected: list[int] | None = None) -> InlineKeyboardMarkup:
    """Keyboard to select groups (filled dynamically in handlers)."""
    from app.groups.repositories import GroupRepository

    # This is a placeholder; the real keyboard is built in handlers with a session.
    return grid([("Загрузка групп...", "schedule_changes:fsm:groups_loading")], columns=1)


def confirm_keyboard() -> InlineKeyboardMarkup:
    """Confirm publishing a change."""
    return grid(
        [("✅ Опубликовать", "schedule_changes:fsm:publish"), ("❌ Отмена", "schedule_changes:fsm:cancel")],
        columns=2,
    )


def back_to_admin_keyboard() -> InlineKeyboardMarkup:
    return grid([("◀️ Назад", "schedule_changes:admin:menu")], columns=1)


def change_list_keyboard(
    changes: list[tuple[int, str]], back_callback: str = "schedule_changes:admin:menu"
) -> InlineKeyboardMarkup:
    """Keyboard listing changes."""
    buttons = [(title, f"schedule_changes:view:{cid}") for cid, title in changes]
    buttons.append(("◀️ Назад", back_callback))
    return grid(buttons, columns=1)
