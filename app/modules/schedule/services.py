"""Schedule business logic: create/edit/cancel lessons, conflict checks."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, select

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.modules.schedule.models import Schedule, schedule_groups
from app.modules.schedule.repositories import ScheduleRepository

logger = get_logger(__name__)


class ScheduleConflictError(ValidationError):
    """One or more groups already have an overlapping lesson."""

    user_message = "Найдены пересекающиеся занятия для выбранных групп. Подтвердите назначение."

    def __init__(self, conflicts: list[Schedule]) -> None:
        self.conflicts = conflicts
        super().__init__()


class ScheduleService:
    """Application service for the schedule module."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = notifications if notifications is not None else _notification_service
        self.repo = ScheduleRepository

    # --------------------------------------------------------------- create/update

    async def create_schedule(
        self,
        session: Any,
        *,
        title: str,
        subject: str,
        schedule_type: str,
        location: str,
        teacher: str,
        starts_at: Any,
        ends_at: Any,
        group_ids: list[int],
        created_by: int | None,
        note: str | None = None,
        allow_conflicts: bool = False,
    ) -> Schedule:
        self._validate_times(starts_at, ends_at)
        group_ids = self._dedupe(group_ids)
        await self._ensure_no_conflicts(
            session, group_ids, starts_at, ends_at, allow_conflicts
        )

        schedule = Schedule(
            title=title.strip(),
            subject=subject.strip(),
            schedule_type=schedule_type,
            location=location.strip(),
            teacher=teacher.strip(),
            starts_at=starts_at,
            ends_at=ends_at,
            is_cancelled=False,
            created_by=created_by,
            note=(note or "").strip() or None,
        )
        session.add(schedule)
        await session.flush()

        await self._set_groups(session, schedule, group_ids)

        await self._publish(
            session, "schedule.created", schedule, user_ids=[], group_ids=group_ids
        )
        await record_audit(
            session,
            action="schedule.created",
            user_id=created_by,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"title": schedule.title, "groups": len(group_ids)},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    async def update_schedule(
        self,
        session: Any,
        schedule: Schedule,
        *,
        title: str,
        subject: str,
        schedule_type: str,
        location: str,
        teacher: str,
        starts_at: Any,
        ends_at: Any,
        group_ids: list[int],
        actor_id: int | None,
        note: str | None = None,
        allow_conflicts: bool = False,
    ) -> Schedule:
        if schedule.is_cancelled:
            raise ValidationError("Нельзя редактировать отменённое занятие.")

        self._validate_times(starts_at, ends_at)
        group_ids = self._dedupe(group_ids)

        previous_group_ids = {
            gid
            for (gid,) in (
                await session.execute(
                    select(schedule_groups.c.group_id).where(
                        schedule_groups.c.schedule_id == schedule.id
                    )
                )
            ).all()
        }
        await self._ensure_no_conflicts(
            session,
            group_ids,
            starts_at,
            ends_at,
            allow_conflicts,
            exclude_schedule_id=schedule.id,
        )

        schedule.title = title.strip()
        schedule.subject = subject.strip()
        schedule.schedule_type = schedule_type
        schedule.location = location.strip()
        schedule.teacher = teacher.strip()
        schedule.starts_at = starts_at
        schedule.ends_at = ends_at
        schedule.note = (note or "").strip() or None

        await self._set_groups(session, schedule, group_ids)

        added_groups = list(set(group_ids) - previous_group_ids)
        removed_groups = list(previous_group_ids - set(group_ids))

        await self._publish(
            session,
            "schedule.updated",
            schedule,
            user_ids=[],
            group_ids=group_ids,
            added_groups=added_groups,
            removed_groups=removed_groups,
        )
        await record_audit(
            session,
            action="schedule.updated",
            user_id=actor_id,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"added_groups": added_groups, "removed_groups": removed_groups},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    async def cancel_schedule(
        self,
        session: Any,
        schedule: Schedule,
        *,
        actor_id: int | None,
        reason: str = "",
    ) -> Schedule:
        if schedule.is_cancelled:
            raise ValidationError("Занятие уже отменено.")
        schedule.is_cancelled = True

        group_ids = [
            gid
            for (gid,) in (
                await session.execute(
                    select(schedule_groups.c.group_id).where(
                        schedule_groups.c.schedule_id == schedule.id
                    )
                )
            ).all()
        ]
        await self._publish(
            session,
            "schedule.cancelled",
            schedule,
            user_ids=[],
            group_ids=group_ids,
            reason=reason,
        )
        await record_audit(
            session,
            action="schedule.cancelled",
            user_id=actor_id,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"reason": reason},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    # ------------------------------------------------------------------ helpers

    def _validate_times(self, starts_at: Any, ends_at: Any) -> None:
        if starts_at >= ends_at:
            raise ValidationError("Время окончания должно быть позже времени начала.")

    @staticmethod
    def _dedupe(ids: list[int]) -> list[int]:
        return list(dict.fromkeys(int(i) for i in ids))

    async def _ensure_no_conflicts(
        self,
        session: Any,
        group_ids: list[int],
        starts_at: Any,
        ends_at: Any,
        allow_conflicts: bool,
        *,
        exclude_schedule_id: int | None = None,
    ) -> None:
        if allow_conflicts or not group_ids:
            return
        conflicts: list[Schedule] = []
        for group_id in group_ids:
            conflicts.extend(
                await self.repo.find_conflicts(
                    session,
                    group_id,
                    starts_at,
                    ends_at,
                    exclude_schedule_id=exclude_schedule_id,
                )
            )
        if conflicts:
            raise ScheduleConflictError(conflicts)

    async def _set_groups(self, session: Any, schedule: Schedule, group_ids: list[int]) -> None:
        # Manipulate the association table directly — assigning ``groups`` would
        # lazy-load the collection (not available in asyncio).
        await session.execute(
            delete(schedule_groups).where(schedule_groups.c.schedule_id == schedule.id)
        )
        if group_ids:
            await session.execute(
                schedule_groups.insert().values(
                    [{"schedule_id": schedule.id, "group_id": gid} for gid in group_ids]
                )
            )
        await session.flush()

    async def _publish(
        self,
        session: Any,
        event_type: str,
        schedule: Schedule,
        *,
        user_ids: list[int],
        group_ids: list[int],
        **extra: Any,
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="schedule",
                aggregate_id=str(schedule.id),
                payload={
                    "schedule_id": schedule.id,
                    "title": schedule.title,
                    "starts_at": schedule.starts_at.isoformat(),
                    "ends_at": schedule.ends_at.isoformat(),
                    "group_ids": group_ids,
                    "user_ids": user_ids,
                    **extra,
                },
            ),
            session=session,
        )


#: Process-wide service singleton.
schedule_service = ScheduleService()
