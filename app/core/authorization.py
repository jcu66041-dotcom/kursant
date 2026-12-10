"""Server-side authorization.

Permissions are evaluated exclusively here (never in Telegram handlers), from
the union of a user's roles. ``SUPERADMIN`` bypasses all checks. The checks are
pure database queries — they never rely on lazy relationship loading, which is
not available on fresh instances in asyncio.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.core.permissions.constants import Roles
from app.users.models import Permission, Role, User, UserRole, role_permissions


async def load_permissions(session: Any, user: User) -> set[str]:
    """Return the set of permission codes granted to ``user``'s roles.

    A superadmin receives the wildcard ``"*"`` (everything allowed).
    """
    role_names = await _user_role_names(session, user.id)
    if Roles.SUPERADMIN in role_names:
        return {"*"}

    result = await session.execute(
        select(Permission.code)
        .join(role_permissions, role_permissions.c.permission_id == Permission.id)
        .join(UserRole, UserRole.role_id == role_permissions.c.role_id)
        .where(UserRole.user_id == user.id)
    )
    return {code for (code,) in result.all()}


async def has_permission(session: Any, user: User, code: str) -> bool:
    """Return whether ``user`` holds ``code`` (superadmin always passes)."""
    permissions = await load_permissions(session, user)
    return "*" in permissions or code in permissions


async def _user_role_names(session: Any, user_id: int) -> set[str]:
    result = await session.execute(
        select(Role.name).join(UserRole, UserRole.role_id == Role.id).where(
            UserRole.user_id == user_id
        )
    )
    return {name for (name,) in result.all()}
