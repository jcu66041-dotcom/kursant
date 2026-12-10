"""Tests for the schedule module: repository, service, and module registration."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ValidationError
from app.core.modules.registry import module_registry
from app.db.mixins import utcnow
from app.groups.models import Group
from app.modules.schedule.enums import ScheduleType
from app.modules.schedule.models import Schedule, schedule_groups
from app.modules.schedule.repositories import ScheduleRepository
from app.modules.schedule.services import ScheduleConflictError, schedule_service
from app.users.models import User


@pytest.fixture
async def group(session: AsyncSession) -> Group:
    g = Group(name="211", description="Группа 211")
    session.add(g)
    await session.flush()
    return g


@pytest.fixture
async def user(session: AsyncSession) -> User:
    u = User(
        telegram_id=12345,
        first_name="Иван",
        last_name="Иванов",
        timezone="Europe/Moscow",
    )
    session.add(u)
    await session.flush()
    return u


@pytest.fixture
async def schedule_item(session: AsyncSession, group: Group, user: User) -> Schedule:
    now = utcnow()
    s = Schedule(
        title="Математический анализ",
        subject="Математический анализ",
        schedule_type=ScheduleType.LECTURE.value,
        location="Ауд. 101",
        teacher="Иванов П.С.",
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        created_by=user.id,
    )
    session.add(s)
    await session.flush()
    # Insert into the association table directly to avoid lazy-load issues
    # with async SQLite + relationship assignment after flush.
    await session.execute(
        schedule_groups.insert().values(schedule_id=s.id, group_id=group.id)
    )
    await session.flush()
    return s


# ---------------------------------------------------------------------------
# Repository tests
# ---------------------------------------------------------------------------


async def test_repo_get_and_list(session: AsyncSession, schedule_item: Schedule, group: Group):
    fetched = await ScheduleRepository.get(session, schedule_item.id)
    assert fetched is not None
    assert fetched.id == schedule_item.id
    assert fetched.title == "Математический анализ"
    assert len(fetched.groups) == 1
    assert fetched.groups[0].id == group.id

    all_items = await ScheduleRepository.list_schedules(session)
    assert len(all_items) == 1

    by_group = await ScheduleRepository.list_schedules(session, group_id=group.id)
    assert len(by_group) == 1


async def test_repo_list_for_user(session: AsyncSession, schedule_item: Schedule, group: Group, user: User):
    from app.groups.models import GroupMember

    session.add(GroupMember(group_id=group.id, user_id=user.id, is_leader=False))
    await session.flush()

    items = await ScheduleRepository.list_for_user(session, user.id)
    assert len(items) == 1
    assert items[0].id == schedule_item.id


async def test_repo_conflicts(session: AsyncSession, schedule_item: Schedule, group: Group):
    # Same group, overlapping time -> conflict.
    conflicts = await ScheduleRepository.find_conflicts(
        session, group.id,
        schedule_item.starts_at + timedelta(minutes=30),
        schedule_item.ends_at - timedelta(minutes=30),
    )
    assert len(conflicts) == 1
    assert conflicts[0].id == schedule_item.id

    # Same group, non-overlapping time -> no conflict.
    conflicts = await ScheduleRepository.find_conflicts(
        session, group.id,
        schedule_item.ends_at + timedelta(hours=1),
        schedule_item.ends_at + timedelta(hours=3),
    )
    assert len(conflicts) == 0


# ---------------------------------------------------------------------------
# Service tests
# ---------------------------------------------------------------------------


async def test_service_create_schedule(session: AsyncSession, group: Group, user: User):
    now = utcnow()
    starts = now + timedelta(days=2)
    ends = starts + timedelta(hours=2)

    schedule = await schedule_service.create_schedule(
        session,
        title="Физика",
        subject="Физика",
        schedule_type=ScheduleType.LAB.value,
        location="Ауд. 205",
        teacher="Петров А.В.",
        starts_at=starts,
        ends_at=ends,
        group_ids=[group.id],
        created_by=user.id,
    )
    assert schedule.id is not None
    assert schedule.title == "Физика"
    assert schedule.schedule_type == ScheduleType.LAB.value
    assert schedule.is_cancelled is False
    assert len(schedule.groups) == 1
    assert schedule.groups[0].id == group.id


async def test_service_create_conflict(session: AsyncSession, schedule_item: Schedule, group: Group, user: User):
    # Try to create overlapping schedule for the same group.
    with pytest.raises(ScheduleConflictError):
        await schedule_service.create_schedule(
            session,
            title="Конфликт",
            subject="Конфликт",
            schedule_type=ScheduleType.PRACTICE.value,
            location="Ауд. 1",
            teacher="Преподаватель",
            starts_at=schedule_item.starts_at + timedelta(minutes=30),
            ends_at=schedule_item.ends_at - timedelta(minutes=30),
            group_ids=[group.id],
            created_by=user.id,
        )


async def test_service_update_schedule(session: AsyncSession, schedule_item: Schedule, group: Group, user: User):
    now = utcnow()
    starts = now + timedelta(days=5)
    ends = starts + timedelta(hours=3)

    updated = await schedule_service.update_schedule(
        session,
        schedule_item,
        title="Обновлённый анализ",
        subject="Анализ",
        schedule_type=ScheduleType.PRACTICE.value,
        location="Ауд. 102",
        teacher="Сидоров И.И.",
        starts_at=starts,
        ends_at=ends,
        group_ids=[group.id],
        actor_id=user.id,
    )
    assert updated.title == "Обновлённый анализ"
    assert updated.schedule_type == ScheduleType.PRACTICE.value
    assert updated.location == "Ауд. 102"
    assert updated.teacher == "Сидоров И.И."


async def test_service_cancel_schedule(session: AsyncSession, schedule_item: Schedule, user: User):
    cancelled = await schedule_service.cancel_schedule(
        session, schedule_item, actor_id=user.id, reason="Преподаватель заболел"
    )
    assert cancelled.is_cancelled is True


async def test_service_cancel_already_cancelled(session: AsyncSession, schedule_item: Schedule, user: User):
    await schedule_service.cancel_schedule(session, schedule_item, actor_id=user.id)
    with pytest.raises(ValidationError):
        await schedule_service.cancel_schedule(session, schedule_item, actor_id=user.id)


# ---------------------------------------------------------------------------
# Module registration tests
# ---------------------------------------------------------------------------


def test_module_registered():
    assert "schedule" in module_registry.installed_names()
    mod = module_registry.get("schedule")
    assert mod.name == "schedule"
    assert mod.title == "Расписание"


def test_module_permissions_and_menu():
    mod = module_registry.get("schedule")
    perms = {p.code for p in mod.register_permissions()}
    assert "schedule.view" in perms
    assert "schedule.manage" in perms

    items = mod.register_menu_items()
    assert len(items) == 1
    assert items[0].key == "schedule"
    assert items[0].callback == "schedule:menu"

    commands = mod.register_commands()
    cmd_codes = {c.command for c in commands}
    assert "schedule" in cmd_codes
    assert "newschedule" in cmd_codes
