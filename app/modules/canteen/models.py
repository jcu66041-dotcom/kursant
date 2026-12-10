"""Canteen ORM models.

A :class:`DailyMenu` represents the canteen menu for a specific day, bound to
one or more study groups. :class:`MenuItem` represents a single dish within a
meal (breakfast/lunch/dinner).

Photos, allergens and calories are stored as metadata only: images live in
Telegram file storage (``photo_file_id``) — never as binary blobs in the DB.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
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
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin
from app.modules.canteen.enums import MealType

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group

# DailyMenu <-> Group (many-to-many).
daily_menu_groups = Table(
    "daily_menu_groups",
    Base.metadata,
    Column(
        "daily_menu_id",
        BigInteger,
        ForeignKey("daily_menus.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "group_id",
        BigInteger,
        ForeignKey("groups.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class DailyMenu(Base, IntPrimaryKeyMixin, TimestampMixin):
    """Canteen menu for a specific day and set of groups."""

    __tablename__ = "daily_menus"
    __table_args__ = (
        Index("ix_daily_menus_date_published", "menu_date", "is_published"),
    )

    menu_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: When True, the menu is visible to students.
    is_published: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    published_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    #: Information about menu changes ("изменения меню").
    change_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Optional urgent announcement about canteen (e.g. schedule change).
    urgent_announcement: Mapped[str | None] = mapped_column(Text, nullable=True)

    groups: Mapped[list[Group]] = relationship(
        secondary=daily_menu_groups, lazy="selectin"
    )
    items: Mapped[list[MenuItem]] = relationship(
        back_populates="daily_menu", cascade="all, delete-orphan", lazy="selectin"
    )

    @property
    def is_visible_to_students(self) -> bool:
        """A menu is visible when published."""
        return self.is_published

    def get_items_by_meal(self, meal_type: str) -> list[MenuItem]:
        """Return menu items for a specific meal type, ordered."""
        return sorted(
            [i for i in self.items if i.meal_type == meal_type],
            key=lambda i: i.order_index,
        )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<DailyMenu {self.id} {self.menu_date} published={self.is_published}>"


class MenuItem(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single dish within a daily menu meal."""

    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint(
            "daily_menu_id", "meal_type", "order_index", name="uq_menu_item_order"
        ),
        Index("ix_menu_items_menu_meal", "daily_menu_id", "meal_type"),
    )

    daily_menu_id: Mapped[int] = mapped_column(
        ForeignKey("daily_menus.id", ondelete="CASCADE"), nullable=False, index=True
    )
    meal_type: Mapped[str] = mapped_column(
        String(16), nullable=False, default=MealType.LUNCH.value, index=True
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    #: Display order within the meal.
    order_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    #: Telegram ``file_id`` (files are not stored in the database).
    photo_file_id: Mapped[str | None] = mapped_column(String(512), nullable=True)
    #: Free-form allergen information ("глютен, лактоза").
    allergens: Mapped[str | None] = mapped_column(Text, nullable=True)
    #: Optional calories per serving.
    calories: Mapped[int | None] = mapped_column(Integer, nullable=True)

    daily_menu: Mapped[DailyMenu] = relationship(back_populates="items")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<MenuItem {self.id} {self.meal_type} {self.title}>"
