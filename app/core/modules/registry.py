"""Automatic module discovery, registration and enablement management.

``ModuleRegistry`` keeps the set of *installed* modules (code present and
importable) separate from the set of *enabled* modules (turned on for users,
persisted in the ``modules`` table). Discovery never imports arbitrary code
from a database — only packages already present in ``app.modules``.
"""

from __future__ import annotations

import importlib
import pkgutil
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ModuleNotFoundError
from app.core.logging import get_logger
from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.modules.models import Module as ModuleModel
from app.core.permissions.registry import permission_registry

logger = get_logger(__name__)


class ModuleRegistry:
    """Registers installed modules and manages their enabled state."""

    def __init__(self) -> None:
        self._modules: dict[str, BaseModule] = {}

    # --- installation ---------------------------------------------------------

    def register(self, module: BaseModule) -> None:
        """Register a module instance (idempotent; wins-once per name)."""
        if module.name in self._modules:
            logger.warning("Module %r already registered; skipping", module.name)
            return
        self._modules[module.name] = module
        # Surface the module's permissions into the global permission catalog.
        permission_registry.register_many(module.register_permissions())
        logger.info("Registered module %s v%s", module.name, module.version)

    def discover(self) -> list[str]:
        """Import ``app.modules`` and register every discovered module.

        Convention: each functional module lives in ``app/modules/<name>/`` and
        exposes a ``module`` attribute holding its :class:`BaseModule` instance.
        Returns the list of newly registered module names.
        """
        import app.modules as modules_pkg  # local import to avoid cycle at import time

        discovered: list[str] = []
        for info in pkgutil.iter_modules(modules_pkg.__path__):
            if not info.ispkg:
                continue
            try:
                package = importlib.import_module(f"{modules_pkg.__name__}.{info.name}")
            except Exception:  # noqa: BLE001 - a broken module must not kill the boot
                logger.exception("Failed to import module package %r", info.name)
                continue
            instance = getattr(package, "module", None)
            if isinstance(instance, BaseModule):
                self.register(instance)
                discovered.append(instance.name)
        return discovered

    # --- queries ---------------------------------------------------------------

    def get(self, name: str) -> BaseModule:
        try:
            return self._modules[name]
        except KeyError as exc:
            raise ModuleNotFoundError(f"Unknown module: {name}") from exc

    def all(self) -> list[BaseModule]:
        return sorted(self._modules.values(), key=lambda m: m.name)

    def installed_names(self) -> set[str]:
        return set(self._modules)

    # --- enablement (database-backed) -------------------------------------------

    async def sync_with_database(self, session: AsyncSession, default_enabled: bool = True) -> None:
        """Insert newly discovered modules into ``modules`` so admins can toggle them.

        Existing rows (including their enabled state and settings) are never
        overwritten — the database is the source of truth after first boot.
        """
        existing = {
            name
            for (name,) in (await session.execute(select(ModuleModel.name))).all()
        }
        for name, module in self._modules.items():
            if name in existing:
                continue
            session.add(
                ModuleModel(
                    name=name,
                    title=module.title,
                    version=module.version,
                    is_enabled=default_enabled,
                )
            )
        await session.flush()

    async def get_enabled_names(self, session: AsyncSession) -> set[str]:
        """Return the names of modules currently enabled in the database."""
        result = await session.execute(
            select(ModuleModel.name).where(ModuleModel.is_enabled.is_(True))
        )
        enabled = {name for (name,) in result.all()}
        # A module with a missing dependency cannot actually run.
        return self._resolve_dependencies(enabled)

    async def set_enabled(
        self, session: AsyncSession, name: str, enabled: bool
    ) -> BaseModule:
        """Enable or disable a module. Disabling never deletes module data."""
        module = self.get(name)
        row = (
            await session.execute(select(ModuleModel).where(ModuleModel.name == name))
        ).scalar_one_or_none()
        if row is None:
            # Allow toggling even if sync hasn't run yet.
            row = ModuleModel(
                name=name, title=module.title, version=module.version, is_enabled=False
            )
            session.add(row)
        if enabled:
            missing = self._missing_dependencies(name, enabled_only=True)
            if missing:
                raise ModuleNotFoundError(
                    f"Module {name!r} requires: {', '.join(sorted(missing))}"
                )
        row.is_enabled = enabled
        await session.flush()
        logger.info("Module %r %s", name, "enabled" if enabled else "disabled")
        return module

    def _resolve_dependencies(self, enabled: set[str]) -> set[str]:
        """Drop enabled modules whose dependencies are not all enabled."""
        resolved: set[str] = set()
        changed = True
        while changed:
            changed = False
            for name in self._modules:
                if name in resolved or name not in enabled:
                    continue
                missing = {
                    dep for dep in self._modules[name].dependencies if dep not in enabled
                }
                if missing:
                    continue
                resolved.add(name)
                changed = True
        return resolved

    def _missing_dependencies(self, name: str, enabled_only: bool = False) -> set[str]:
        module = self._modules[name]
        missing = set()
        for dep in module.dependencies:
            if dep not in self._modules:
                missing.add(dep)
        return missing

    # --- aggregation for the boot / menu / command layers -------------------------

    def collect_permissions(self) -> dict[str, list[Any]]:
        return {m.name: m.register_permissions() for m in self._modules.values()}

    def collect_commands(self, enabled_names: set[str]) -> list[CommandSpec]:
        commands: list[CommandSpec] = []
        for name, module in self._modules.items():
            if name in enabled_names:
                commands.extend(module.register_commands())
        return commands

    def build_menu(
        self,
        enabled_names: set[str],
        user_permissions: set[str],
        is_superadmin: bool = False,
    ) -> list[MenuItem]:
        """Return visible main-menu items for a user, ordered by ``order``.

        Items from disabled modules are excluded; items with a permission are
        hidden unless the user holds it (or is a superadmin).
        """
        items: list[MenuItem] = []
        for name, module in self._modules.items():
            if name not in enabled_names:
                continue
            for item in module.register_menu_items():
                if item.permission and not is_superadmin and item.permission not in user_permissions:
                    continue
                items.append(item)
        return sorted(items, key=lambda i: (i.order, i.title))

    def describe(self) -> list[dict[str, Any]]:
        return [
            {
                "name": m.name,
                "title": m.title,
                "version": m.version,
                "description": m.description,
                "dependencies": list(m.dependencies),
                "menu_items": len(m.register_menu_items()),
                "permissions": len(m.register_permissions()),
            }
            for m in self.all()
        ]


#: Process-wide module registry singleton.
module_registry = ModuleRegistry()
