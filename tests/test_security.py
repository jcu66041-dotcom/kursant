"""Security-focused tests: role separation, group isolation, audit logging."""

from sqlalchemy import select

from app.core.audit import AuditLog
from app.core.authorization import has_permission
from app.core.permissions.constants import Roles
from app.modules.duties.services import duty_service
from app.users.services import UserService

user_service = UserService()


async def _user(seeded, tg_id: int, role_name: str):
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=tg_id, username=None, first_name="A", last_name=None
    )
    if role_name != Roles.USER:
        await user_service.grant_role(seeded, user, role_name)
        await seeded.commit()
        user = await user_service.users.get_by_telegram_id(seeded, tg_id)
    return user


async def test_plain_user_lacks_admin_permissions(seeded):
    user = await _user(seeded, 601, Roles.USER)
    for code in ("duty.manage", "canteen.manage", "lost_found.manage", "events.manage"):
        assert not await has_permission(seeded, user, code)


async def test_admin_has_module_permissions(seeded):
    admin = await _user(seeded, 602, Roles.ADMIN)
    for code in ("duty.manage", "canteen.manage", "lost_found.manage", "events.manage"):
        assert await has_permission(seeded, admin, code)


async def test_audit_log_recorded_on_duty_create(seeded):
    from datetime import timedelta

    from app.db.mixins import utcnow

    admin = await _user(seeded, 603, Roles.ADMIN)
    starts = utcnow() + timedelta(days=3)
    await duty_service.create_duty(
        seeded, title="Наряд", description="", location="Пост",
        starts_at=starts, ends_at=starts + timedelta(hours=4),
        group_ids=[], member_ids=[], responsible_id=None, created_by=admin.id,
    )
    logs = (await seeded.execute(select(AuditLog))).scalars().all()
    assert any(log.action == "duty.created" for log in logs)
