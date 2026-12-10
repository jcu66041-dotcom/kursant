"""Data-access layer for schedules."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.modules.schedule.models import Schedule, schedule_groups


class ScheduleRepository:
    model = Schedule

    @staticmethod
    async def get(session: Any, schedule_id: int) -> Schedule | None:
        result = await session.execute(
            select(Schedule)
            .options(
                selectinload(Schedule.groups),
                selectinload(Schedule.creator),
            )
            .where(Schedule.id == schedule_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_schedules(
        session: Any,
        *,
        schedule_type: str | None = None,
        group_id: int | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        include_cancelled: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> Sequence[Schedule]:
        stmt = (
            select(Schedule)
            .options(
                selectinload(Schedule.groups),
            )
            .order_by(Schedule.starts_at)
        )
        if schedule_type:
            stmt = stmt.where(Schedule.schedule_type == schedule_type)
        if group_id is not None:
            stmt = stmt.where(Schedule.groups.any(id=group_id))
        if from_date:
            stmt = stmt.where(Schedule.ends_at >= from_date)
        if to_date:
            stmt = stmt.where(Schedule.starts_at <= to_date)
        if not include_cancelled:
            stmt = stmt.where(Schedule.is_cancelled == False)  # noqa: E712
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any,
        user_id: int,
        *,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        include_cancelled: bool = False,
        limit: int = 50,
    ) -> Sequence[Schedule]:
        """Return schedules for groups the user is a member of."""
        from app.groups.models import GroupMember

        stmt = (
            select(Schedule)
            .join(schedule_groups, schedule_groups.c.schedule_id == Schedule.id)
            .join(GroupMember, GroupMember.group_id == schedule_groups.c.group_id)
            .options(
                selectinload(Schedule.groups),
            )
            .where(GroupMember.user_id == user_id)
            .order_by(Schedule.starts_at)
            .distinct()
        )
        if from_date:
            stmt = stmt.where(Schedule.ends_at >= from_date)
        if to_date:
            stmt = stmt.where(Schedule.starts_at <= to_date)
        if not include_cancelled:
            stmt = stmt.where(Schedule.is_cancelled == False)  # noqa: E712
        stmt = stmt.limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def find_conflicts(
        session: Any,
        group_id: int,
        starts_at: datetime,
        ends_at: datetime,
        *,
        exclude_schedule_id: int | None = None,
    ) -> Sequence[Schedule]:
        """Return scheduled lessons of a group that overlap the given interval."""
        stmt = (
            select(Schedule)
            .join(schedule_groups, schedule_groups.c.schedule_id == Schedule.id)
            .where(
                schedule_groups.c.group_id == group_id,
                Schedule.is_cancelled == False,  # noqa: E712
                Schedule.starts_at < ends_at,
                Schedule.ends_at > starts_at,
            )
            .order_by(Schedule.starts_at)
        )
        if exclude_schedule_id is not None:
            stmt = stmt.where(Schedule.id != exclude_schedule_id)
        return (await session.execute(stmt)).scalars().all()
