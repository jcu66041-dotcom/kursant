"""Helpers for scaffold modules.

The six functional modules (duties, schedule, ...) ship as *stubs* in this
foundation stage: they define their metadata, permissions, menu item, command
and a "coming soon" handler, proving the module system end-to-end without any
business logic yet. Each will grow its own services/repositories/models later.
"""

from __future__ import annotations

from typing import ClassVar

from aiogram import F, Router
from aiogram.types import CallbackQuery

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


def make_stub_router(module_name: str, title: str) -> Router:
    """A router answering the module's menu callback with a placeholder."""
    router = Router(name=f"stub:{module_name}")

    @router.callback_query(F.data == f"{module_name}:menu")
    async def _coming_soon(query: CallbackQuery) -> None:
        await query.answer(f"Раздел «{title}» появится в следующих этапах.", show_alert=True)

    return router


class StubModule(BaseModule):
    """Base for the not-yet-implemented functional modules."""

    name: ClassVar[str]
    title: ClassVar[str]
    emoji: ClassVar[str] = "📦"

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key=self.name,
                title=f"{self.emoji} {self.title}",
                callback=f"{self.name}:menu",
                module=self.name,
                permission=None,
                order=100,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [CommandSpec(command=self.name, description=self.title)]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(
                code=f"{self.name}.view",
                title=f"Просмотр: {self.title}",
                module=self.name,
            ),
            Permission(
                code=f"{self.name}.manage",
                title=f"Управление: {self.title}",
                module=self.name,
            ),
        ]

    def register_handlers(self, dispatcher) -> None:
        dispatcher.include_router(make_stub_router(self.name, self.title))
