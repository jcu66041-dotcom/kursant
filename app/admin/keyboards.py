"""Admin panel keyboards."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid

ADMIN_MENU: list[tuple[str, str]] = [
    ("📋 Наряды", "duty:admin"),
    ("🧩 Модули", "admin:modules"),
    ("✉️ Приглашения", "admin:invitations"),
    ("👥 Группы", "admin:groups"),
    ("👤 Пользователи", "admin:users"),
]


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(ADMIN_MENU, columns=2)
