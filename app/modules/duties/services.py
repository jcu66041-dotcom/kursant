"""Duty business logic: lifecycle, assignment validation, reminders, events.

The service performs **no I/O** other than database writes — Telegram messages
are enqueued via :class:`~app.core.notifications.service.NotificationService`
and domain events are published via :class:`~app.core.events.bus.EventBus` (both
transactional). The delivery worker performs the actual send.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.core.modules.models import Module, ModuleSetting
from app.db.mixins import utcnow
from app.groups.models import GroupMember
from app.modules.duties.enums import (
    DEFAULT_REMINDER_OFFSETS_MINUTES,
    DutyReminderStatus,
    DutyStatus,
)
from app.modules.duties.models import (
    Duty,
    DutyAcknowledgement,
    DutyAssignment,
    DutyReminder,
    duty_groups,
)
from app.modules.duties.repositories import DutyRepository
from app.modules.duties.texts import format_dt
from app.users.models import User

logger = get_logger(__name__)


class DutyConflictError(ValidationError):
    """One or more assignees already have an overlapping duty."""

    user_message = "Найдены конфликтующие наряды. Подтвердите назначение."

    def __init__(self, conflicts: list[Duty]) -> None:
        self.conflicts = conflicts
        super().__init__()


class DutyService:
    """Application service for the duties module."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = notifications if notifications is not None else _notification_service
        self.repo = DutyRepository

    # --------------------------------------------------------------- create/update

    async def create_duty(
        self,
        session: Any,
        *,
        title: str,
        description: str,
        location: str,
        starts_at: Any,
        ends_at: Any,
        group_ids: list[int],
        member_ids: list[int],
        responsible_id: int | None,
        created_by: int | None,
        allow_conflicts: bool = False,
    ) -> Duty:
        self._validate_times(starts_at, ends_at)
        member_ids = self._dedupe(member_ids)
        await self._validate_membership(session, member_ids, group_ids)
        await self._ensure_no_conflicts(session, member_ids, starts_at, ends_at, allow_conflicts)

        duty = Duty(
            title=title.strip(),
            description=description.strip(),
            location=location.strip(),
            starts_at=starts_at,
            ends_at=ends_at,
            status=DutyStatus.SCHEDULED.value,
            created_by=created_by,
            responsible_id=responsible_id,
        )
        session.add(duty)
        await session.flush()

        await self._set_groups(session, duty, group_ids)
        await self._set_assignments(session, duty, member_ids, group_ids)
        await self.recompute_reminders(session, duty)

        await self._notify(session, duty, member_ids, "assigned")
        await self._publish(session, "duty.created", duty, user_ids=member_ids)
        await record_audit(
            session, action="duty.created", user_id=created_by,
            entity_type="duty", entity_id=duty.id,
            details={"title": duty.title, "assignees": len(member_ids)},
        )
        await session.commit()
        await session.refresh(duty)
        return duty

    async def update_duty(
        self,
        session: Any,
        duty: Duty,
        *,
        title: str,
        description: str,
        location: str,
        starts_at: Any,
        ends_at: Any,
        group_ids: list[int],
        member_ids: list[int],
        responsible_id: int | None,
        actor_id: int | None,
        allow_conflicts: bool = False,
    ) -> Duty:
        if duty.is_cancelled:
            raise ValidationError("Нельзя редактировать отменённый наряд.")

        self._validate_times(starts_at, ends_at)
        member_ids = self._dedupe(member_ids)
        await self._validate_membership(session, member_ids, group_ids)

        previous_ids = {a.user_id for a in duty.assignments}
        await self._ensure_no_conflicts(
            session, member_ids, starts_at, ends_at, allow_conflicts,
            exclude_duty_id=duty.id,
        )

        duty.title = title.strip()
        duty.description = description.strip()
        duty.location = location.strip()
        duty.starts_at = starts_at
        duty.ends_at = ends_at
        duty.responsible_id = responsible_id

        await self._set_groups(session, duty, group_ids)
        await self._set_assignments(session, duty, member_ids, group_ids)
        await self.recompute_reminders(session, duty)

        current_ids = set(member_ids)
        added = list(current_ids - previous_ids)
        removed = list(previous_ids - current_ids)
        kept = list(current_ids & previous_ids)

        await self._notify(session, duty, added, "assigned")
        await self._notify(session, duty, kept, "updated")
        await self._notify(session, duty, removed, "unassigned")

        await self._publish(session, "duty.updated", duty, user_ids=member_ids, removed_user_ids=removed)
        if added:
            await self._publish(session, "duty.assigned", duty, user_ids=added)

        await record_audit(
            session, action="duty.updated", user_id=actor_id,
            entity_type="duty", entity_id=duty.id,
            details={"added": added, "removed": removed},
        )
        await session.commit()
        await session.refresh(duty)
        return duty

    async def cancel_duty(
        self, session: Any, duty: Duty, *, actor_id: int | None, reason: str = ""
    ) -> Duty:
        if duty.is_cancelled:
            raise ValidationError("Наряд уже отменён.")
        duty.status = DutyStatus.CANCELLED.value
        duty.cancelled_at = utcnow()
        duty.cancelled_by = actor_id
        duty.cancel_reason = reason.strip()

        # Do not send stale reminders for a cancelled duty.
        await session.execute(
            delete(DutyReminder).where(
                DutyReminder.duty_id == duty.id,
                DutyReminder.status == DutyReminderStatus.PENDING.value,
            )
        )
        assignee_ids = [
            user_id
            for (user_id,) in (
                await session.execute(
                    select(DutyAssignment.user_id).where(DutyAssignment.duty_id == duty.id)
                )
            ).all()
        ]
        await self._notify(session, duty, assignee_ids, "cancelled", reason=reason)
        await self._publish(session, "duty.cancelled", duty, user_ids=assignee_ids, reason=reason)
        await record_audit(
            session, action="duty.cancelled", user_id=actor_id,
            entity_type="duty", entity_id=duty.id, details={"reason": reason},
        )
        await session.commit()
        await session.refresh(duty)
        return duty

    # ------------------------------------------------------------ acknowledgement

    async def acknowledge(self, session: Any, duty: Duty, user: User) -> DutyAcknowledgement:
        assignment = await self.repo.get_assignment(session, duty.id, user.id)
        if assignment is None:
            raise ValidationError("Вы не назначены на этот наряд.")

        existing = await self.repo.get_acknowledgement(session, duty.id, user.id)
        if existing is not None:
            return existing

        ack = DutyAcknowledgement(duty_id=duty.id, user_id=user.id)
        session.add(ack)
        await session.flush()

        await self._mark_notification_acknowledged(session, duty.id, user.id)
        await self._publish(session, "duty.acknowledged", duty, user_ids=[user.id])
        await record_audit(
            session, action="duty.acknowledged", user_id=user.id,
            entity_type="duty", entity_id=duty.id,
        )
        await session.commit()
        return ack

    # ----------------------------------------------------------------- reminders

    async def get_reminder_offsets(self, session: Any) -> list[int]:
        """Reminder offsets (minutes) from module settings, or the defaults."""
        result = await session.execute(
            select(ModuleSetting.value)
            .join(Module, Module.id == ModuleSetting.module_id)
            .where(Module.name == "duties", ModuleSetting.key == "reminder_offsets_minutes")
        )
        value = result.scalar_one_or_none()
        if isinstance(value, list) and value:
            return sorted({int(x) for x in value if int(x) > 0})
        return list(DEFAULT_REMINDER_OFFSETS_MINUTES)

    async def recompute_reminders(self, session: Any, duty: Duty) -> None:
        """Delete stale reminders and (re)create ones for the current duty."""
        await session.execute(
            delete(DutyReminder).where(
                DutyReminder.duty_id == duty.id,
                DutyReminder.status != DutyReminderStatus.SENT.value,
            )
        )
        if duty.is_cancelled:
            await session.flush()
            return

        offsets = await self.get_reminder_offsets(session)
        now = utcnow()
        assignee_ids = [
            user_id
            for (user_id,) in (
                await session.execute(
                    select(DutyAssignment.user_id).where(DutyAssignment.duty_id == duty.id)
                )
            ).all()
        ]
        for user_id in assignee_ids:
            for offset in offsets:
                send_at = duty.starts_at - timedelta(minutes=offset)
                if send_at <= now:
                    continue  # too late to remind
                session.add(
                    DutyReminder(
                        duty_id=duty.id,
                        user_id=user_id,
                        offset_minutes=offset,
                        send_at=send_at,
                        status=DutyReminderStatus.PENDING.value,
                        dedup_key=_reminder_key(duty, user_id, offset),
                    )
                )
        await session.flush()

    async def send_due_reminders(self, session: Any, *, now: Any | None = None) -> int:
        """Send pending reminders whose time has come (called by the beat task)."""
        now = now or utcnow()
        reminders = list(await self.repo.list_pending_reminders(session, now=now))
        sent = 0
        for reminder in reminders:
            duty = reminder.duty
            if not duty.is_scheduled:
                reminder.status = DutyReminderStatus.CANCELLED.value
                continue
            if await self.repo.get_assignment(session, duty.id, reminder.user_id) is None:
                reminder.status = DutyReminderStatus.CANCELLED.value
                continue

            await self.notifications.enqueue(
                session,
                recipient_id=reminder.user_id,
                type="duty.reminder",
                title="⏰ Напоминание о наряде",
                body=(
                    f"{duty.title}\n"
                    f"🕐 Начало: {format_dt(duty.starts_at)}\n"
                    f"📍 {duty.location or '—'}"
                ),
                payload={"duty_id": duty.id},
                dedup_key=reminder.dedup_key,
            )
            reminder.status = DutyReminderStatus.SENT.value
            reminder.sent_at = now
            sent += 1
        await session.commit()
        return sent

    # ------------------------------------------------------------------ helpers

    def _validate_times(self, starts_at: Any, ends_at: Any) -> None:
        if starts_at >= ends_at:
            raise ValidationError("Время окончания должно быть позже времени начала.")

    @staticmethod
    def _dedupe(ids: list[int]) -> list[int]:
        return list(dict.fromkeys(int(i) for i in ids))

    async def _validate_membership(
        self, session: Any, member_ids: list[int], group_ids: list[int]
    ) -> None:
        if not member_ids or not group_ids:
            return
        allowed: set[int] = set()
        for group_id in group_ids:
            result = await session.execute(
                select(GroupMember.user_id).where(GroupMember.group_id == group_id)
            )
            allowed.update(row[0] for row in result.all())
        for user_id in member_ids:
            if user_id not in allowed:
                raise ValidationError(
                    "Назначаемый пользователь не состоит ни в одной из выбранных групп."
                )

    async def _ensure_no_conflicts(
        self,
        session: Any,
        member_ids: list[int],
        starts_at: Any,
        ends_at: Any,
        allow_conflicts: bool,
        *,
        exclude_duty_id: int | None = None,
    ) -> None:
        if allow_conflicts or not member_ids:
            return
        conflicts: list[Duty] = []
        for user_id in member_ids:
            conflicts.extend(
                await self.repo.find_conflicts(
                    session, user_id, starts_at, ends_at, exclude_duty_id=exclude_duty_id
                )
            )
        if conflicts:
            raise DutyConflictError(conflicts)

    async def _set_groups(self, session: Any, duty: Duty, group_ids: list[int]) -> None:
        # Manipulate the association table directly — assigning the ``groups``
        # relationship would lazy-load the collection (not available in asyncio).
        await session.execute(
            delete(duty_groups).where(duty_groups.c.duty_id == duty.id)
        )
        if group_ids:
            await session.execute(
                duty_groups.insert().values(
                    [{"duty_id": duty.id, "group_id": gid} for gid in group_ids]
                )
            )
        await session.flush()

    async def _set_assignments(
        self, session: Any, duty: Duty, member_ids: list[int], group_ids: list[int]
    ) -> None:
        desired = set(member_ids)
        existing = (
            await session.execute(
                select(DutyAssignment).where(DutyAssignment.duty_id == duty.id)
            )
        ).scalars().all()
        existing_by_user = {a.user_id: a for a in existing}
        for user_id, assignment in existing_by_user.items():
            if user_id not in desired:
                await session.delete(assignment)
        for user_id in member_ids:
            if user_id in existing_by_user:
                continue
            session.add(
                DutyAssignment(
                    duty_id=duty.id,
                    user_id=user_id,
                    group_id=group_ids[0] if group_ids else None,
                )
            )
        await session.flush()

    async def _notify(
        self, session: Any, duty: Duty, user_ids: list[int], action: str, *, reason: str = ""
    ) -> None:
        if not user_ids:
            return
        title, body, payload = _notification_content(duty, action, reason)
        for user_id in user_ids:
            await self.notifications.enqueue(
                session,
                recipient_id=user_id,
                type=f"duty.{action}",
                title=title,
                body=body,
                payload=payload,
                dedup_key=_notification_key(duty.id, user_id, action),
            )

    async def _publish(
        self, session: Any, event_type: str, duty: Duty, *, user_ids: list[int], **extra: Any
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="duty",
                aggregate_id=str(duty.id),
                payload={
                    "duty_id": duty.id,
                    "title": duty.title,
                    "starts_at": duty.starts_at.isoformat(),
                    "location": duty.location,
                    "user_ids": user_ids,
                    **extra,
                },
            ),
            session=session,
        )

    async def _mark_notification_acknowledged(
        self, session: Any, duty_id: int, user_id: int
    ) -> None:
        from app.core.notifications.models import Notification

        result = await session.execute(
            select(Notification.id).where(
                Notification.recipient_id == user_id,
                Notification.dedup_key == _assignment_key(duty_id, user_id),
            )
        )
        for (notification_id,) in result.all():
            await self.notifications.mark_acknowledged(session, notification_id)


