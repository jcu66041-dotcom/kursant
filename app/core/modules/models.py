"""Persistence for the module system: installed modules and their settings."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin


class Module(Base, IntPrimaryKeyMixin, TimestampMixin):
    """An installed functional module and its enabled state.

    Separating this table from the *installed code* (discovered at boot) is
    what lets an admin turn a module off without losing its data.
    """

    __tablename__ = "modules"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="0.1.0")
    description: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    settings: Mapped[list[ModuleSetting]] = relationship(
        back_populates="module",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:  # pragma: no cover
        return f"<Module {self.name} enabled={self.is_enabled}>"


class ModuleSetting(Base, IntPrimaryKeyMixin):
    """A single key/value setting for a module (stored as JSON)."""

    __tablename__ = "module_settings"
    __table_args__ = (UniqueConstraint("module_id", "key", name="uq_module_setting_key"),)

    module_id: Mapped[int] = mapped_column(
        ForeignKey("modules.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    value: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)

    module: Mapped[Module] = relationship(back_populates="settings")

    def __repr__(self) -> str:  # pragma: no cover
        return f"<ModuleSetting {self.module_id}:{self.key}>"
