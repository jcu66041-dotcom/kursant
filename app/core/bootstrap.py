"""Boot-time seeding of roles, permissions and module registry state."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.core.logging import get_logger
from app.core.modules.registry import module_registry
from app.core.permissions.constants import BUILTIN_ROLE_DEFAULTS, Permissions, Roles
from app.core.permissions.registry import permission_registry
from app.users.models import Permission, Role, role_permissions

logger = get_logger(__name__)

_ROLE_TITLES = {
    Roles.SUPERADMIN: "Супер-администратор",
    Roles.ADMIN: "Администратор",
    Roles.MODERATOR: "Модератор",
    Roles.USER: "Пользователь",
}

_CORE_PERMISSION_TITLES = {
    Permissions.USER_VIEW: "Просмотр профиля",
    Permissions.USER_MANAGE: "Управление пользователями",
    Permissions.USER_IMPORT: "Импорт пользователей из CSV",
    Permissions.GROUP_MANAGE: "Управление группами",
    Permissions.MODULE_MANAGE: "Управление модулями",
    Permissions.AUDIT_VIEW: "Просмотр журнала действий",
    Permissions.SETTINGS_EDIT: "Изменение настроек",
    Permissions.NOTIFY_SEND: "Отправка уведомлений",
}


def register_core_permissions() -> None:
    """Register the core permission codes into the global registry (idempotent)."""
    for code, title in _CORE_PERMISSION_TITLES.items():
        permission_registry.register(code, title, module="core")


async def seed_roles_and_permissions(session: Any) -> None:
    """Ensure built-in roles, permission rows and their links exist."""
    register_core_permissions()

    # 1. Permission rows mirror the in-memory registry.
    existing_perms = dict(
        (await session.execute(select(Permission.code, Permission))).all()
    )
    for perm in permission_registry.all():
        if perm.code not in existing_perms:
            session.add(
                Permission(
                    code=perm.code,
                    title=perm.title,
                    description=perm.description,
                    module=perm.module,
                )
            )
    await session.flush()

    # 2. Built-in roles.
    existing_roles = dict((await session.execute(select(Role.name, Role))).all())
    for name in Roles.ALL:
        if name not in existing_roles:
            session.add(
                Role(
                    name=name,
                    title=_ROLE_TITLES.get(name, name),
                    description="",
                    is_system=True,
                )
            )
    await session.flush()

    # 3. Link role -> permission defaults (SUPERADMIN is intentionally skipped:
    #    it bypasses permission checks entirely). Module permissions registered
    #    at discovery time are granted to ADMIN (everything) and MODERATOR
    #    (all .manage/.view codes).
    role_by_name = dict((await session.execute(select(Role.name, Role))).all())
    perm_by_code = dict((await session.execute(select(Permission.code, Permission))).all())

    grants: dict[str, set[str]] = {
        name: set(codes) for name, codes in BUILTIN_ROLE_DEFAULTS.items()
    }
    all_codes = set(perm_by_code)
    grants[Roles.ADMIN] |= all_codes
    grants[Roles.MODERATOR] |= {
        code for code in all_codes if code.endswith(".manage") or code.endswith(".view")
    }

    for role_name, codes in grants.items():
        role = role_by_name.get(role_name)
        if role is None:
            continue
        current = {p.code for p in role.permissions}
        for code in codes:
            if code in current or code not in perm_by_code:
                continue
            await session.execute(
                role_permissions.insert().values(
                    role_id=role.id, permission_id=perm_by_code[code].id
                )
            )
    await session.flush()


async def bootstrap(session: Any) -> None:
    """Run everything needed before the bot starts serving requests."""
    await seed_roles_and_permissions(session)
    await module_registry.sync_with_database(session)
    await session.commit()
    logger.info("Bootstrap complete: %d roles, %d permissions, %d modules",
                len(Roles.ALL), len(permission_registry), len(module_registry.installed_names()))
