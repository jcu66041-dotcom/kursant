"""The ``BaseModule`` interface — the single extension point for the platform.

A functional module subclasses :class:`BaseModule`, implements whichever hooks
it needs, and is automatically discovered and registered at boot. The core
never imports a module's internals directly; everything flows through this
interface plus the :class:`~app.core.modules.registry.ModuleRegistry`.
"""

from __future__ import annotations

from abc import ABC
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, ClassVar

from app.core.permissions.registry import Permission

if TYPE_CHECKING:  # pragma: no cover - typing only

    pass


@dataclass(frozen=True)
class MenuItem:
    """A single entry of the dynamic main menu."""

    key: str
    title: str
    callback: str
    module: str
    #: Permission required to see/use the item (``None`` = everyone).
    permission: str | None = None
    #: Lower values appear first.
    order: int = 100


@dataclass(frozen=True)
class CommandSpec:
    """A bot command registered by a module (``/something``)."""

    command: str
    description: str
    permission: str | None = None


@dataclass(frozen=True)
class ModuleContext:
    """Services handed to a module during :meth:`BaseModule.initialize`.

    Modules reach shared infrastructure only through this context — never by
    importing another module's internals — which keeps modules decoupled.
    """

    bot: Any
    dispatcher: Any
    registry: Any  # ModuleRegistry
    event_bus: Any  # EventBus
    notifications: Any  # NotificationService
    session_factory: Any  # async_sessionmaker[AsyncSession]
    settings: Any


class BaseModule(ABC):
    """Abstract base class for every functional module.

    The class is split into two responsibilities:

    * **installation** — the code exists, discovered via
      :meth:`ModuleRegistry.discover` (``register_*`` hooks below);
    * **enablement** — whether it is turned on for users, tracked in the
      ``modules`` database table and toggled by an admin.

    A disabled module keeps its data and its installed code; it simply stops
    contributing menu items, handlers and permissions checks to the running bot.
    """

    name: ClassVar[str]
    title: ClassVar[str]
    version: ClassVar[str] = "0.1.0"
    description: ClassVar[str] = ""
    #: Names of modules that must be enabled before this one can be.
    dependencies: ClassVar[tuple[str, ...]] = ()

    # --- lifecycle -----------------------------------------------------------

    async def initialize(self, ctx: ModuleContext) -> None:  # noqa: B027
        """Set up anything the module needs at boot (subscribe to events, etc.)."""

    async def shutdown(self, ctx: ModuleContext) -> None:  # noqa: B027
        """Release resources when the process stops."""

    # --- registration hooks ---------------------------------------------------

    def register_handlers(self, dispatcher: Any) -> None:  # noqa: B027
        """Attach aiogram handlers/routers to the dispatcher."""

    def register_menu_items(self) -> list[MenuItem]:
        """Return the main-menu items this module contributes."""
        return []

    def register_permissions(self) -> list[Permission]:
        """Return the permissions this module defines."""
        return []

    def register_commands(self) -> list[CommandSpec]:
        """Return the bot commands this module exposes."""
        return []

    def get_settings_schema(self) -> dict[str, Any]:
        """JSON-Schema describing the module's per-module settings.

        Used to render the settings editor in the admin panel. Defaults to an
        empty object schema.
        """
        return {
            "type": "object",
            "title": self.title,
            "properties": {},
            "additionalProperties": False,
        }

    # --- helpers --------------------------------------------------------------

    @property
    def display_name(self) -> str:
        return self.title or self.name

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Module {self.name} v{self.version}>"
