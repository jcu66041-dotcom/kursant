"""Data-access layer for lost & found announcements and responses."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.modules.lost_found.enums import LostFoundStatus
from app.modules.lost_found.models import LostFoundItem, LostFoundResponse


class LostFoundRepository:
    model = LostFoundItem

    @staticmethod
    async def get(session: Any, item_id: int) -> LostFoundItem | None:
        result = await session.execute(
            select(LostFoundItem)
            .options(
                selectinload(LostFoundItem.reporter),
                selectinload(LostFoundItem.responses),
            )
            .where(LostFoundItem.id == item_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_public(
        session: Any,
        *,
        item_type: str | None = None,
        category: str | None = None,
        search: str | None = None,
        date_from: date | None = None,
        date_to: date | None = None,
        offset: int = 0,
        limit: int = 30,
    ) -> Sequence[LostFoundItem]:
        stmt = (
            select(LostFoundItem)
            .options(selectinload(LostFoundItem.reporter))
            .where(
                LostFoundItem.archived_at.is_(None),
                LostFoundItem.status.in_(
                    (
                        LostFoundStatus.PUBLISHED.value,
                        LostFoundStatus.MATCHED.value,
                        LostFoundStatus.RETURNED.value,
                    )
                ),
            )
            .order_by(LostFoundItem.event_date.desc(), LostFoundItem.id.desc())
        )
        if item_type:
            stmt = stmt.where(LostFoundItem.item_type == item_type)
        if category:
            stmt = stmt.where(LostFoundItem.category == category)
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    LostFoundItem.title.ilike(pattern),
                    LostFoundItem.description.ilike(pattern),
                    LostFoundItem.location.ilike(pattern),
                )
            )
        if date_from:
            stmt = stmt.where(LostFoundItem.event_date >= date_from)
        if date_to:
            stmt = stmt.where(LostFoundItem.event_date <= date_to)
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_all(
        session: Any,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[LostFoundItem]:
        stmt = (
            select(LostFoundItem)
            .options(selectinload(LostFoundItem.reporter))
            .order_by(LostFoundItem.created_at.desc(), LostFoundItem.id.desc())
            .offset(offset)
            .limit(limit)
        )
        if status:
            stmt = stmt.where(LostFoundItem.status == status)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_pending(session: Any, *, limit: int = 50) -> Sequence[LostFoundItem]:
        result = await session.execute(
            select(LostFoundItem)
            .options(selectinload(LostFoundItem.reporter))
            .where(
                LostFoundItem.status == LostFoundStatus.PENDING.value,
                LostFoundItem.archived_at.is_(None),
            )
            .order_by(LostFoundItem.created_at, LostFoundItem.id)
            .limit(limit)
        )
        return result.scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any, user_id: int, *, include_archived: bool = True, limit: int = 50
    ) -> Sequence[LostFoundItem]:
        stmt = (
            select(LostFoundItem)
            .options(selectinload(LostFoundItem.reporter))
            .where(LostFoundItem.reporter_id == user_id)
            .order_by(LostFoundItem.created_at.desc(), LostFoundItem.id.desc())
            .limit(limit)
        )
        if not include_archived:
            stmt = stmt.where(LostFoundItem.archived_at.is_(None))
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_candidates_for_match(
        session: Any,
        *,
        category: str,
        date_from: date,
        date_to: date,
        opposite_type: str,
        exclude_id: int,
        limit: int = 20,
    ) -> Sequence[LostFoundItem]:
        stmt = (
            select(LostFoundItem)
            .where(
                LostFoundItem.category == category,
                LostFoundItem.item_type == opposite_type,
                LostFoundItem.status.in_(
                    (
                        LostFoundStatus.PUBLISHED.value,
                        LostFoundStatus.MATCHED.value,
                    )
                ),
                LostFoundItem.archived_at.is_(None),
                LostFoundItem.event_date >= date_from,
                LostFoundItem.event_date <= date_to,
                LostFoundItem.id != exclude_id,
            )
            .order_by(LostFoundItem.event_date)
            .limit(limit)
        )
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_expired(
        session: Any, *, created_before: Any, limit: int = 200
    ) -> Sequence[LostFoundItem]:
        result = await session.execute(
            select(LostFoundItem)
            .where(
                LostFoundItem.archived_at.is_(None),
                LostFoundItem.created_at < created_before,
                LostFoundItem.status.in_(
                    (
                        LostFoundStatus.PUBLISHED.value,
                        LostFoundStatus.MATCHED.value,
                        LostFoundStatus.RETURNED.value,
                        LostFoundStatus.CLOSED.value,
                        LostFoundStatus.REJECTED.value,
                    )
                ),
            )
            .order_by(LostFoundItem.id)
            .limit(limit)
        )
        return result.scalars().all()


class LostFoundResponseRepository:
    model = LostFoundResponse

    @staticmethod
    async def get(session: Any, response_id: int) -> LostFoundResponse | None:
        result = await session.execute(
            select(LostFoundResponse)
            .options(selectinload(LostFoundResponse.sender))
            .where(LostFoundResponse.id == response_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_item(
        session: Any, item_id: int
    ) -> Sequence[LostFoundResponse]:
        result = await session.execute(
            select(LostFoundResponse)
            .options(selectinload(LostFoundResponse.sender))
            .where(LostFoundResponse.item_id == item_id)
            .order_by(LostFoundResponse.created_at, LostFoundResponse.id)
        )
        return result.scalars().all()
