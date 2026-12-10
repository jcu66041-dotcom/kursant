"""Celery tasks: the background half of the architecture.

Each task runs its async body in a fresh event loop via ``asyncio.run``. The
worker process initialises installed modules once so that event-bus
subscriptions are registered before any event is dispatched.
"""

from __future__ import annotations

import asyncio
import threading

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.container import event_bus, make_module_context, notification_service
from app.core.database import session_factory
from app.core.logging import get_logger
from app.core.modules.registry import module_registry

logger = get_logger(__name__)

_ready = False
_ready_lock = threading.Lock()


async def _ensure_worker_ready() -> None:
    """Discover modules and run their ``initialize`` hook exactly once."""
    global _ready
    with _ready_lock:
        if _ready:
            return
        module_registry.discover()
    ctx = make_module_context(bot=None, dispatcher=None)
    for module in module_registry.all():
        await module.initialize(ctx)
    with _ready_lock:
        _ready = True


async def _dispatch_outbox() -> int:
    await _ensure_worker_ready()
    async with session_factory() as session:
        return await event_bus.dispatch_pending(
            session,
            max_attempts=settings.notification_max_attempts,
            base_delay_seconds=settings.notification_retry_base_delay,
        )


async def _deliver_notifications() -> int:
    from aiogram import Bot  # local import: worker only

    bot = Bot(token=settings.bot_token)
    try:
        async with session_factory() as session:
            return await notification_service.deliver_pending(
                session,
                bot,
                max_attempts=settings.notification_max_attempts,
                base_delay_seconds=settings.notification_retry_base_delay,
            )
    finally:
        await bot.session.close()


async def _expand_notification_batches() -> int:
    async with session_factory() as session:
        return await notification_service.expand_pending_batches(session)


async def _send_duty_reminders() -> int:
    from app.modules.duties.services import duty_service  # local import: module

    async with session_factory() as session:
        return await duty_service.send_due_reminders(session)


async def _archive_lost_found_items() -> int:
    from app.modules.lost_found.services import lost_found_service  # local import: module

    async with session_factory() as session:
        return await lost_found_service.archive_expired(session)


@celery_app.task(name="app.core.tasks.dispatch_outbox")
def dispatch_outbox() -> int:
    return asyncio.run(_dispatch_outbox())


@celery_app.task(name="app.core.tasks.deliver_notifications")
def deliver_notifications() -> int:
    return asyncio.run(_deliver_notifications())


@celery_app.task(name="app.core.tasks.expand_notification_batches")
def expand_notification_batches() -> int:
    return asyncio.run(_expand_notification_batches())


@celery_app.task(name="app.core.tasks.send_duty_reminders")
def send_duty_reminders() -> int:
    return asyncio.run(_send_duty_reminders())


@celery_app.task(name="app.core.tasks.archive_lost_found_items")
def archive_lost_found_items() -> int:
    return asyncio.run(_archive_lost_found_items())
