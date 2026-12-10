"""User, role, permission and invitation persistence.

Authorization is always evaluated server-side: a user's effective permission
set is the union of permissions granted to their roles (plus a full-access
bypass for ``SUPERADMIN``).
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
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.db.mixins import IntPrimaryKeyMixin, TimestampMixin, utcnow

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.groups.models import GroupMember

# ---------------------------------------------------------------------------
# Role <-> Permission (plain association table, no extra columns).
# ---------------------------------------------------------------------------
role_permissions = Table(
    "role_permissions",
    Base.metadata,
    Column(
        "role_id",
        BigInteger,
        ForeignKey("roles.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "permission_id",
        BigInteger,
        ForeignKey("permissions.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class Permission(Base, IntPrimaryKeyMixin):
    """A single permission code (mirrors the in-memory permission registry)."""

    __tablename__ = "permissions"

    code: Mapped[str] = mapped_column(String(128), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    description: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    module: Mapped[str | None] = mapped_column(String(64), nullable=True)

    roles: Mapped[list[Role]] = relationship(
        secondary=role_permissions, back_populates="permissions"
    )


class Role(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A named role (``superadmin``, ``admin``, ``moderator``, ``user``, ...)."""

    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    description: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    permissions: Mapped[list[Permission]] = relationship(
        secondary=role_permissions, back_populates="roles", lazy="selectin"
    )
    members: Mapped[list[UserRole]] = relationship(back_populates="role")


class UserRole(Base, IntPrimaryKeyMixin):
    """Many-to-many link between users and roles, with provenance."""

    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role_id", name="uq_user_role"),)

    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    granted_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    granted_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)

    role: Mapped[Role] = relationship(back_populates="members", lazy="selectin")
    user: Mapped[User] = relationship(
        back_populates="user_roles", foreign_keys="[UserRole.user_id]"
    )


class User(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A Telegram user of the platform."""

    __tablename__ = "users"

    telegram_id: Mapped[int] = mapped_column(
        BigInteger, unique=True, nullable=False, index=True
    )
    username: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    first_name: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    last_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    is_blocked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: Set to True once the user has run /start and the bot may DM them.
    bot_started: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Europe/Moscow")
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user_roles: Mapped[list[UserRole]] = relationship(
        back_populates="user",
        foreign_keys="[UserRole.user_id]",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    memberships: Mapped[list[GroupMember]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def roles(self) -> list[Role]:
        """Convenience accessor: the roles attached via ``user_roles``."""
        return [ur.role for ur in self.user_roles]

    @property
    def role_names(self) -> set[str]:
        return {r.name for r in self.roles}

    @property
    def is_superadmin(self) -> bool:
        return "superadmin" in self.role_names

    @property
    def full_name(self) -> str:
        parts = [p for p in (self.first_name, self.last_name) if p]
        return " ".join(parts) or (self.username or str(self.telegram_id))

    def __repr__(self) -> str:  # pragma: no cover
        return f"<User {self.telegram_id} {self.username!r}>"


class Invitation(Base, IntPrimaryKeyMixin, TimestampMixin):
    """A single-use (or limited-use) registration invitation.

    The ``token`` is a random URL-safe string delivered as a deep link
    (``t.me/<bot>?start=invite_<token>``) or shown as plain text.
    """

    __tablename__ = "invitations"

    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    role_id: Mapped[int] = mapped_column(
        ForeignKey("roles.id", ondelete="CASCADE"), nullable=False
    )
    group_id: Mapped[int | None] = mapped_column(
        ForeignKey("groups.id", ondelete="SET NULL"), nullable=True
    )
    max_uses: Mapped[int] = mapped_column(BigInteger, nullable=False, default=1)
    uses: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    role: Mapped[Role] = relationship(lazy="selectin")

    @property
    def is_expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= utcnow()

    @property
    def is_consumed(self) -> bool:
        return self.uses >= self.max_uses
