"""Keyboards for the schedule module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    """Main user menu for the schedule module."""
    buttons = [
        ("📅 На сегодня", "schedule:today"),
        ("📆 На неделю", "schedule:week"),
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
        ("⛔ Отменить занятие", "schedule:admin:cancel"),
        ("◀️ Назад", "schedule:admin:menu"),
    ]
    return grid(buttons, columns=2)


def back_to_admin_keyboard() -> InlineKeyboardMarkup:
    return grid([("◀️ Назад", "schedule:admin:menu")], columns=1)
