"""Dynamic main menu construction.

The menu is assembled at request time from (a) the fixed core entries and (b)
the menu items contributed by currently-enabled modules. Permission filtering
is applied per user so nobody sees entries they cannot use.
"""

from __future__ import annotations

from typing import Any

from aiogram.types import InlineKeyboardMarkup

from app.core.authorization import load_permissions
from app.core.modules.registry import module_registry
from app.shared.keyboards import grid

#: Fixed entries always appended after module entries.
CORE_MENU_ITEMS: list[tuple[str, str]] = [
    ("👤 Мой профиль", "menu:profile"),
    ("⚙️ Настройки", "menu:settings"),
]

PROFILE_CALLBACK = "menu:profile"
SETTINGS_CALLBACK = "menu:settings"


async def build_main_menu(session: Any, user: Any) -> InlineKeyboardMarkup:
    """Build the inline main-menu keyboard for ``user``."""
    enabled = await module_registry.get_enabled_names(session)
    permissions = await load_permissions(session, user)
    items = module_registry.build_menu(
        enabled, permissions, is_superadmin=("*" in permissions)
    )
    buttons = [(item.title, item.callback) for item in items]
    buttons.extend(CORE_MENU_ITEMS)
    return grid(buttons, columns=2)
