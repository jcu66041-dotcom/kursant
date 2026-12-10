"""Persistence for the unified notification system.

Three tables model the full delivery pipeline:

* ``notification_batches`` — a broadcast targeting a set of groups/users/all,
  expanded into individual ``notifications`` by the worker;
* ``notifications`` — one outbound message to one user on one channel;
* ``notification_deliveries`` — the delivery journal (attempts, status, errors).
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.enums import (
    DeliveryStatus,
    NotificationBatchStatus,
    NotificationChannel,
    NotificationStatus,
    NotificationTargetType,
)
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin, utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.users.models import User


class NotificationBatch(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A broadcast to a set of recipients, expanded into personal notifications."""

    __tablename__ = "notification_batches"

    type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    channel: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationChannel.TELEGRAM.value
    )
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationBatchStatus.PENDING.value, index=True
    )
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    target_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationTargetType.USERS.value
    )
    #: Group or user IDs (empty list for ``ALL``).
    target_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    dedup_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    expanded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<NotificationBatch {self.id} {self.type} {self.status}>"


class Notification(Base, IntPrimaryKeyMixin, TimestampMixin):
    """An outbound notification addressed to one user on one channel."""

    __tablename__ = "notifications"

    type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recipient_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationChannel.TELEGRAM.value
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    payload: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationStatus.CREATED.value, index=True
    )
    scheduled_for: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    #: Idempotency key — the same logical message is never enqueued twice.
    dedup_key: Mapped[str | None] = mapped_column(
        String(128), nullable=True, unique=True, index=True
    )
    #: Provenance: which broadcast produced this notification (soft reference).
    batch_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    #: Set when the recipient confirmed receipt (duty acknowledgements).
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    recipient: Mapped[User] = relationship()  # noqa: F821
    deliveries: Mapped[list[NotificationDelivery]] = relationship(
        back_populates="notification", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def is_sent(self) -> bool:
        return self.status in (NotificationStatus.SENT.value, NotificationStatus.ACKNOWLEDGED.value)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Notification {self.id} {self.type} {self.status}>"


class NotificationDelivery(Base, IntPrimaryKeyMixin, TimestampMixin):
    """Delivery journal: attempts and final state for one notification."""

    __tablename__ = "notification_deliveries"

    notification_id: Mapped[int] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    channel: Mapped[str] = mapped_column(
        String(16), nullable=False, default=NotificationChannel.TELEGRAM.value
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DeliveryStatus.PENDING.value, index=True
    )
    attempts: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, index=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: Telegram message id (delivery journal reference).
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    notification: Mapped[Notification] = relationship(back_populates="deliveries")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<NotificationDelivery {self.id} {self.status}>"
