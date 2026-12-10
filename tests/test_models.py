"""Tests for core ORM models and relationships."""

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.groups.models import Group, GroupMember
from app.groups.repositories import GroupRepository
from app.users.models import Role, User, UserRole


async def test_user_persistence(session):
    user = User(telegram_id=123, first_name="Иван", username="ivan")
    session.add(user)
    await session.commit()

    loaded = await session.get(User, user.id)
    assert loaded is not None
    assert loaded.telegram_id == 123
    assert loaded.first_name == "Иван"
    assert loaded.is_blocked is False


async def test_role_and_user_role(session):
    role = Role(name="admin", title="Администратор", is_system=True)
    session.add(role)
    await session.flush()

    user = User(telegram_id=1, first_name="A")
    session.add(user)
    await session.flush()

    session.add(UserRole(user_id=user.id, role_id=role.id))
    await session.commit()

    loaded = (
        await session.execute(
            select(User)
            .options(selectinload(User.user_roles).selectinload(UserRole.role))
            .where(User.id == user.id)
        )
    ).scalar_one()
    assert loaded.role_names == {"admin"}
    assert loaded.is_superadmin is False


async def test_group_membership(session):
    group = Group(name="211", description="Учебная группа")
    session.add(group)
    await session.flush()

    user = User(telegram_id=2, first_name="B")
    session.add(user)
    await session.flush()

    session.add(GroupMember(group_id=group.id, user_id=user.id, is_leader=True))
    await session.commit()

    members = await GroupRepository.list_members(session, group.id)
    assert len(members) == 1
    assert members[0].is_leader is True
    assert members[0].user.telegram_id == 2
