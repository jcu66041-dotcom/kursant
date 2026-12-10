"""Study materials ORM model (demo module — proves extensibility)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import Group
    from app.users.models import User


class StudyMaterial(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A study material, optionally scoped to a single study group.

    ``group_id is NULL`` means the material is visible to every registered user.
    """

    __tablename__ = "study_materials"

    title: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    group: Mapped[Group | None] = relationship(lazy="selectin")  # noqa: F821
    creator: Mapped[User | None] = relationship(  # noqa: F821
        foreign_keys="[StudyMaterial.created_by]"
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<StudyMaterial {self.id} {self.title}>"
