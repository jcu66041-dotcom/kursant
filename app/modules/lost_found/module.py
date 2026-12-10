"""Lost & found module: бюро находок."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class LostFoundModule(BaseModule):
    name = "lost_found"
    title = "Бюро находок"
    version = "1.0.0"
    description = "Поиск и публикация потерянных вещей, модерация и безопасные обращения"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="lost_found",
                title="🔎 Бюро находок",
                callback="lost_found:menu",
                module="lost_found",
                permission=None,
                order=50,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="lost_found", description="Бюро находок"),
            CommandSpec(command="lost", description="Сообщить о потерянной вещи"),
            CommandSpec(command="found", description="Сообщить о найденной вещи"),
            CommandSpec(
                command="lfmoderate",
                description="Модерация объявлений",
                permission="lost_found.manage",
            ),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(
                code="lost_found.view", title="Просмотр объявлений", module="lost_found"
            ),
            Permission(
                code="lost_found.manage",
                title="Модерация бюро находок",
                module="lost_found",
            ),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.lost_found.handlers import router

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
                        "enum": ["new_item", "own", "moderation", "responses", "matches"],
                    },
                    "default": [
                        "new_item",
                        "own",
                        "moderation",
                        "responses",
                        "matches",
                    ],
                },
                "archive_after_days": {
                    "type": "integer",
                    "title": "Срок хранения объявления (дней)",
                    "minimum": 1,
                    "default": 60,
                },
                "match_window_days": {
                    "type": "integer",
                    "title": "Окно поиска совпадений (дней)",
                    "minimum": 1,
                    "default": 14,
                },
            },
            "additionalProperties": False,
        }
