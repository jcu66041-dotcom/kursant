"""Tests for the duties module: lifecycle, validation, reminders, events."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.events.models import OutboxEvent
from app.core.exceptions import ValidationError
from app.core.notifications.models import Notification
from app.db.mixins import utcnow
from app.groups.services import GroupService
from app.modules.duties.enums import DutyReminderStatus, DutyStatus
from app.modules.duties.models import (
    DutyAcknowledgement,
    DutyReminder,
)
from app.modules.duties.services import DutyConflictError, duty_service
from app.users.services import UserService

user_service = UserService()
group_service = GroupService()


async def _user(seeded, tg_id: int, name: str = "A"):
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=tg_id, username=None, first_name=name, last_name=None
    )
    return user


async def _group(seeded, name: str):
    return await group_service.create_group(seeded, name=name)


def _slot(hours_from_now: float = 48.0, duration_hours: float = 4.0):
    """Return (starts_at, ends_at) in naive UTC."""
    now = utcnow()
    starts = now + timedelta(hours=hours_from_now)
    return starts, starts + timedelta(hours=duration_hours)


async def _create(seeded, *, member_ids, group_ids=(), hours=48.0, **kwargs):
    starts_at, ends_at = _slot(hours)
    return await duty_service.create_duty(
        seeded,
        title=kwargs.get("title", "Наряд"),
        description=kwargs.get("description", ""),
        location=kwargs.get("location", "Пост №1"),
        starts_at=starts_at,
        ends_at=ends_at,
        group_ids=list(group_ids),
        member_ids=list(member_ids),
        responsible_id=None,
        created_by=None,
    )


# --------------------------------------------------------------------- creation


async def test_create_duty_assigns_multiple_users(seeded):
    group = await _group(seeded, "211")
    u1 = await _user(seeded, 101, "Иван")
    u2 = await _user(seeded, 102, "Пётр")
    await group_service.add_member(seeded, group.id, u1.id)
    await group_service.add_member(seeded, group.id, u2.id)

    duty = await _create(seeded, member_ids=[u1.id, u2.id], group_ids=[group.id])

    assert duty.id is not None
    assert duty.status == DutyStatus.SCHEDULED.value
    assert len(duty.assignments) == 2
    assert {a.user_id for a in duty.assignments} == {u1.id, u2.id}

    # Notifications enqueued (transactional, one per assignee).
    notifications = (
        (await seeded.execute(select(Notification))).scalars().all()
    )
    assert len(notifications) == 2
    assert all(n.type == "duty.assigned" for n in notifications)

    # Domain event published to the outbox.
    events = (await seeded.execute(select(OutboxEvent))).scalars().all()
    assert any(e.event_type == "duty.created" for e in events)


async def test_duplicate_assignment_is_deduplicated(seeded):
    u1 = await _user(seeded, 103)
    duty = await _create(seeded, member_ids=[u1.id, u1.id, u1.id])
    assert len(duty.assignments) == 1


async def test_membership_validation_rejects_outsider(seeded):
    group = await _group(seeded, "212")
    member = await _user(seeded, 104)
    outsider = await _user(seeded, 105)
    await group_service.add_member(seeded, group.id, member.id)

    with pytest.raises(ValidationError):
        await _create(seeded, member_ids=[outsider.id], group_ids=[group.id])


async def test_conflict_detection_and_override(seeded):
    u1 = await _user(seeded, 106)
    starts_at, ends_at = _slot(48.0)

    await duty_service.create_duty(
        seeded, title="Первый", description="", location="Пост",
        starts_at=starts_at, ends_at=ends_at, group_ids=[], member_ids=[u1.id],
        responsible_id=None, created_by=None,
    )

    # Overlapping duty -> conflict.
    with pytest.raises(DutyConflictError):
        await duty_service.create_duty(
            seeded, title="Второй", description="", location="Пост",
            starts_at=starts_at + timedelta(hours=1), ends_at=ends_at + timedelta(hours=1),
            group_ids=[], member_ids=[u1.id], responsible_id=None, created_by=None,
        )

    # Explicit override allowed.
    duty = await duty_service.create_duty(
        seeded, title="Второй", description="", location="Пост",
        starts_at=starts_at + timedelta(hours=1), ends_at=ends_at + timedelta(hours=1),
        group_ids=[], member_ids=[u1.id], responsible_id=None, created_by=None,
        allow_conflicts=True,
    )
    assert duty.id is not None


# ------------------------------------------------------------------------ editing


async def test_edit_duty_reassigns_and_notifies(seeded):
    group = await _group(seeded, "213")
    u1 = await _user(seeded, 107)
    u2 = await _user(seeded, 108)
    await group_service.add_member(seeded, group.id, u1.id)
    await group_service.add_member(seeded, group.id, u2.id)

    duty = await _create(seeded, member_ids=[u1.id], group_ids=[group.id])

    starts_at, ends_at = _slot(72.0)
    updated = await duty_service.update_duty(
        seeded, duty,
        title="Обновлён", description="", location="Пост",
        starts_at=starts_at, ends_at=ends_at, group_ids=[group.id],
        member_ids=[u1.id, u2.id], responsible_id=None, actor_id=None,
    )

    assert len(updated.assignments) == 2
    assert {a.user_id for a in updated.assignments} == {u1.id, u2.id}

    # u2 got a new-assignment notification; u1 got an update notification.
    types = {
        n.type
        for n in (await seeded.execute(select(Notification))).scalars().all()
    }
    assert "duty.assigned" in types
    assert "duty.updated" in types


async def test_edit_recomputes_reminders(seeded):
    u1 = await _user(seeded, 109)
    duty = await _create(seeded, member_ids=[u1.id], hours=25.0)
    reminders = (
        (await seeded.execute(select(DutyReminder).where(DutyReminder.duty_id == duty.id))).scalars().all()
    )
    assert len(reminders) == 2  # 24h and 1h offsets

    starts_at, ends_at = _slot(50.0)
    await duty_service.update_duty(
        seeded, duty, title=duty.title, description="", location=duty.location,
        starts_at=starts_at, ends_at=ends_at, group_ids=[], member_ids=[u1.id],
        responsible_id=None, actor_id=None,
    )
    reminders_after = (
        (await seeded.execute(select(DutyReminder).where(DutyReminder.duty_id == duty.id))).scalars().all()
    )
    assert len(reminders_after) == 2
    assert all(r.status == DutyReminderStatus.PENDING.value for r in reminders_after)


# ------------------------------------------------------------------------ cancel


async def test_cancel_duty(seeded):
    u1 = await _user(seeded, 110)
    duty = await _create(seeded, member_ids=[u1.id], hours=25.0)

    cancelled = await duty_service.cancel_duty(seeded, duty, actor_id=None, reason="погода")
    assert cancelled.status == DutyStatus.CANCELLED.value
    assert cancelled.cancel_reason == "погода"

    # Pending reminders removed.
    reminders = (
        (await seeded.execute(select(DutyReminder).where(DutyReminder.duty_id == duty.id))).scalars().all()
    )
    assert all(r.status != DutyReminderStatus.PENDING.value for r in reminders)

    notifications = (await seeded.execute(select(Notification))).scalars().all()
    assert any(n.type == "duty.cancelled" for n in notifications)


# --------------------------------------------------------------- acknowledgement


async def test_acknowledge_stores_timestamp(seeded):
    u1 = await _user(seeded, 111)
    duty = await _create(seeded, member_ids=[u1.id])

    ack = await duty_service.acknowledge(seeded, duty, u1)
    assert ack.acknowledged_at is not None

    rows = (
        (await seeded.execute(select(DutyAcknowledgement).where(DutyAcknowledgement.duty_id == duty.id))).scalars().all()
    )
    assert len(rows) == 1
    assert rows[0].user_id == u1.id

    # Idempotent: acknowledging again returns the same record.
    ack2 = await duty_service.acknowledge(seeded, duty, u1)
    assert ack2.id == ack.id


async def test_acknowledge_requires_assignment(seeded):
    u1 = await _user(seeded, 112)
    u2 = await _user(seeded, 113)
    duty = await _create(seeded, member_ids=[u1.id])
    with pytest.raises(ValidationError):
        await duty_service.acknowledge(seeded, duty, u2)


# -------------------------------------------------------------------- reminders


async def test_reminders_sent_only_when_due(seeded):
    u1 = await _user(seeded, 114)
    duty = await _create(seeded, member_ids=[u1.id], hours=25.0)

    # 24h reminder is due (duty starts in 25h -> reminder at 1h from now); 1h not.
    now = duty.starts_at - timedelta(hours=24) + timedelta(minutes=1)
    sent = await duty_service.send_due_reminders(seeded, now=now)
    assert sent == 1

    reminders = (
        (await seeded.execute(select(DutyReminder).where(DutyReminder.duty_id == duty.id))).scalars().all()
    )
    statuses = {r.status for r in reminders}
    assert DutyReminderStatus.SENT.value in statuses
    assert DutyReminderStatus.PENDING.value in statuses

    notifications = (await seeded.execute(select(Notification))).scalars().all()
    assert any(n.type == "duty.reminder" for n in notifications)


async def test_cancelled_duty_sends_no_reminders(seeded):
    u1 = await _user(seeded, 115)
    duty = await _create(seeded, member_ids=[u1.id], hours=25.0)
    await duty_service.cancel_duty(seeded, duty, actor_id=None)

    sent = await duty_service.send_due_reminders(
        seeded, now=duty.starts_at - timedelta(hours=23)
    )
    assert sent == 0
