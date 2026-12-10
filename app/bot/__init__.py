"""Telegram bot layer: dispatcher, middlewares and dynamic menu."""

from app.bot.dispatcher import (
    DEFAULT_COMMANDS,
    create_dispatcher,
    register_core_handlers,
    register_module_handlers,
    set_bot_commands,
)
from app.bot.menu import build_main_menu

__all__ = [
    "DEFAULT_COMMANDS",
    "create_dispatcher",
    "register_core_handlers",
    "register_module_handlers",
    "set_bot_commands",
    "build_main_menu",
]
