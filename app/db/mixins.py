"""Reusable column mixins for SQLAlchemy models.

Convention: **every** datetime is stored as a *naive UTC* value. All conversion
to the organisation timezone happens at the presentation layer (never in the
database), which keeps comparisons, indexes and test fixtures deterministic.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import BigInteger, DateTime, Integer, func
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    """Return the current time as a naive UTC :class:`datetime`."""
    return datetime.now(UTC).replace(tzinfo=None)


class TimestampMixin:
    """Adds ``created_at`` / ``updated_at`` columns with DB-level defaults."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=utcnow,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
        server_default=func.now(),
    )


class IntPrimaryKeyMixin:
    """Adds an auto-incrementing ``id`` primary key.

    ``BIGINT`` on PostgreSQL; ``INTEGER`` on SQLite (where only ``INTEGER
    PRIMARY KEY`` auto-increments), via a type variant so the same metadata
    works for both production and tests.
    """

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
