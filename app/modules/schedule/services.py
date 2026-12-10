"""Schedule business logic: create/edit/cancel/publish lessons, conflict checks.

Business logic is separated from the input method (Telegram FSM today, Excel/CSV
import in the future) so a future import module can call the same service
methods without knowing about aiogram.
"""

from __future__ import annotations

from datetime import datetime, timedelta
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
        is_published: bool = False,
        published_by: int | None = None,
        allow_conflicts: bool = False,
    ) -> Schedule:
        self._validate_times(starts_at, ends_at)
        group_ids = self._dedupe(group_ids)
        await self._ensure_no_conflicts(
            session, group_ids, starts_at, ends_at, allow_conflicts
        )

        now = datetime.utcnow().replace(tzinfo=None)
        schedule = Schedule(
            title=title.strip(),
            subject=subject.strip(),
            schedule_type=schedule_type,
            location=location.strip(),
            teacher=teacher.strip(),
            starts_at=starts_at,
            ends_at=ends_at,
            is_cancelled=False,
            is_published=is_published,
            published_at=now if is_published else None,
            published_by=published_by if is_published else None,
            created_by=created_by,
            note=(note or "").strip() or None,
        )
        session.add(schedule)
        await session.flush()

        await self._set_groups(session, schedule, group_ids)

        await self._publish(
            session, "schedule.created", schedule, user_ids=[], group_ids=group_ids,
            is_published=is_published,
        )
        await record_audit(
            session,
            action="schedule.created",
            user_id=created_by,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"title": schedule.title, "groups": len(group_ids), "published": is_published},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    async def create_schedule_batch(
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
        repeat_days: int = 7,
        note: str | None = None,
        is_published: bool = False,
        published_by: int | None = None,
        allow_conflicts: bool = False,
    ) -> list[Schedule]:
        """Create the same lesson repeated every ``repeat_days`` days, starting
        from ``starts_at``. Returns the list of created lessons."""
        self._validate_times(starts_at, ends_at)
        group_ids = self._dedupe(group_ids)

        created: list[Schedule] = []
        current_start = starts_at
        current_end = ends_at
        for _ in range(repeat_days):
            await self._ensure_no_conflicts(
                session, group_ids, current_start, current_end, allow_conflicts
            )
            schedule = Schedule(
                title=title.strip(),
                subject=subject.strip(),
                schedule_type=schedule_type,
                location=location.strip(),
                teacher=teacher.strip(),
                starts_at=current_start,
                ends_at=current_end,
                is_cancelled=False,
                is_published=is_published,
                published_at=datetime.utcnow().replace(tzinfo=None) if is_published else None,
                published_by=published_by if is_published else None,
                created_by=created_by,
                note=(note or "").strip() or None,
            )
            session.add(schedule)
            await session.flush()
            await self._set_groups(session, schedule, group_ids)
            await self._publish(
                session, "schedule.created", schedule, user_ids=[], group_ids=group_ids,
                is_published=is_published,
            )
            created.append(schedule)
            current_start += timedelta(days=1)
            current_end += timedelta(days=1)

        await record_audit(
            session,
            action="schedule.created_batch",
            user_id=created_by,
            entity_type="schedule",
            entity_id=str([s.id for s in created]),
            details={"title": title, "groups": len(group_ids), "count": len(created)},
        )
        await session.commit()
        for s in created:
            await session.refresh(s)
        return created

    async def copy_schedule(
        self,
        session: Any,
        source_schedule: Schedule,
        *,
        new_starts_at: Any,
        new_ends_at: Any,
        group_ids: list[int] | None = None,
        created_by: int | None,
        allow_conflicts: bool = False,
    ) -> Schedule:
        """Copy an existing lesson to a new date/time."""
        group_ids = group_ids or [g.id for g in source_schedule.groups]
        return await self.create_schedule(
            session,
            title=source_schedule.title,
            subject=source_schedule.subject,
            schedule_type=source_schedule.schedule_type,
            location=source_schedule.location,
            teacher=source_schedule.teacher,
            starts_at=new_starts_at,
            ends_at=new_ends_at,
            group_ids=group_ids,
            created_by=created_by,
            note=f"Копия от {source_schedule.starts_at:%d.%m.%Y %H:%M}",
            is_published=False,
            allow_conflicts=allow_conflicts,
        )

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

    async def publish_schedule(
        self,
        session: Any,
        schedule: Schedule,
        actor_id: int,
    ) -> Schedule:
        """Publish a draft lesson so students can see it."""
        if schedule.is_cancelled:
            raise ValidationError("Нельзя опубликовать отменённое занятие.")
        if schedule.is_published:
            raise ValidationError("Занятие уже опубликовано.")
        schedule.is_published = True
        schedule.published_at = datetime.utcnow().replace(tzinfo=None)
        schedule.published_by = actor_id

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
            "schedule.published",
            schedule,
            user_ids=[],
            group_ids=group_ids,
        )
        await record_audit(
            session,
            action="schedule.published",
            user_id=actor_id,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"title": schedule.title, "groups": len(group_ids)},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    async def delete_schedule(
        self,
        session: Any,
        schedule: Schedule,
        actor_id: int | None,
        reason: str = "",
    ) -> Schedule:
        """Soft-delete a lesson (mark cancelled)."""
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
            "schedule.deleted",
            schedule,
            user_ids=[],
            group_ids=group_ids,
            reason=reason,
        )
        await record_audit(
            session,
            action="schedule.deleted",
            user_id=actor_id,
            entity_type="schedule",
            entity_id=schedule.id,
            details={"title": schedule.title, "reason": reason},
        )
        await session.commit()
        await session.refresh(schedule)
        return schedule

    #: Backward-compatible alias for ``delete_schedule``.
    cancel_schedule = delete_schedule

    async def get_free_slots(
        self,
        session: Any,
        group_id: int,
        date: Any,
        *,
        slot_minutes: int = 60,
        work_start: str = "08:00",
        work_end: str = "20:00",
    ) -> list[dict[str, str]]:
        """Return free time slots for a group on a given date."""
        from datetime import time

        day_start = datetime.combine(date, time.fromisoformat(work_start))
        day_end = datetime.combine(date, time.fromisoformat(work_end))

        busy = await self.repo.find_conflicts(
            session, group_id, day_start, day_end
        )

        slots: list[dict[str, str]] = []
        current = day_start
        while current + timedelta(minutes=slot_minutes) <= day_end:
            slot_end = current + timedelta(minutes=slot_minutes)
            is_free = not any(
                b.starts_at < slot_end and b.ends_at > current for b in busy
            )
            if is_free:
                slots.append({
                    "start": current.strftime("%H:%M"),
                    "end": slot_end.strftime("%H:%M"),
                })
            current = slot_end
        return slots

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
