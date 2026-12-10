"""Tests for the events module: lifecycle, registration, capacity/waitlist."""

from datetime import timedelta

import pytest

from app.core.exceptions import ValidationError
from app.db.mixins import utcnow
from app.groups.models import GroupMember
from app.groups.services import GroupService
from app.modules.events.enums import EventStatus, ParticipantStatus
from app.modules.events.repositories import EventRepository
from app.modules.events.services import events_service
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


async def _add_member(seeded, group_id: int, user_id: int) -> None:
    seeded.add(GroupMember(group_id=group_id, user_id=user_id))
    await seeded.flush()


def _slot(hours_from_now: float = 48.0):
    now = utcnow()
    starts = now + timedelta(hours=hours_from_now)
    return starts, starts + timedelta(hours=2)


async def test_create_published_event(seeded):
    group = await _group(seeded, "211")
    user = await _user(seeded, 301)
    starts, ends = _slot()

    event = await events_service.create_event(
        seeded,
        title="День открытых дверей",
        description="Описание",
        starts_at=starts,
        ends_at=ends,
        location="Актовый зал",
        group_ids=[group.id],
        created_by=user.id,
        status=EventStatus.PUBLISHED.value,
    )
    assert event.id is not None
    assert event.status == EventStatus.PUBLISHED.value
    assert len(event.groups) == 1


async def test_register_capacity_and_waitlist(seeded):
    group = await _group(seeded, "212")
    u1 = await _user(seeded, 302, "Иван")
    u2 = await _user(seeded, 303, "Пётр")
    await _add_member(seeded, group.id, u1.id)
    await _add_member(seeded, group.id, u2.id)
    starts, ends = _slot()

    event = await events_service.create_event(
        seeded, title="Лекция", description="", starts_at=starts, ends_at=ends,
        location="Ауд. 1", group_ids=[group.id], created_by=u1.id,
        status=EventStatus.PUBLISHED.value, capacity=1,
    )

    p1 = await events_service.register(seeded, event, user_id=u1.id)
    assert p1.status == ParticipantStatus.REGISTERED.value

    p2 = await events_service.register(seeded, event, user_id=u2.id)
    assert p2.status == ParticipantStatus.WAITLIST.value

    # Cancel the first registration -> waitlisted user is promoted.
    await events_service.cancel_registration(seeded, event, user_id=u1.id)
    event = await EventRepository.get(seeded, event.id)
    promoted = next(p for p in event.participants if p.user_id == u2.id)
    assert promoted.status == ParticipantStatus.REGISTERED.value


async def test_register_requires_audience(seeded):
    group = await _group(seeded, "213")
    member = await _user(seeded, 304)
    outsider = await _user(seeded, 305)
    await _add_member(seeded, group.id, member.id)
    starts, ends = _slot()

    event = await events_service.create_event(
        seeded, title="Экскурсия", description="", starts_at=starts, ends_at=ends,
        location="Город", group_ids=[group.id], created_by=member.id,
        status=EventStatus.PUBLISHED.value,
    )
    with pytest.raises(ValidationError):
        await events_service.register(seeded, event, user_id=outsider.id)


async def test_cancel_event(seeded):
    group = await _group(seeded, "214")
    user = await _user(seeded, 306)
    starts, ends = _slot()

    event = await events_service.create_event(
        seeded, title="Концерт", description="", starts_at=starts, ends_at=ends,
        location="Сцена", group_ids=[group.id], created_by=user.id,
        status=EventStatus.PUBLISHED.value,
    )
    cancelled = await events_service.cancel_event(seeded, event, actor_id=user.id, reason="погода")
    assert cancelled.status == EventStatus.CANCELLED.value
    assert cancelled.cancellation_reason == "погода"
