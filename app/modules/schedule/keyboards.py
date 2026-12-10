"""Keyboards for the schedule module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    """Main user menu for the schedule module."""
    buttons = [
        ("📅 Сегодня", "schedule:today"),
        ("📆 Завтра", "schedule:tomorrow"),
        ("🗓 На неделю", "schedule:week"),
        ("📋 Все занятия", "schedule:all"),
        ("◀️ Назад", "schedule:menu"),
    ]
    return grid(buttons, columns=2)


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """Admin menu for the schedule module."""
    buttons = [
        ("➕ Создать занятие", "schedule:admin:create"),
        ("📋 Все занятия", "schedule:admin:all"),
        ("📅 На сегодня", "schedule:admin:today"),
        ("📋 На неделю", "schedule:admin:week"),
        ("🔔 Опубликовать", "schedule:admin:publish"),
        ("✏️ Редактировать", "schedule:admin:edit"),
        ("⛔ Отменить", "schedule:admin:cancel"),
        ("🗑 Удалить", "schedule:admin:delete"),
        ("📋 Копировать", "schedule:admin:copy"),
        ("🆓 Свободные слоты", "schedule:admin:free_slots"),
        ("◀️ Назад", "schedule:admin:menu"),
    ]
    return grid(buttons, columns=2)


def back_to_admin_keyboard() -> InlineKeyboardMarkup:
    return grid([("◀️ Назад", "schedule:admin:menu")], columns=1)
