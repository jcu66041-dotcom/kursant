"""Process-wide wiring of shared services.

The bot and the Celery worker both import these singletons, so every module and
task shares one event bus and one notification service. Tests may instantiate
their own copies directly.
"""

from __future__ import annotations

from app.core.config import settings
from app.core.events.bus import EventBus
from app.core.notifications.service import NotificationService

#: Shared internal event bus (in-memory dedup by default).
event_bus = EventBus()

#: Unified notification service (rate limit from settings).
notification_service = NotificationService(
    rate_limit_per_second=settings.telegram_rate_limit
)


def make_module_context(bot: object | None = None, dispatcher: object | None = None):
    """Build the :class:`ModuleContext` handed to modules at initialize."""
    from app.core.database import session_factory  # local import: avoid cycle
    from app.core.modules.base import ModuleContext
    from app.core.modules.registry import module_registry

    return ModuleContext(
        bot=bot,
        dispatcher=dispatcher,
        registry=module_registry,
        event_bus=event_bus,
        notifications=notification_service,
        session_factory=session_factory,
        settings=settings,
    )
