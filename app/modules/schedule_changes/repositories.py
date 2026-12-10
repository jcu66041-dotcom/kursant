"""Data-access layer for schedule changes."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.modules.schedule_changes.models import (
    ScheduleChange,
    ScheduleChangeHistory,
    schedule_change_groups,
)


class ScheduleChangeRepository:
    model = ScheduleChange

    @staticmethod
    async def get(session: Any, change_id: int) -> ScheduleChange | None:
        result = await session.execute(
            select(ScheduleChange)
            .options(
                selectinload(ScheduleChange.groups),
                selectinload(ScheduleChange.creator),
                selectinload(ScheduleChange.publisher),
                selectinload(ScheduleChange.original_lesson),
            )
            .where(ScheduleChange.id == change_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_changes(
        session: Any,
        *,
        group_id: int | None = None,
        status: str | None = None,
        change_type: str | None = None,
        is_urgent: bool | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> Sequence[ScheduleChange]:
        stmt = (
            select(ScheduleChange)
            .options(
                selectinload(ScheduleChange.groups),
                selectinload(ScheduleChange.creator),
            )
            .order_by(ScheduleChange.created_at.desc())
        )
        if group_id is not None:
            stmt = stmt.where(ScheduleChange.groups.any(id=group_id))
        if status:
            stmt = stmt.where(ScheduleChange.status == status)
        if change_type:
            stmt = stmt.where(ScheduleChange.change_type == change_type)
        if is_urgent is not None:
            stmt = stmt.where(ScheduleChange.is_urgent == is_urgent)
        if from_date:
            stmt = stmt.where(
                (ScheduleChange.starts_at >= from_date)
                | (ScheduleChange.created_at >= from_date)
            )
        if to_date:
            stmt = stmt.where(
                (ScheduleChange.starts_at <= to_date)
                | (ScheduleChange.created_at <= to_date)
            )
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any,
        user_id: int,
        *,
        limit: int = 50,
    ) -> Sequence[ScheduleChange]:
        """Return published changes for groups the user is a member of."""
        from app.groups.models import GroupMember

        stmt = (
            select(ScheduleChange)
            .join(
                schedule_change_groups,
                schedule_change_groups.c.change_id == ScheduleChange.id,
            )
            .join(GroupMember, GroupMember.group_id == schedule_change_groups.c.group_id)
            .options(
                selectinload(ScheduleChange.groups),
                selectinload(ScheduleChange.creator),
            )
            .where(GroupMember.user_id == user_id)
            .where(ScheduleChange.status == "published")
            .order_by(ScheduleChange.created_at.desc())
            .distinct()
            .limit(limit)
        )
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_history(
        session: Any,
        schedule_id: int,
        *,
        limit: int = 50,
    ) -> Sequence[ScheduleChangeHistory]:
        return (
            await session.execute(
                select(ScheduleChangeHistory)
                .options(
                    selectinload(ScheduleChangeHistory.author),
                )
                .where(ScheduleChangeHistory.schedule_id == schedule_id)
                .order_by(ScheduleChangeHistory.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
