"""Event ORM models: announcements and participant registrations.

All datetimes are stored as naive UTC; conversion happens in the presentation
layer. Poster images are referenced by Telegram ``file_id`` only.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin, utcnow
from app.modules.events.enums import EventStatus, ParticipantStatus

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group
    from app.users.models import User

# Event <-> Group (many-to-many): targeted audience.
event_groups = Table(
    "event_groups",
    Base.metadata,
    Column(
        "event_id",
        BigInteger,
        ForeignKey("events.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id",
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Event(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A scheduled event with optional registration and capacity limits."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_status_starts", "status", "starts_at"),
        Index("ix_events_deadline", "registration_deadline"),
    )

    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    starts_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    location: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    #: Telegram ``file_id`` for a poster/image (no binary data in the database).
    image_file_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=EventStatus.DRAFT.value, index=True
    )
    #: After this moment registration is closed (optional).
    registration_deadline: Mapped[datetime | None] = mapped_column(
        DateTime, nullable=True
    )
    #: ``None`` means unlimited.
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    waitlist_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )

    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    groups: Mapped[list[Group]] = relationship(
        secondary=event_groups, lazy="selectin"
    )
    participants: Mapped[list[EventParticipant]] = relationship(
        back_populates="event", cascade="all, delete-orphan"
    )

    @property
    def is_published(self) -> bool:
        return self.status == EventStatus.PUBLISHED.value

    @property
    def is_registration_open(self) -> bool:
        if self.status != EventStatus.PUBLISHED.value:
            return False
        now = utcnow()
        if now >= self.starts_at:
            return False
        if self.registration_deadline is not None and now > self.registration_deadline:
            return False
        return True

    @property
    def status_label(self) -> str:
        from app.modules.events.enums import STATUS_LABELS

        return STATUS_LABELS.get(self.status, self.status)

    @property
    def confirmed_count(self) -> int:
        return sum(
            1
            for p in self.participants
            if p.status in {
                ParticipantStatus.REGISTERED.value,
                ParticipantStatus.ATTENDED.value,
            }
        )

    @property
    def free_places(self) -> int | None:
        if self.capacity is None:
            return None
        return max(0, self.capacity - self.confirmed_count)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Event {self.id} {self.title} {self.status}>"


class EventParticipant(Base, IntPrimaryKeyMixin):
    """A user's registration (or waitlist entry) for an event."""

    __tablename__ = "event_participants"
    __table_args__ = (
        UniqueConstraint("event_id", "user_id", name="uq_event_participant"),
        Index("ix_event_participants_event_status", "event_id", "status"),
    )

    event_id: Mapped[int] = mapped_column(
        ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=ParticipantStatus.REGISTERED.value
    )
    #: FIFO position while on the waitlist.
    waitlist_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    event: Mapped[Event] = relationship(back_populates="participants")
    user: Mapped[User] = relationship(lazy="selectin")

    @property
    def status_label(self) -> str:
        from app.modules.events.enums import PARTICIPANT_LABELS

        return PARTICIPANT_LABELS.get(self.status, self.status)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<EventParticipant event={self.event_id} user={self.user_id}>"
