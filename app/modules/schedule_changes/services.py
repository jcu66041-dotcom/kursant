"""Schedule changes business logic.

The service publishes events via the event bus and enqueues notifications
through the NotificationService. All DB writes happen inside the caller's
transaction so changes and notifications commit atomically.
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
from app.modules.schedule_changes.models import (
    ChangeStatus,
    ChangeType,
    ScheduleChange,
    ScheduleChangeHistory,
    schedule_change_groups,
)
from app.modules.schedule_changes.repositories import ScheduleChangeRepository
from app.users.models import User

logger = get_logger(__name__)


class ScheduleChangeService:
    """Application service for schedule changes."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = notifications if notifications is not None else _notification_service
        self.repo = ScheduleChangeRepository

    # --------------------------------------------------------------- create change

    async def create_change(
        self,
        session: Any,
        *,
        change_type: str,
        title: str,
        description: str,
        group_ids: list[int],
        created_by: int,
        original_schedule_id: int | None = None,
        starts_at: datetime | None = None,
        ends_at: datetime | None = None,
        location: str | None = None,
        teacher: str | None = None,
        subject: str | None = None,
        comment: str | None = None,
        is_urgent: bool = False,
        status: str = ChangeStatus.DRAFT.value,
    ) -> ScheduleChange:
        group_ids = self._dedupe(group_ids)
        await self._validate_groups_exist(session, group_ids)

        if original_schedule_id is not None:
            original = await ScheduleRepository.get(session, original_schedule_id)
            if original is None:
                raise ValidationError("Исходное занятие не найдено.")

        change = ScheduleChange(
            change_type=change_type,
            status=status,
            title=title.strip(),
            description=description.strip(),
            comment=(comment or "").strip() or None,
            is_urgent=is_urgent,
            original_schedule_id=original_schedule_id,
            starts_at=starts_at,
            ends_at=ends_at,
            location=(location or "").strip() or None,
            teacher=(teacher or "").strip() or None,
            subject=(subject or "").strip() or None,
            created_by=created_by,
        )
        session.add(change)
        await session.flush()

        await self._set_groups(session, change, group_ids)

        # Record history snapshot of original values if modifying an existing lesson.
        if original_schedule_id is not None:
            await self._record_history(
                session,
                schedule_id=original_schedule_id,
                change_id=change.id,
                field_name="change_created",
                old_value=None,
                new_value=f"{change.type_label}: {change.title}",
                changed_by=created_by,
                reason=comment,
            )

        await self._publish(
            session,
            "schedule_change.created",
            change,
            group_ids=group_ids,
        )
        await record_audit(
            session,
            action="schedule_change.created",
            user_id=created_by,
            entity_type="schedule_change",
            entity_id=change.id,
            details={
                "change_type": change_type,
                "title": change.title,
                "groups": len(group_ids),
                "urgent": is_urgent,
            },
        )
        await session.commit()
        await session.refresh(change)
        return change

    # --------------------------------------------------------------- publish change

    async def publish_change(
        self,
        session: Any,
        change: ScheduleChange,
        actor_id: int,
    ) -> ScheduleChange:
        if change.is_published:
            raise ValidationError("Изменение уже опубликовано.")
        if change.status == ChangeStatus.CANCELLED.value:
            raise ValidationError("Нельзя公開 отменённое изменение.")

        change.status = ChangeStatus.PUBLISHED.value
        change.published_at = datetime.utcnow().replace(tzinfo=None)
        change.published_by = actor_id

        group_ids = [
            gid
            for (gid,) in (
                await session.execute(
                    select(schedule_change_groups.c.group_id).where(
                        schedule_change_groups.c.change_id == change.id
                    )
                )
            ).all()
        ]

        # Apply the change to the original lesson if one exists.
        if change.original_schedule_id is not None:
            await self._apply_to_lesson(session, change)

        await self._publish(
            session,
            "schedule_change.published",
            change,
            group_ids=group_ids,
        )
        await record_audit(
            session,
            action="schedule_change.published",
            user_id=actor_id,
            entity_type="schedule_change",
            entity_id=change.id,
            details={"change_type": change.change_type, "groups": len(group_ids)},
        )
        await session.commit()
        await session.refresh(change)
        return change

    # --------------------------------------------------------------- cancel change

    async def cancel_change(
        self,
        session: Any,
        change: ScheduleChange,
        actor_id: int,
    ) -> ScheduleChange:
        if change.is_published:
            raise ValidationError("Нельзя отменить уже опубликованное изменение.")
        change.status = ChangeStatus.CANCELLED.value
        await session.commit()
        await session.refresh(change)
        return change

    # --------------------------------------------------------------- apply to lesson

    async def _apply_to_lesson(
        self,
        session: Any,
        change: ScheduleChange,
    ) -> None:
        """Apply the change values to the original Schedule row."""
        lesson = await ScheduleRepository.get(session, change.original_schedule_id or 0)
        if lesson is None:
            return

        # Record history for each field that changes.
        if change.title is not None and change.title != lesson.title:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="title",
                old_value=lesson.title,
                new_value=change.title,
                changed_by=change.created_by,
            )
            lesson.title = change.title
        if change.subject is not None and change.subject != lesson.subject:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="subject",
                old_value=lesson.subject,
                new_value=change.subject,
                changed_by=change.created_by,
            )
            lesson.subject = change.subject
        if change.teacher is not None and change.teacher != lesson.teacher:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="teacher",
                old_value=lesson.teacher,
                new_value=change.teacher,
                changed_by=change.created_by,
            )
            lesson.teacher = change.teacher
        if change.location is not None and change.location != lesson.location:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="location",
                old_value=lesson.location,
                new_value=change.location,
                changed_by=change.created_by,
            )
            lesson.location = change.location
        if change.starts_at is not None and change.starts_at != lesson.starts_at:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="starts_at",
                old_value=lesson.starts_at.isoformat() if lesson.starts_at else None,
                new_value=change.starts_at.isoformat() if change.starts_at else None,
                changed_by=change.created_by,
            )
            lesson.starts_at = change.starts_at
        if change.ends_at is not None and change.ends_at != lesson.ends_at:
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="ends_at",
                old_value=lesson.ends_at.isoformat() if lesson.ends_at else None,
                new_value=change.ends_at.isoformat() if change.ends_at else None,
                changed_by=change.created_by,
            )
            lesson.ends_at = change.ends_at
        if change.change_type == ChangeType.CANCEL.value:
            lesson.is_cancelled = True
            await self._record_history(
                session,
                schedule_id=lesson.id,
                change_id=change.id,
                field_name="is_cancelled",
                old_value="false",
                new_value="true",
                changed_by=change.created_by,
                reason=change.comment,
            )

        await session.flush()

    # --------------------------------------------------------------- helpers

    async def _record_history(
        self,
        session: Any,
        *,
        schedule_id: int,
        change_id: int | None,
        field_name: str,
        old_value: str | None,
        new_value: str | None,
        changed_by: int | None,
        reason: str | None = None,
    ) -> None:
        entry = ScheduleChangeHistory(
            schedule_id=schedule_id,
            change_id=change_id,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            changed_by=changed_by,
            reason=reason,
        )
        session.add(entry)

    def _dedupe(self, ids: list[int]) -> list[int]:
        return list(dict.fromkeys(int(i) for i in ids))

    async def _validate_groups_exist(self, session: Any, group_ids: list[int]) -> None:
        from app.groups.models import Group

        if not group_ids:
            return
        result = await session.execute(select(Group.id).where(Group.id.in_(group_ids)))
        existing = {row[0] for row in result.all()}
        missing = set(group_ids) - existing
        if missing:
            raise ValidationError(f"Группы не найдены: {sorted(missing)}")

    async def _set_groups(self, session: Any, change: ScheduleChange, group_ids: list[int]) -> None:
        # Manipulate the association table directly — assigning ``groups`` would
        # lazy-load the collection (not available in asyncio).
        await session.execute(
            delete(schedule_change_groups).where(
                schedule_change_groups.c.change_id == change.id
            )
        )
        if group_ids:
            await session.execute(
                schedule_change_groups.insert().values(
                    [
                        {"change_id": change.id, "group_id": gid}
                        for gid in group_ids
                    ]
                )
            )
        await session.flush()

    async def _publish(
        self,
        session: Any,
        event_type: str,
        change: ScheduleChange,
        *,
        group_ids: list[int],
        **extra: Any,
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="schedule_change",
                aggregate_id=str(change.id),
                payload={
                    "change_id": change.id,
                    "change_type": change.change_type,
                    "title": change.title,
                    "starts_at": change.starts_at.isoformat() if change.starts_at else None,
                    "ends_at": change.ends_at.isoformat() if change.ends_at else None,
                    "group_ids": group_ids,
                    "urgent": change.is_urgent,
                    **extra,
                },
            ),
            session=session,
        )


#: Process-wide service singleton.
schedule_change_service = ScheduleChangeService()
