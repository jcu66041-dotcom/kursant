"""Data-access layer for users, roles and invitations."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.db.mixins import utcnow
from app.users.models import Invitation, Role, User, UserRole


class UserRepository:
    model = User

    @staticmethod
    async def get(session: Any, user_id: int) -> User | None:
        return await session.get(User, user_id)

    @staticmethod
    async def get_by_telegram_id(session: Any, telegram_id: int) -> User | None:
        result = await session.execute(
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(User.telegram_id == telegram_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_users(
        session: Any,
        *,
        offset: int = 0,
        limit: int = 50,
        query: str | None = None,
        blocked: bool | None = None,
    ) -> Sequence[User]:
        stmt = select(User).order_by(User.id)
        if query:
            like = f"%{query}%"
            stmt = stmt.where(
                or_(
                    User.username.ilike(like),
                    User.first_name.ilike(like),
                    User.last_name.ilike(like),
                )
            )
        if blocked is not None:
            stmt = stmt.where(User.is_blocked.is_(blocked))
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def count(session: Any) -> int:
        return int((await session.execute(select(func.count(User.id)))).scalar_one())

    @staticmethod
    async def create(session: Any, **fields: Any) -> User:
        user = User(**fields)
        session.add(user)
        await session.flush()
        return user

    @staticmethod
    async def touch_seen(session: Any, user: User) -> None:
        user.last_seen_at = utcnow()
        await session.flush()


class RoleRepository:
    model = Role

    @staticmethod
    async def get_by_name(session: Any, name: str) -> Role | None:
        result = await session.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    @staticmethod
    async def list_roles(session: Any) -> Sequence[Role]:
        return (await session.execute(select(Role).order_by(Role.id))).scalars().all()


class InvitationRepository:
    model = Invitation

    @staticmethod
    async def get_by_token(session: Any, token: str) -> Invitation | None:
        result = await session.execute(
            select(Invitation).where(Invitation.token == token)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def create(session: Any, **fields: Any) -> Invitation:
        invitation = Invitation(**fields)
        session.add(invitation)
        await session.flush()
        return invitation

    @staticmethod
    async def list_invitations(
        session: Any, *, offset: int = 0, limit: int = 50, active_only: bool = False
    ) -> Sequence[Invitation]:
        stmt = select(Invitation).order_by(Invitation.id.desc())
        if active_only:
            stmt = stmt.where(Invitation.is_active.is_(True))
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()
