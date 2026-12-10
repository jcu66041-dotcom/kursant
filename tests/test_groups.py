"""Tests for group business logic."""

from app.core.exceptions import DuplicateError
from app.groups.services import GroupService
from app.users.services import UserService


async def test_create_group_and_add_member(seeded):
    group_service = GroupService()
    user_service = UserService()

    group = await group_service.create_group(seeded, name="211", description="Группа")
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=1, username=None, first_name="A", last_name=None
    )

    await group_service.add_member(seeded, group.id, user.id, is_leader=True)
    members = await group_service.repo.list_members(seeded, group.id)
    assert len(members) == 1
    assert members[0].is_leader is True
    assert members[0].user.telegram_id == 1


async def test_duplicate_group_raises(seeded):
    group_service = GroupService()
    await group_service.create_group(seeded, name="211")

    try:
        await group_service.create_group(seeded, name="211")
    except DuplicateError:
        pass
    else:
        raise AssertionError("expected DuplicateError")


async def test_remove_member(seeded):
    group_service = GroupService()
    user_service = UserService()

    group = await group_service.create_group(seeded, name="212")
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=2, username=None, first_name="B", last_name=None
    )
    await group_service.add_member(seeded, group.id, user.id)

    assert await group_service.remove_member(seeded, group.id, user.id) is True
    assert await group_service.remove_member(seeded, group.id, user.id) is False
