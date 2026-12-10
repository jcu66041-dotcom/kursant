"""Duties module: наряды и дежурства."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class DutiesModule(BaseModule):
    name = "duties"
    title = "Мои наряды"
    version = "1.0.0"
    description = "Создание нарядов, назначение курсантов и напоминания"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="duties",
                title="📋 Мои наряды",
                callback="duties:menu",
                module="duties",
                permission=None,
                order=10,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="duties", description="Мои наряды"),
            CommandSpec(command="newduty", description="Создать наряд (админ)", permission="duty.manage"),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="duty.view", title="Просмотр нарядов", module="duties"),
            Permission(code="duty.manage", title="Управление нарядами", module="duties"),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.duties.handlers import router

        dispatcher.include_router(router)

    def get_settings_schema(self) -> dict:
        return {
            "type": "object",
            "title": self.title,
            "properties": {
                "reminder_offsets_minutes": {
                    "type": "array",
                    "title": "Интервалы напоминаний (минут)",
                    "items": {"type": "integer", "minimum": 1},
                    "default": [1440, 60],
                }
            },
            "additionalProperties": False,
        }
