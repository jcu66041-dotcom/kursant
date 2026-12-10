"""Tests for the schedule_changes module."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.modules.registry import module_registry
from app.db.mixins import utcnow
from app.groups.models import Group
from app.modules.schedule.enums import ScheduleType
from app.modules.schedule.models import Schedule, schedule_groups
from app.modules.schedule.repositories import ScheduleRepository
from app.modules.schedule_changes.models import ChangeType, ChangeStatus, ScheduleChange
from app.modules.schedule_changes.repositories import ScheduleChangeRepository
from app.modules.schedule_changes.services import schedule_change_service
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
async def lesson(session: AsyncSession, group: Group, user: User) -> Schedule:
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
        is_published=True,
        published_by=user.id,
    )
    session.add(s)
    await session.flush()
    await session.execute(
        schedule_groups.insert().values(schedule_id=s.id, group_id=group.id)
    )
    await session.flush()
    return s


# ---------------------------------------------------------------------------
# Module registration
# ---------------------------------------------------------------------------


def test_module_registered():
    assert "schedule_changes" in module_registry.installed_names()
    mod = module_registry.get("schedule_changes")
    assert mod.name == "schedule_changes"
    assert mod.title == "Изменения расписания"


def test_module_permissions_and_menu():
    mod = module_registry.get("schedule_changes")
    perms = {p.code for p in mod.register_permissions()}
    assert "schedule_changes.view" in perms
    assert "schedule_changes.manage" in perms

    items = mod.register_menu_items()
    assert len(items) == 1
    assert items[0].key == "schedule_changes"

    commands = mod.register_commands()
    cmd_codes = {c.command for c in commands}
    assert "schedule_changes" in cmd_codes
    assert "schedule_change" in cmd_codes


# ---------------------------------------------------------------------------
# Service tests
# ---------------------------------------------------------------------------


async def test_service_create_change(
    session: AsyncSession, group: Group, user: User, lesson: Schedule
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CHANGE_TEACHER,
        title="Замена преподавателя",
        description="Иванов заменён на Петрова",
        group_ids=[group.id],
        created_by=user.id,
        original_schedule_id=lesson.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        teacher="Петров А.В.",
        comment="Заболевание",
        is_urgent=True,
        status="published",
    )
    assert change.id is not None
    assert change.change_type == ChangeType.CHANGE_TEACHER
    assert change.is_urgent is True
    assert change.is_published is True
    assert len(change.groups) == 1
    assert change.groups[0].id == group.id


async def test_service_create_change_without_original(
    session: AsyncSession, group: Group, user: User
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.ADD_LESSON,
        title="Внеплановое занятие",
        description="Дополнительная консультация",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=2),
        ends_at=now + timedelta(days=2, hours=1),
        teacher="Сидоров И.И.",
        comment="Экзаменационная консультация",
        is_urgent=False,
        status="published",
    )
    assert change.id is not None
    assert change.original_schedule_id is None
    assert change.change_type == ChangeType.ADD_LESSON


async def test_service_publish_change(
    session: AsyncSession, group: Group, user: User
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CANCEL,
        title="Отмена занятия",
        description="Занятие отменено",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        status="draft",
    )
    assert change.is_published is False

    published = await schedule_change_service.publish_change(session, change, actor_id=user.id)
    assert published.is_published is True
    assert published.status == "published"


async def test_service_publish_already_published(
    session: AsyncSession, group: Group, user: User
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CANCEL,
        title="Отмена занятия",
        description="Занятие отменено",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        status="published",
    )
    with pytest.raises(Exception):
        await schedule_change_service.publish_change(session, change, actor_id=user.id)


async def test_service_cancel_change(
    session: AsyncSession, group: Group, user: User
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CANCEL,
        title="Отмена занятия",
        description="Занятие отменено",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        status="draft",
    )
    cancelled = await schedule_change_service.cancel_change(session, change, actor_id=user.id)
    assert cancelled.status == "cancelled"


async def test_repo_list_for_user(
    session: AsyncSession, group: Group, user: User, lesson: Schedule
):
    from app.groups.models import GroupMember

    session.add(GroupMember(group_id=group.id, user_id=user.id, is_leader=False))
    await session.flush()

    now = utcnow()
    await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CHANGE_TEACHER,
        title="Тестовое изменение",
        description="Тест",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        status="published",
    )

    changes = await ScheduleChangeRepository.list_for_user(session, user.id)
    assert len(changes) >= 1


async def test_repo_list_history(
    session: AsyncSession, group: Group, user: User, lesson: Schedule
):
    now = utcnow()
    change = await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CHANGE_TEACHER,
        title="Тестовое изменение",
        description="Тест",
        group_ids=[group.id],
        created_by=user.id,
        original_schedule_id=lesson.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        teacher="Петров А.В.",
        status="published",
    )

    history = await ScheduleChangeRepository.list_history(session, lesson.id)
    assert len(history) >= 1
    assert history[0].field_name == "change_created"


# ---------------------------------------------------------------------------
# Access control tests
# ---------------------------------------------------------------------------


async def test_user_sees_only_own_group_changes(
    session: AsyncSession, group: Group, user: User
):
    """User should only see changes for their own groups."""
    from app.groups.models import GroupMember

    # User is member of group 211
    session.add(GroupMember(group_id=group.id, user_id=user.id, is_leader=False))
    await session.flush()

    now = utcnow()
    # Create change for group 211
    await schedule_change_service.create_change(
        session,
        change_type=ChangeType.CHANGE_TEACHER,
        title="Изменение для группы 211",
        description="Тест",
        group_ids=[group.id],
        created_by=user.id,
        starts_at=now + timedelta(days=1),
        ends_at=now + timedelta(days=1, hours=2),
        status="published",
    )

    changes = await ScheduleChangeRepository.list_for_user(session, user.id)
    assert len(changes) >= 1
    assert all(c.title == "Изменение для группы 211" for c in changes)
