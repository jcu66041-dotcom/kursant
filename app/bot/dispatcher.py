"""Telegram bot wiring: dispatcher, middlewares, handler and command registration."""

from __future__ import annotations

from aiogram import Bot, Dispatcher
from aiogram.types import BotCommand

from app.bot.middlewares import (
    DatabaseSessionMiddleware,
    ErrorHandlerMiddleware,
    UserMiddleware,
)
from app.core.modules.registry import module_registry

DEFAULT_COMMANDS: list[BotCommand] = [
    BotCommand(command="start", description="Начать работу / регистрация"),
    BotCommand(command="menu", description="Главное меню"),
    BotCommand(command="profile", description="Мой профиль"),
    BotCommand(command="help", description="Справка"),
]


def create_dispatcher() -> Dispatcher:
    """Create a Dispatcher with the standard middleware chain.

    Registration order defines the nesting: the first middleware is outermost.
    ErrorHandler → DatabaseSession → User → handler.
    """
    dp = Dispatcher()
    dp.update.outer_middleware(ErrorHandlerMiddleware())
    dp.update.outer_middleware(DatabaseSessionMiddleware())
    dp.update.outer_middleware(UserMiddleware())
    return dp


def register_core_handlers(dp: Dispatcher) -> None:
    """Attach the always-on core routers (users, admin)."""
    from app.admin.handlers import router as admin_router
    from app.users.handlers import router as users_router

    dp.include_router(users_router)
    dp.include_router(admin_router)


def register_module_handlers(dp: Dispatcher, enabled_names: set[str]) -> None:
    """Attach handlers of currently-enabled modules only."""
    for module in module_registry.all():
        if module.name in enabled_names:
            module.register_handlers(dp)


async def set_bot_commands(bot: Bot, enabled_names: set[str]) -> None:
    """Publish the default plus module-provided bot commands."""
    commands = list(DEFAULT_COMMANDS)
    for module in module_registry.all():
        if module.name in enabled_names:
            for spec in module.register_commands():
                commands.append(BotCommand(command=spec.command, description=spec.description))
    await bot.set_my_commands(commands)
