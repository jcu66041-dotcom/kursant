"""Duties keyboards: user and admin menus, plus shared builders."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid

USER_MENU: list[tuple[str, str]] = [
    ("🕐 Ближайший наряд", "duty:my:upcoming"),
    ("📋 Все мои наряды", "duty:my:all"),
    ("📚 История", "duty:my:history"),
]

ADMIN_MENU: list[tuple[str, str]] = [
    ("➕ Создать наряд", "duty:admin:create"),
    ("📋 Все наряды", "duty:admin:all"),
    ("👥 Наряды по группам", "duty:admin:groups"),
    ("🕐 Ближайшие наряды", "duty:admin:upcoming"),
    ("✏️ Изменить наряд", "duty:admin:edit"),
    ("⛔ Отменить наряд", "duty:admin:cancel"),
    ("📊 Статистика ознакомления", "duty:admin:stats"),
]


def user_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(USER_MENU, columns=1)


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(ADMIN_MENU, columns=1)
