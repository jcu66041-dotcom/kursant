"""Tests for user registration, roles, invitations, blocking and CSV import."""

from sqlalchemy import select

from app.core.exceptions import ValidationError
from app.core.permissions.constants import Roles
from app.groups.models import Group
from app.groups.repositories import GroupRepository
from app.users.models import Role, UserRole
from app.users.schemas import UserImportRow
from app.users.services import UserService


async def test_register_creates_user_with_default_role(seeded):
    service = UserService()
    user, created = await service.register_or_update(
        seeded, telegram_id=1, username="ivan", first_name="Иван", last_name="Иванов"
    )
    assert created is True
    assert user.role_names == {Roles.USER}
    assert user.bot_started is True
    assert user.full_name == "Иван Иванов"


async def test_register_is_idempotent(seeded):
    service = UserService()
    user, created = await service.register_or_update(
        seeded, telegram_id=2, username=None, first_name="A", last_name=None
    )
    assert created is True

    again, created2 = await service.register_or_update(
        seeded, telegram_id=2, username="a2", first_name="A", last_name=None
    )
    assert created2 is False
    assert again.id == user.id
    assert again.username == "a2"


async def test_superadmin_assigned_from_settings(seeded, monkeypatch):
    monkeypatch.setattr("app.core.config.settings.superadmin_ids", [777], raising=False)
    service = UserService()
    user, _ = await service.register_or_update(
        seeded, telegram_id=777, username=None, first_name="Root", last_name=None
    )
    assert user.is_superadmin is True


async def test_block_and_unblock(seeded):
    service = UserService()
    user, _ = await service.register_or_update(
        seeded, telegram_id=3, username=None, first_name="B", last_name=None
    )
    await service.set_blocked(seeded, user, True, actor_id=None)
    await seeded.commit()
    assert (await service.users.get(seeded, user.id)).is_blocked is True

    await service.set_blocked(seeded, user, False, actor_id=None)
    await seeded.commit()
    assert (await service.users.get(seeded, user.id)).is_blocked is False


async def test_invitation_redeem_flow(seeded):
    service = UserService()
    invitation = await service.create_invitation(
        seeded, created_by=None, role_name=Roles.MODERATOR
    )
    user, _ = await service.register_or_update(
        seeded, telegram_id=4, username=None, first_name="C", last_name=None
    )
    redeemed = await service.redeem_invitation(seeded, user, invitation.token)

    assert redeemed.uses == 1
    # Verify the persisted roles via a fresh query (identity-map independent).
    role_names = {
        name
        for (name,) in (
            await seeded.execute(
                select(Role.name)
                .join(UserRole, UserRole.role_id == Role.id)
                .where(UserRole.user_id == user.id)
            )
        ).all()
    }
    assert role_names == {Roles.USER, Roles.MODERATOR}

    # A consumed single-use invitation cannot be redeemed again.
    other, _ = await service.register_or_update(
        seeded, telegram_id=5, username=None, first_name="D", last_name=None
    )
    try:
        await service.redeem_invitation(seeded, other, invitation.token)
    except ValidationError:
        pass
    else:
        raise AssertionError("expected ValidationError for consumed invitation")


async def test_csv_import_creates_users_and_groups(seeded):
    service = UserService()
    rows = [
        UserImportRow(telegram_id=10, first_name="A", group="211"),
        UserImportRow(telegram_id=11, first_name="B", role=Roles.MODERATOR),
    ]
    result = await service.import_users_csv(seeded, rows)
    assert result.created == 2
    assert result.errors == []

    user = await service.users.get_by_telegram_id(seeded, 10)
    assert user is not None

    group = (await seeded.execute(select(Group).where(Group.name == "211"))).scalar_one()
    members = await GroupRepository.list_members(seeded, group.id)
    assert len(members) == 1
    assert members[0].user.telegram_id == 10
