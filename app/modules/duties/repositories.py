"""Data-access layer for duties, assignments, acknowledgements and reminders."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import selectinload

from app.modules.duties.enums import DutyReminderStatus, DutyStatus
from app.modules.duties.models import (
    Duty,
    DutyAcknowledgement,
    DutyAssignment,
    DutyReminder,
)


class DutyRepository:
    model = Duty

    @staticmethod
    async def get(session: Any, duty_id: int) -> Duty | None:
        result = await session.execute(
            select(Duty)
            .options(
                selectinload(Duty.groups),
                selectinload(Duty.assignments).selectinload(DutyAssignment.user),
                selectinload(Duty.responsible),
                selectinload(Duty.creator),
            )
            .where(Duty.id == duty_id)
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_duties(
        session: Any,
        *,
        status: str | None = None,
        group_id: int | None = None,
        from_date: datetime | None = None,
        to_date: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> Sequence[Duty]:
        stmt = (
            select(Duty)
            .options(
                selectinload(Duty.groups),
                selectinload(Duty.assignments).selectinload(DutyAssignment.user),
            )
            .order_by(Duty.starts_at)
        )
        if status:
            stmt = stmt.where(Duty.status == status)
        if group_id is not None:
            stmt = stmt.where(Duty.groups.any(id=group_id))
        if from_date:
            stmt = stmt.where(Duty.ends_at >= from_date)
        if to_date:
            stmt = stmt.where(Duty.starts_at <= to_date)
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any,
        user_id: int,
        *,
        status: str | None = None,
        upcoming_only: bool = False,
        limit: int = 50,
    ) -> Sequence[Duty]:
        stmt = (
            select(Duty)
            .join(DutyAssignment, DutyAssignment.duty_id == Duty.id)
            .options(
                selectinload(Duty.groups),
                selectinload(Duty.assignments).selectinload(DutyAssignment.user),
            )
            .where(DutyAssignment.user_id == user_id)
            .order_by(Duty.starts_at)
        )
        if status:
            stmt = stmt.where(Duty.status == status)
        if upcoming_only:
            stmt = stmt.where(
                and_(Duty.status == DutyStatus.SCHEDULED.value, Duty.ends_at >= datetime.now())
            )
        stmt = stmt.limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def find_conflicts(
        session: Any,
        user_id: int,
        starts_at: datetime,
        ends_at: datetime,
        *,
        exclude_duty_id: int | None = None,
    ) -> Sequence[Duty]:
        """Return scheduled duties of a user that overlap the given interval."""
        stmt = (
            select(Duty)
            .join(DutyAssignment, DutyAssignment.duty_id == Duty.id)
            .where(
                DutyAssignment.user_id == user_id,
                Duty.status == DutyStatus.SCHEDULED.value,
                Duty.starts_at < ends_at,
                Duty.ends_at > starts_at,
            )
            .order_by(Duty.starts_at)
        )
        if exclude_duty_id is not None:
            stmt = stmt.where(Duty.id != exclude_duty_id)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def get_assignment(
        session: Any, duty_id: int, user_id: int
    ) -> DutyAssignment | None:
        return (
            await session.execute(
                select(DutyAssignment).where(
                    DutyAssignment.duty_id == duty_id,
                    DutyAssignment.user_id == user_id,
                )
            )
        ).scalar_one_or_none()

    @staticmethod
    async def list_acknowledgements(
        session: Any, duty_id: int
    ) -> Sequence[DutyAcknowledgement]:
        return (
            await session.execute(
                select(DutyAcknowledgement)
                .options(selectinload(DutyAcknowledgement.user))
                .where(DutyAcknowledgement.duty_id == duty_id)
                .order_by(DutyAcknowledgement.acknowledged_at)
            )
        ).scalars().all()

    @staticmethod
    async def get_acknowledgement(
        session: Any, duty_id: int, user_id: int
    ) -> DutyAcknowledgement | None:
        return (
            await session.execute(
                select(DutyAcknowledgement).where(
                    DutyAcknowledgement.duty_id == duty_id,
                    DutyAcknowledgement.user_id == user_id,
                )
            )
        ).scalar_one_or_none()

    @staticmethod
    async def list_pending_reminders(
        session: Any, *, now: datetime, limit: int = 200
    ) -> Sequence[DutyReminder]:
        return (
            await session.execute(
                select(DutyReminder)
                .options(selectinload(DutyReminder.duty))
                .where(
                    DutyReminder.status == DutyReminderStatus.PENDING.value,
                    DutyReminder.send_at <= now,
                )
                .order_by(DutyReminder.send_at)
                .limit(limit)
            )
        ).scalars().all()

    @staticmethod
    async def list_reminders_for_duty(session: Any, duty_id: int) -> Sequence[DutyReminder]:
        return (
            await session.execute(
                select(DutyReminder).where(DutyReminder.duty_id == duty_id)
            )
        ).scalars().all()
