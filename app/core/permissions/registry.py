"""Permission registration and runtime access.

Permissions are simple strings (``module.action``). The registry is populated
once at boot from the core plus every installed module, then consulted for
authorization and admin listings. Registration is intentionally idempotent.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Permission:
    """Description of a single permission code."""

    code: str
    title: str
    description: str = ""
    module: str | None = None


class PermissionRegistry:
    """In-memory catalog of all known permissions."""

    def __init__(self) -> None:
        self._permissions: dict[str, Permission] = {}

    def register(
        self,
        code: str,
        title: str,
        description: str = "",
        *,
        module: str | None = None,
    ) -> Permission:
        """Register a permission, returning its canonical :class:`Permission`.

        Registering an already-known code keeps the first definition (wins-once
        semantics), so the core cannot be silently overridden by a module.
        """
        permission = Permission(
            code=code, title=title, description=description, module=module
        )
        self._permissions.setdefault(code, permission)
        return self._permissions[code]

    def register_many(self, permissions: list[Permission]) -> None:
        for permission in permissions:
            self.register(
                permission.code,
                permission.title,
                permission.description,
                module=permission.module,
            )

    def get(self, code: str) -> Permission | None:
        return self._permissions.get(code)

    def all(self) -> list[Permission]:
        return sorted(self._permissions.values(), key=lambda p: p.code)

    def codes(self) -> set[str]:
        return set(self._permissions)

    def __contains__(self, code: str) -> bool:
        return code in self._permissions

    def __len__(self) -> int:
        return len(self._permissions)


#: Process-wide singleton used by the authorization middleware and admin UI.
permission_registry = PermissionRegistry()