# --------------------------------------------------------------------------- keys


def _reminder_key(duty: Duty, user_id: int, offset_minutes: int) -> str:
    return f"duty:{duty.id}:{user_id}:reminder:{offset_minutes}:{int(duty.starts_at.timestamp())}"


def _assignment_key(duty_id: int, user_id: int) -> str:
    return f"duty:{duty_id}:{user_id}:assign"


def _notification_key(duty_id: int, user_id: int, action: str) -> str | None:
    if action == "assigned":
        return _assignment_key(duty_id, user_id)
    if action in ("cancelled", "unassigned"):
        return f"duty:{duty_id}:{user_id}:{action}"
    return None  # "updated": every edit notifies again


def _notification_content(duty: Duty, action: str, reason: str) -> tuple[str, str, dict]:
    when = f"{format_dt(duty.starts_at)} — {format_dt(duty.ends_at)}"
    where = duty.location or "—"
    ack_markup = {
        "reply_markup": {
            "inline_keyboard": [
                [{"text": "✅ Ознакомлен", "callback_data": f"duty:ack:{duty.id}"}]
            ]
        }
    }
    if action == "assigned":
        return (
            "🚨 Новое назначение",
            f"<b>{duty.title}</b>\n🕐 {when}\n📍 {where}",
            {"duty_id": duty.id, **ack_markup},
        )
    if action == "updated":
        return (
            "🔄 Наряд изменён",
            f"<b>{duty.title}</b>\n🕐 {when}\n📍 {where}",
            {"duty_id": duty.id},
        )
    if action == "cancelled":
        suffix = f"\nПричина: {reason}" if reason else ""
        return (
            "⛔ Наряд отменён",
            f"<b>{duty.title}</b>\n🕐 {when}\n📍 {where}{suffix}",
            {"duty_id": duty.id},
        )
    if action == "unassigned":
        return (
            "ℹ️ Вы сняты с наряда",
            f"<b>{duty.title}</b>\n🕐 {when}\n📍 {where}",
            {"duty_id": duty.id},
        )
    return ("Наряд", duty.title, {"duty_id": duty.id})


#: Process-wide service singleton (uses the shared event bus and notification
#: service from the container).
duty_service = DutyService()
