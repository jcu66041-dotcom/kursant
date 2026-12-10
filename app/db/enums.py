"""Enumerations shared across subsystems.

Values are stored as plain strings in the database (no native ``ENUM`` types)
so that both PostgreSQL and the SQLite test backend behave identically.
"""

from __future__ import annotations

from enum import StrEnum


class NotificationChannel(StrEnum):
    TELEGRAM = "telegram"


class NotificationStatus(StrEnum):
    """Lifecycle of a single personal notification.

    ``CREATED`` is written by the producer in the same transaction as the
    domain change; the delivery worker then moves it through ``QUEUED`` →
    ``SENDING`` → ``SENT`` (or ``FAILED``). ``ACKNOWLEDGED`` is set when the
    user confirms receipt via a "Ознакомлен" button.
    """

    CREATED = "created"
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"
    ACKNOWLEDGED = "acknowledged"
    CANCELLED = "cancelled"


class DeliveryStatus(StrEnum):
    """State of a delivery attempt."""

    PENDING = "pending"
    SENDING = "sending"
    SENT = "sent"
    FAILED = "failed"


class NotificationTargetType(StrEnum):
    """How a broadcast batch selects its recipients."""

    USERS = "users"
    GROUPS = "groups"
    ALL = "all"


class NotificationBatchStatus(StrEnum):
    PENDING = "pending"
    EXPANDED = "expanded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class OutboxStatus(StrEnum):
    PENDING = "pending"
    DISPATCHED = "dispatched"
    FAILED = "failed"
    DEAD = "dead"


class InvitationStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    REVOKED = "revoked"
    USED = "used"
