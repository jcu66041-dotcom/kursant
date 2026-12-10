"""Unified notification service.

Every outbound message flows through this service — functional modules never
call the Telegram API directly. Personal messages are enqueued as
:class:`Notification` rows; broadcasts to groups/users are staged as
:class:`NotificationBatch` rows and expanded by the worker; a delivery worker
sends due rows with rate-limiting, retries and Telegram-specific error handling.

The producer only ever writes database rows (no I/O), so a domain change and
its notification can commit atomically — the transactional outbox pattern.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Protocol

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.core.logging import get_logger
from app.core.notifications.models import (
    Notification,
    NotificationBatch,
    NotificationDelivery,
)
from app.core.notifications.rate_limit import RateLimiter
from app.db.enums import (
    DeliveryStatus,
    NotificationBatchStatus,
    NotificationChannel,
    NotificationStatus,
    NotificationTargetType,
)
from app.db.mixins import utcnow
from app.groups.models import GroupMember
from app.users.models import User

logger = get_logger(__name__)

#: Exception class names that mean "never retry" (user blocked bot, chat gone).
_PERMANENT_ERRORS = {
    "TelegramForbiddenError",
    "ChatNotFound",
    "UserDeactivated",
    "TelegramBadRequest",
    "TelegramUnauthorizedError",
}


class MessageSender(Protocol):
    """Minimal interface for a Telegram sender (satisfied by ``aiogram.Bot``).

    Returns the sent message (with a ``message_id`` attribute) on success.
    """

    async def send_message(
        self, chat_id: int, text: str, reply_markup: Any = None, **kwargs: Any
    ) -> Any: ...


class NotificationService:
    """Enqueues, expands and delivers notifications."""

    def __init__(self, rate_limit_per_second: int = 25) -> None:
        self._limiter = RateLimiter(rate_limit_per_second)

    # ------------------------------------------------------------------ enqueue

    async def enqueue(
        self,
        session: Any,
        *,
        recipient_id: int,
        type: str,
        title: str = "",
        body: str = "",
        payload: dict[str, Any] | None = None,
        channel: str = NotificationChannel.TELEGRAM.value,
        priority: int = 0,
        scheduled_for: Any | None = None,
        dedup_key: str | None = None,
    ) -> Notification | None:
        """Create a personal notification and its delivery row (no I/O).

        Returns ``None`` when ``dedup_key`` was already used (idempotent skip).
        The caller commits; the delivery worker performs the actual send.
        """
        payload = payload or {}
        if dedup_key is not None:
            existing = (
                await session.execute(
                    select(Notification.id).where(Notification.dedup_key == dedup_key)
                )
            ).scalar_one_or_none()
            if existing is not None:
                return None

        notification = Notification(
            type=type,
            recipient_id=recipient_id,
            channel=channel,
            title=title,
            body=body,
            payload=payload,
            priority=priority,
            scheduled_for=scheduled_for,
            dedup_key=dedup_key,
            status=NotificationStatus.CREATED.value,
        )
        session.add(notification)
        await session.flush()  # assign notification.id (dedup race -> IntegrityError)

        session.add(
            NotificationDelivery(
                notification_id=notification.id,
                channel=channel,
                status=DeliveryStatus.PENDING.value,
                available_at=scheduled_for or utcnow(),
            )
        )
        await session.flush()
        return notification

    async def cancel(self, session: Any, notification_id: int) -> bool:
        """Cancel a not-yet-sent notification (e.g. a stale reminder)."""
        notification = await session.get(Notification, notification_id)
        if notification is None or notification.is_sent:
            return False
        notification.status = NotificationStatus.CANCELLED.value
        for delivery in notification.deliveries:
            if delivery.status == DeliveryStatus.PENDING.value:
                delivery.status = DeliveryStatus.FAILED.value
        await session.flush()
        return True

    async def mark_acknowledged(self, session: Any, notification_id: int) -> bool:
        """Mark a notification as confirmed by the recipient."""
        notification = await session.get(Notification, notification_id)
        if notification is None:
            return False
        notification.status = NotificationStatus.ACKNOWLEDGED.value
        notification.acknowledged_at = utcnow()
        await session.flush()
        return True

    # ----------------------------------------------------------------- broadcast

    async def enqueue_batch(
        self,
        session: Any,
        *,
        type: str,
        title: str = "",
        body: str = "",
        payload: dict[str, Any] | None = None,
        target_type: str = NotificationTargetType.USERS.value,
        target_ids: list[int] | None = None,
        channel: str = NotificationChannel.TELEGRAM.value,
        priority: int = 0,
        scheduled_for: Any | None = None,
        dedup_key: str | None = None,
        created_by: int | None = None,
    ) -> NotificationBatch | None:
        """Stage a broadcast (to groups / users / everyone).

        Returns ``None`` if ``dedup_key`` was already used. Expansion into
        personal notifications happens later via :meth:`expand_pending_batches`.
        """
        if dedup_key is not None:
            existing = (
                await session.execute(
                    select(NotificationBatch.id).where(
                        NotificationBatch.dedup_key == dedup_key
                    )
                )
            ).scalar_one_or_none()
            if existing is not None:
                return None
        batch = NotificationBatch(
            type=type,
            title=title,
            body=body,
            payload=payload or {},
            target_type=target_type,
            target_ids=target_ids or [],
            channel=channel,
            priority=priority,
            scheduled_for=scheduled_for,
            dedup_key=dedup_key,
            created_by=created_by,
            status=NotificationBatchStatus.PENDING.value,
        )
        session.add(batch)
        await session.flush()
        return batch

    async def expand_pending_batches(self, session: Any, *, limit: int = 20) -> int:
        """Resolve pending broadcasts into personal notifications (idempotent)."""
        result = await session.execute(
            select(NotificationBatch)
            .where(NotificationBatch.status == NotificationBatchStatus.PENDING.value)
            .order_by(NotificationBatch.id)
            .limit(limit)
        )
        batches = list(result.scalars().all())
        for batch in batches:
            await self._expand_batch(session, batch)
        await session.commit()
        return len(batches)

    async def _expand_batch(self, session: Any, batch: NotificationBatch) -> None:
        recipient_ids = await self._resolve_recipients(session, batch)
        for user_id in recipient_ids:
            await self.enqueue(
                session,
                recipient_id=user_id,
                type=batch.type,
                title=batch.title,
                body=batch.body,
                payload=batch.payload,
                channel=batch.channel,
                priority=batch.priority,
                scheduled_for=batch.scheduled_for,
                # Per-recipient idempotency key makes expansion re-runnable.
                dedup_key=f"batch:{batch.id}:{user_id}",
            )
        batch.status = NotificationBatchStatus.EXPANDED.value
        batch.expanded_at = utcnow()
        await session.flush()

    async def _resolve_recipients(self, session: Any, batch: NotificationBatch) -> list[int]:
        if batch.target_type == NotificationTargetType.ALL.value:
            result = await session.execute(
                select(User.id).where(
                    User.is_blocked.is_(False), User.bot_started.is_(True)
                )
            )
            return [row[0] for row in result.all()]

        if batch.target_type == NotificationTargetType.GROUPS.value:
            if not batch.target_ids:
                return []
            result = await session.execute(
                select(GroupMember.user_id)
                .where(GroupMember.group_id.in_(batch.target_ids))
                .distinct()
            )
            return [row[0] for row in result.all()]

        # Default: explicit user IDs.
        result = await session.execute(
            select(User.id).where(
                User.id.in_(batch.target_ids), User.is_blocked.is_(False)
            )
        )
        return [row[0] for row in result.all()]

    # ------------------------------------------------------------------ delivery

    async def deliver_pending(
        self,
        session: Any,
        sender: MessageSender,
        *,
        limit: int = 100,
        max_attempts: int = 5,
        base_delay_seconds: int = 5,
    ) -> int:
        """Claim and send due notifications, updating statuses and retries."""
        now = utcnow()
        result = await session.execute(
            select(NotificationDelivery)
            .join(Notification, NotificationDelivery.notification_id == Notification.id)
            .options(
                selectinload(NotificationDelivery.notification).selectinload(
                    Notification.recipient
                )
            )
            .where(
                NotificationDelivery.status == DeliveryStatus.PENDING.value,
                NotificationDelivery.available_at <= now,
                Notification.status.in_(
                    (
                        NotificationStatus.CREATED.value,
                        NotificationStatus.QUEUED.value,
                    )
                ),
                or_(
                    Notification.scheduled_for.is_(None),
                    Notification.scheduled_for <= now,
                ),
            )
            .order_by(Notification.priority.desc(), Notification.id, NotificationDelivery.id)
            .limit(limit)
        )
        deliveries = list(result.scalars().all())
        for delivery in deliveries:
            await self._deliver_one(session, sender, delivery, max_attempts, base_delay_seconds)
        await session.commit()
        return len(deliveries)

    async def _deliver_one(
        self,
        session: Any,
        sender: MessageSender,
        delivery: NotificationDelivery,
        max_attempts: int,
        base_delay_seconds: int,
    ) -> None:
        notification = delivery.notification
        recipient: User | None = notification.recipient

        if recipient is None or recipient.is_blocked or not recipient.bot_started:
            self._fail(delivery, notification, "recipient not reachable (blocked or bot not started)")
            await session.flush()
            return

        # Claim: mark in-flight so no other worker sends the same message.
        delivery.status = DeliveryStatus.SENDING.value
        notification.status = NotificationStatus.SENDING.value
        await session.flush()

        text = "\n\n".join(part for part in (notification.title, notification.body) if part)
        reply_markup = _build_reply_markup(notification.payload)
        try:
            await self._limiter.acquire()
            sent = await sender.send_message(
                chat_id=recipient.telegram_id, text=text, reply_markup=reply_markup
            )
        except Exception as exc:  # noqa: BLE001 - classified below
            self._handle_error(delivery, notification, exc, max_attempts, base_delay_seconds)
            await session.flush()
            return

        delivery.attempts += 1
        delivery.status = DeliveryStatus.SENT.value
        delivery.sent_at = utcnow()
        delivery.last_error = None
        delivery.external_id = str(getattr(sent, "message_id", "") or "")
        notification.status = NotificationStatus.SENT.value
        await session.flush()

    def _handle_error(
        self,
        delivery: NotificationDelivery,
        notification: Notification,
        exc: Exception,
        max_attempts: int,
        base_delay_seconds: int,
    ) -> None:
        logger.warning("Notification %s delivery failed: %s", notification.id, exc)
        delivery.attempts += 1
        delivery.last_error = f"{type(exc).__name__}: {exc}"[:2000]

        retry_after = getattr(exc, "retry_after", None)
        error_name = type(exc).__name__

        if retry_after:  # Telegram asked us to slow down (429).
            delay = int(retry_after)
        elif error_name in _PERMANENT_ERRORS:
            self._fail(delivery, notification, delivery.last_error)
            return
        else:
            delay = base_delay_seconds * (2 ** (delivery.attempts - 1))

        if delivery.attempts >= max_attempts:
            self._fail(delivery, notification, delivery.last_error)
            return

        delivery.status = DeliveryStatus.PENDING.value
        delivery.available_at = utcnow() + timedelta(seconds=delay)
        notification.status = NotificationStatus.QUEUED.value

    @staticmethod
    def _fail(
        delivery: NotificationDelivery, notification: Notification, reason: str
    ) -> None:
        delivery.status = DeliveryStatus.FAILED.value
        delivery.last_error = reason
        notification.status = NotificationStatus.FAILED.value

    # ------------------------------------------------------------------- requeue

    async def requeue_failed(self, session: Any, *, limit: int = 500) -> int:
        """Reset failed deliveries so the worker retries them (admin action)."""
        now = utcnow()
        result = await session.execute(
            select(NotificationDelivery)
            .where(NotificationDelivery.status == DeliveryStatus.FAILED.value)
            .limit(limit)
        )
        deliveries = list(result.scalars().all())
        for delivery in deliveries:
            delivery.status = DeliveryStatus.PENDING.value
            delivery.available_at = now
            delivery.attempts = 0
            delivery.last_error = None
            delivery.notification.status = NotificationStatus.QUEUED.value
        await session.commit()
        return len(deliveries)

    # -------------------------------------------------------------------- stats

    async def count_by_status(self, session: Any) -> dict[str, int]:
        result = await session.execute(
            select(Notification.status, func.count(Notification.id)).group_by(
                Notification.status
            )
        )
        return dict(result.all())


def _build_reply_markup(payload: dict[str, Any]) -> Any:
    """Build an aiogram inline keyboard from ``payload["reply_markup"]``.

    The payload shape is Telegram-neutral JSON:
    ``{"inline_keyboard": [[{"text": ..., "callback_data": ...}], ...]}``.
    Returns ``None`` when no markup is present.
    """
    markup = (payload or {}).get("reply_markup")
    if not markup:
        return None
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    rows = markup.get("inline_keyboard", [])
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(**button) for button in row] for row in rows
        ]
    )
