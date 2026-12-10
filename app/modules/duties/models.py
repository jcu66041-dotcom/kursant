"""Duties ORM models.

A :class:`Duty` targets one or more study groups (``duty_groups``) and assigns
individual users (``duty_assignments``). Acknowledgements are stored separately
with their timestamp (``duty_acknowledgements``). Reminders are materialised as
rows in ``duty_reminders`` so they survive worker restarts and can be
recalculated when a duty changes.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin, utcnow
from app.modules.duties.enums import DutyReminderStatus, DutyStatus

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group
    from app.users.models import User

# Duty <-> Group (many-to-many).
duty_groups = Table(
    "duty_groups",
    Base.metadata,
    Column(
        "duty_id",
        BigInteger,
        ForeignKey("duties.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id",
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Duty(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single duty/deжурство (shift) with time, place and instructions."""

    __tablename__ = "duties"

    title: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    location: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DutyStatus.SCHEDULED.value, index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    responsible_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    groups: Mapped[list[Group]] = relationship(  # noqa: F821
        secondary=duty_groups, lazy="selectin"
    )
    assignments: Mapped[list[DutyAssignment]] = relationship(
        back_populates="duty", cascade="all, delete-orphan", lazy="selectin"
    )
    responsible: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[Duty.responsible_id]"
    )
    creator: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[Duty.created_by]"
    )

    @property
    def is_cancelled(self) -> bool:
        return self.status == DutyStatus.CANCELLED.value

    @property
    def is_scheduled(self) -> bool:
        return self.status == DutyStatus.SCHEDULED.value

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Duty {self.id} {self.title} {self.status}>"


class DutyAssignment(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single user assigned to a duty."""

    __tablename__ = "duty_assignments"
    __table_args__ = (UniqueConstraint("duty_id", "user_id", name="uq_duty_assignment"),)

    duty_id: Mapped[int] = mapped_column(
        ForeignKey("duties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )

    duty: Mapped[Duty] = relationship(back_populates="assignments")
    user: Mapped[User] = relationship(lazy="selectin")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DutyAssignment duty={self.duty_id} user={self.user_id}>"


class DutyAcknowledgement(Base, IntPrimaryKeyMixin):
    """Fact and timestamp of a user confirming a duty assignment."""

    __tablename__ = "duty_acknowledgements"
    __table_args__ = (UniqueConstraint("duty_id", "user_id", name="uq_duty_ack"),)

    duty_id: Mapped[int] = mapped_column(
        ForeignKey("duties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    acknowledged_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )

    user: Mapped[User] = relationship(lazy="selectin")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DutyAcknowledgement duty={self.duty_id} user={self.user_id}>"


class DutyReminder(Base, IntPrimaryKeyMixin):
    """A scheduled reminder to one assignee, recomputed when the duty changes."""

    __tablename__ = "duty_reminders"
    __table_args__ = (
        UniqueConstraint("duty_id", "user_id", "offset_minutes", name="uq_duty_reminder"),
    )

    duty_id: Mapped[int] = mapped_column(
        ForeignKey("duties.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    offset_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    send_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=DutyReminderStatus.PENDING.value, index=True
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dedup_key: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)

    duty: Mapped[Duty] = relationship()
    user: Mapped[User] = relationship(lazy="selectin")  # noqa: F821

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DutyReminder {self.id} duty={self.duty_id} @{self.send_at}>"
