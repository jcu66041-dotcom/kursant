"""In-process event bus with transactional outbox support.

Two delivery modes:

* **transactional** — ``publish(event, session=...)`` appends the event to the
  ``outbox_events`` table inside the caller's DB transaction; a background
  worker later calls :meth:`dispatch_pending` to deliver it. This is the
  reliable mode for important events.
* **immediate** — ``publish(event)`` (no session) invokes subscribers in
  process, used for tests and non-critical fan-out.

Delivery is *at-least-once*; subscribers must be idempotent and are guarded by
a per-consumer :class:`~app.core.events.dedup.Deduplicator`.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import select

from app.core.events.base import DomainEvent
from app.core.events.dedup import Deduplicator, InMemoryDeduplicator
from app.core.events.models import OutboxEvent
from app.core.logging import get_logger
from app.db.enums import OutboxStatus
from app.db.mixins import utcnow

if TYPE_CHECKING:  # pragma: no cover
    pass

EventHandler = Callable[[DomainEvent], Awaitable[None]]

logger = get_logger(__name__)


class EventBus:
    """Publishes domain events and delivers them to subscribed handlers."""

    def __init__(self, deduplicator: Deduplicator | None = None) -> None:
        self._handlers: dict[str, list[tuple[str, EventHandler]]] = defaultdict(list)
        self._deduplicator = deduplicator or InMemoryDeduplicator()

    # --- subscription ----------------------------------------------------------

    def subscribe(
        self, event_type: str, handler: EventHandler, *, consumer: str | None = None
    ) -> None:
        """Register ``handler`` for ``event_type``.

        ``consumer`` is the idempotency namespace for deduplication; it defaults
        to the handler's fully-qualified name.
        """
        consumer = consumer or f"{handler.__module__}.{handler.__qualname__}"
        self._handlers[event_type].append((consumer, handler))

    def handler_count(self, event_type: str | None = None) -> int:
        if event_type is not None:
            return len(self._handlers.get(event_type, ()))
        return sum(len(h) for h in self._handlers.values())

    # --- publishing --------------------------------------------------------------

    async def publish(self, event: DomainEvent, session: Any | None = None) -> None:
        """Publish an event (see class docstring for the two modes)."""
        if session is not None:
            session.add(
                OutboxEvent(
                    event_id=event.event_id,
                    event_type=event.type,
                    version=event.version,
                    payload=event.payload,
                    aggregate_type=event.aggregate_type,
                    aggregate_id=event.aggregate_id,
                    status=OutboxStatus.PENDING.value,
                    created_at=event.created_at,
                )
            )
            return
        await self._dispatch(event)

    async def _dispatch(self, event: DomainEvent) -> None:
        """Deliver an event to every matching subscriber (idempotent)."""
        handlers = self._handlers.get(event.type, [])
        for consumer, handler in handlers:
            if self._deduplicator.already_processed(event.event_id, consumer):
                continue
            await handler(event)
            self._deduplicator.mark_processed(event.event_id, consumer)

    # --- outbox dispatching --------------------------------------------------------

    async def dispatch_pending(
        self,
        session: Any,
        *,
        limit: int = 100,
        max_attempts: int = 5,
        base_delay_seconds: int = 5,
        visibility_timeout_seconds: int = 300,
    ) -> int:
        """Claim and deliver pending outbox events.

        Events are claimed by bumping ``available_at`` into the future (so a
        concurrent worker skips them), then delivered. Failed events are
        retried with exponential backoff until ``max_attempts``, after which
        they move to ``dead`` for manual inspection.
        """
        now = utcnow()
        result = await session.execute(
            select(OutboxEvent)
            .where(
                OutboxEvent.status == OutboxStatus.PENDING.value,
                OutboxEvent.available_at <= now,
            )
            .order_by(OutboxEvent.created_at, OutboxEvent.id)
            .limit(limit)
        )
        rows = list(result.scalars().all())
        if not rows:
            return 0

        # Claim: push availability out so only this worker processes each row.
        for row in rows:
            row.attempts += 1
            row.available_at = now + timedelta(seconds=visibility_timeout_seconds)
        await session.flush()

        for row in rows:
            event = DomainEvent(
                type=row.event_type,
                event_id=row.event_id,
                version=row.version,
                created_at=row.created_at,
                payload=row.payload or {},
                aggregate_type=row.aggregate_type,
                aggregate_id=row.aggregate_id,
            )
            try:
                await self._dispatch(event)
            except asyncio.CancelledError:  # pragma: no cover
                raise
            except Exception as exc:  # noqa: BLE001 - any subscriber error is handled
                logger.exception("Event %s dispatch failed", row.event_id)
                row.last_error = f"{type(exc).__name__}: {exc}"[:2000]
                if row.attempts >= max_attempts:
                    row.status = OutboxStatus.DEAD.value
                else:
                    row.status = OutboxStatus.PENDING.value
                    delay = base_delay_seconds * (2 ** (row.attempts - 1))
                    row.available_at = utcnow() + timedelta(seconds=delay)
                continue
            row.status = OutboxStatus.DISPATCHED.value
            row.processed_at = utcnow()

        await session.commit()
        return len(rows)
