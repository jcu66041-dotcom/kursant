"""Lost & found ORM models.

Photos are referenced by Telegram ``file_id`` only — binary data is never
stored in the database. Personal contacts are kept private and are only shared
through the bot when the reporter explicitly consents.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin, utcnow
from app.modules.lost_found.enums import (
    LostFoundCategory,
    LostFoundStatus,
    LostFoundType,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.users.models import User


class LostFoundItem(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A lost or found item announcement."""

    __tablename__ = "lost_found_items"
    __table_args__ = (
        Index("ix_lost_found_items_status_type", "status", "item_type"),
        Index("ix_lost_found_items_category_date", "category", "event_date"),
    )

    item_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LostFoundType.LOST.value, index=True
    )
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=LostFoundStatus.PENDING.value, index=True
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(
        String(32), nullable=False, default=LostFoundCategory.OTHER.value, index=True
    )
    #: Telegram ``file_id`` (no binary data in the database).
    photo_file_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    event_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(256), nullable=False, default="")

    reporter_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: Explicit opt-in to share the personal contact with responders.
    contact_consent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    #: Private contact info — never rendered in public listings.
    contact: Mapped[str | None] = mapped_column(String(256), nullable=True)

    moderated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    moderated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    moderation_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    matched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    returned_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    #: Set by automatic archiving; archived items disappear from listings.
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    reporter: Mapped[User | None] = relationship(
        foreign_keys="[LostFoundItem.reporter_id]", lazy="selectin"
    )
    responses: Mapped[list[LostFoundResponse]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )

    @property
    def is_public(self) -> bool:
        return self.archived_at is None and self.status in {
            LostFoundStatus.PUBLISHED.value,
            LostFoundStatus.MATCHED.value,
            LostFoundStatus.RETURNED.value,
        }

    @property
    def can_respond(self) -> bool:
        return self.archived_at is None and self.status in {
            LostFoundStatus.PUBLISHED.value,
            LostFoundStatus.MATCHED.value,
        }

    @property
    def type_label(self) -> str:
        from app.modules.lost_found.enums import TYPE_LABELS

        return TYPE_LABELS.get(self.item_type, self.item_type)

    @property
    def status_label(self) -> str:
        from app.modules.lost_found.enums import STATUS_LABELS

        return STATUS_LABELS.get(self.status, self.status)

    def __repr__(self) -> str:  # pragma: no cover
        return f"<LostFoundItem {self.id} {self.item_type} {self.status}>"


class LostFoundResponse(Base, IntPrimaryKeyMixin):
    """A secure response from a bot user about an announcement."""

    __tablename__ = "lost_found_responses"
    __table_args__ = (
        Index("ix_lost_found_responses_item_sender", "item_id", "sender_id"),
    )

    item_id: Mapped[int] = mapped_column(
        ForeignKey("lost_found_items.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    sender_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )

    item: Mapped[LostFoundItem] = relationship(back_populates="responses")
    sender: Mapped[User] = relationship(foreign_keys="[LostFoundResponse.sender_id]")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<LostFoundResponse {self.id} item={self.item_id}>"
