"""Duties module enumerations."""

from __future__ import annotations

from enum import StrEnum


class DutyStatus(StrEnum):
    SCHEDULED = "scheduled"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class DutyReminderStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    CANCELLED = "cancelled"


#: Default reminder offsets in minutes before the duty starts (24h, 1h).
DEFAULT_REMINDER_OFFSETS_MINUTES: tuple[int, ...] = (1440, 60)
