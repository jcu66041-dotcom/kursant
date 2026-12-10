"""DutyNotify bot entrypoint.

Run locally with ``python -m app.main`` (after ``alembic upgrade head``, or
``create_all`` below for development). In Docker, ``docker/entrypoint.sh`` runs
the Alembic migrations first and then starts this process.
"""

from __future__ import annotations

import asyncio

from aiogram import Bot

from app.bot.dispatcher import (
    create_dispatcher,
    register_core_handlers,
    register_module_handlers,
    set_bot_commands,
)
from app.core.bootstrap import bootstrap
from app.core.config import settings
from app.core.container import make_module_context
from app.core.database import create_all, session_factory
from app.core.logging import configure_logging, get_logger
from app.core.modules.registry import module_registry

logger = get_logger(__name__)


async def main() -> None:
    configure_logging()

    # Register the full ORM schema, discover installed modules, and ensure the
    # schema + seed data exist. In production the schema comes from Alembic;
    # create_all is a safe no-op once tables already exist.
    import app.db.models  # noqa: F401  (registers all tables on Base.metadata)

    module_registry.discover()
    await create_all()

    async with session_factory() as session:
        await bootstrap(session)
        enabled = await module_registry.get_enabled_names(session)

    bot = Bot(token=settings.bot_token)
    dp = create_dispatcher()
    register_core_handlers(dp)
    register_module_handlers(dp, enabled)
    await set_bot_commands(bot, enabled)

    # Hand modules their shared services and let them subscribe to events.
    ctx = make_module_context(bot=bot, dispatcher=dp)
    for module in module_registry.all():
        await module.initialize(ctx)

    logger.info(
        "Starting bot: %d modules installed, %d enabled",
        len(module_registry.installed_names()),
        len(enabled),
    )
    try:
        await dp.start_polling(bot)
    finally:
        for module in module_registry.all():
            await module.shutdown(ctx)
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("Bot stopped")
