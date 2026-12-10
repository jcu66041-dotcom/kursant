"""Permission subsystem: registration catalog and built-in role definitions."""

from app.core.permissions.constants import BUILTIN_ROLE_DEFAULTS, Permissions, Roles
from app.core.permissions.registry import Permission, PermissionRegistry, permission_registry

__all__ = [
    "BUILTIN_ROLE_DEFAULTS",
    "Permissions",
    "Roles",
    "Permission",
    "PermissionRegistry",
    "permission_registry",
]
