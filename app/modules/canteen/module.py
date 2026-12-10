"""Canteen module: столовая и меню."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class CanteenModule(BaseModule):
    name = "canteen"
    title = "Столовая"
    version = "1.0.0"
    description = "Меню столовой: завтрак, обед, ужин, уведомления об обновлениях"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="canteen",
                title="🍽 Столовая",
                callback="canteen:menu",
                module="canteen",
                permission=None,
                order=40,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="canteen", description="Меню столовой"),
            CommandSpec(
                command="newmenu",
                description="Создать меню (админ)",
                permission="canteen.manage",
            ),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="canteen.view", title="Просмотр меню", module="canteen"),
            Permission(code="canteen.manage", title="Управление меню", module="canteen"),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.canteen.handlers import router

        dispatcher.include_router(router)

    def get_settings_schema(self) -> dict:
        return {
            "type": "object",
            "title": self.title,
            "properties": {
                "notifications_enabled": {
                    "type": "boolean",
                    "title": "Отправлять уведомления",
                    "default": True,
                },
                "notify_categories": {
                    "type": "array",
                    "title": "Категории уведомлений",
                    "items": {
                        "type": "string",
                        "enum": ["publish", "update", "urgent", "delete"],
                    },
                    "default": ["publish", "update", "urgent", "delete"],
                },
                "canteen_hours": {
                    "type": "string",
                    "title": "График работы столовой",
                    "default": "Пн–Пт 08:00–18:00",
                },
            },
            "additionalProperties": False,
        }
