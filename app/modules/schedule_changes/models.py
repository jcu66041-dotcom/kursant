"""Schedule changes ORM models.

A :class:`ScheduleChange` records a modification to an existing lesson or a new
ad-hoc lesson. Every change keeps the original values so students can see what
was modified, by whom and why.

:class:`ScheduleChangeHistory` stores an immutable snapshot of every field
change (audit trail) so the system never loses the history of a lesson.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group
    from app.modules.schedule.models import Schedule
    from app.users.models import User

# ScheduleChange <-> Group (many-to-many).
schedule_change_groups = Table(
    "schedule_change_groups",
    Base.metadata,
    Column(
        "change_id",
        BigInteger,
        ForeignKey("schedule_changes.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id",
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class ChangeType(StrEnum):
    """Type of schedule change."""

    CANCEL = "cancel"
    RESCHEDULE = "reschedule"
    CHANGE_TEACHER = "change_teacher"
    CHANGE_LOCATION = "change_location"
    CHANGE_SUBJECT = "change_subject"
    ADD_LESSON = "add_lesson"
    OTHER = "other"


#: Human-readable labels for change types.
CHANGE_TYPE_LABELS: dict[str, str] = {
    ChangeType.CANCEL: "Отмена",
    ChangeType.RESCHEDULE: "Перенос",
    ChangeType.CHANGE_TEACHER: "Замена преподавателя",
    ChangeType.CHANGE_LOCATION: "Замена аудитории",
    ChangeType.CHANGE_SUBJECT: "Замена предмета",
    ChangeType.ADD_LESSON: "Внеплановое занятие",
    ChangeType.OTHER: "Другое",
}


class ChangeStatus(StrEnum):
    """Lifecycle status of a change."""

    DRAFT = "draft"
    PUBLISHED = "published"
    CANCELLED = "cancelled"


class ScheduleChange(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single scheduled change to one or more groups."""

    __tablename__ = "schedule_changes"

    change_type: Mapped[str] = mapped_column(
        String(32), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ChangeStatus.DRAFT.value, index=True
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_urgent: Mapped[bool] = mapped_column(
        default=False, nullable=False, index=True
    )
    #: Original lesson this change modifies (None for ad-hoc lessons).
    original_schedule_id: Mapped[int | None] = mapped_column(
        ForeignKey("schedules.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: New date/time for the change.
    starts_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: New location (if changed).
    location: Mapped[str | None] = mapped_column(String(256), nullable=True)
    #: New teacher (if changed).
    teacher: Mapped[str | None] = mapped_column(String(256), nullable=True)
    #: New subject (if changed).
    subject: Mapped[str | None] = mapped_column(String(256), nullable=True)
    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    groups: Mapped[list[Group]] = relationship(  # noqa: F821
        secondary=schedule_change_groups, lazy="selectin"
    )
    creator: Mapped[User] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChange.created_by]"
    )
    publisher: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChange.published_by]"
    )
    original_lesson: Mapped[Schedule | None] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChange.original_schedule_id]"
    )

    @property
    def type_label(self) -> str:
        return CHANGE_TYPE_LABELS.get(self.change_type, self.change_type)

    @property
    def is_published(self) -> bool:
        return self.status == ChangeStatus.PUBLISHED.value

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ScheduleChange {self.id} {self.change_type} {self.status}>"


class ScheduleChangeHistory(Base, IntPrimaryKeyMixin, TimestampMixin):
    """Immutable snapshot of a single field change on a lesson."""

    __tablename__ = "schedule_change_history"

    schedule_id: Mapped[int] = mapped_column(
        ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    change_id: Mapped[int | None] = mapped_column(
        ForeignKey("schedule_changes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    changed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    schedule: Mapped[Schedule] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChangeHistory.schedule_id]"
    )
    change: Mapped[ScheduleChange | None] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChangeHistory.change_id]"
    )
    author: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[ScheduleChangeHistory.changed_by]"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ScheduleChangeHistory {self.schedule_id}.{self.field_name}>"
