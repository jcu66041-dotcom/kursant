"""Schedule ORM models.

A :class:`Schedule` is a single lesson (lecture, practice, lab, exam) bound to
one or more study groups. Occurrences can repeat weekly; each occurrence
stores its own date/time so one-off changes are possible without touching the
template.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    String,
    Table,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin
from app.modules.schedule.enums import ScheduleType

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group
    from app.users.models import User

# Schedule <-> Group (many-to-many).
schedule_groups = Table(
    "schedule_groups",
    Base.metadata,
    Column(
        "schedule_id",
        BigInteger,
        ForeignKey("schedules.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id",
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Schedule(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single scheduled lesson with time, place, subject and teacher."""

    __tablename__ = "schedules"

    title: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    subject: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    schedule_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ScheduleType.PRACTICE.value, index=True
    )
    location: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    teacher: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    is_cancelled: Mapped[bool] = mapped_column(
        default=False, nullable=False, index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)

    groups: Mapped[list[Group]] = relationship(  # noqa: F821
        secondary=schedule_groups, lazy="selectin"
    )
    creator: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[Schedule.created_by]"
    )

    @property
    def type_label(self) -> str:
        from app.modules.schedule.enums import SCHEDULE_TYPE_LABELS

        return SCHEDULE_TYPE_LABELS.get(self.schedule_type, self.schedule_type)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Schedule {self.id} {self.title} {self.starts_at}>"
