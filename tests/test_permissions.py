"""Tests for role/permission seeding and server-side authorization."""

from app.core.authorization import has_permission, load_permissions
from app.core.permissions.constants import Permissions, Roles
from app.users.repositories import RoleRepository
from app.users.services import UserService


async def _make_user(session, tg_id: int, role_name: str):
    service = UserService()
    user = await service.users.create(
        session, telegram_id=tg_id, first_name="Test", timezone="UTC"
    )
    await service.grant_role(session, user, role_name)
    await session.commit()
    return user


async def test_builtin_roles_seeded(seeded):
    roles = await RoleRepository.list_roles(seeded)
    names = {r.name for r in roles}
    assert names == set(Roles.ALL)


async def test_admin_permissions(seeded):
    user = await _make_user(seeded, 1001, Roles.ADMIN)
    perms = await load_permissions(seeded, user)
    assert Permissions.MODULE_MANAGE in perms
    assert Permissions.USER_MANAGE in perms
    assert Permissions.GROUP_MANAGE in perms
    assert await has_permission(seeded, user, Permissions.MODULE_MANAGE)


async def test_user_has_only_view(seeded):
    user = await _make_user(seeded, 1002, Roles.USER)
    perms = await load_permissions(seeded, user)
    assert Permissions.USER_VIEW in perms
    assert Permissions.MODULE_MANAGE not in perms
    assert not await has_permission(seeded, user, Permissions.MODULE_MANAGE)


async def test_superadmin_bypasses_everything(seeded):
    user = await _make_user(seeded, 1003, Roles.SUPERADMIN)
    perms = await load_permissions(seeded, user)
    assert perms == {"*"}
    assert await has_permission(seeded, user, "anything.at.all")
