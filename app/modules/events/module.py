"""Events module: мероприятия."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class EventsModule(BaseModule):
    name = "events"
    title = "Мероприятия"
    version = "1.0.0"
    description = "Афиша мероприятий, регистрация, лист ожидания и напоминания"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="events",
                title="🎯 Мероприятия",
                callback="events:menu",
                module="events",
                permission=None,
                order=60,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="events", description="Мероприятия"),
            CommandSpec(
                command="newevent",
                description="Создать мероприятие (админ)",
                permission="events.manage",
            ),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="events.view", title="Просмотр мероприятий", module="events"),
            Permission(
                code="events.manage", title="Управление мероприятиями", module="events"
            ),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.events.handlers import router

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
                        "enum": [
                            "publish",
                            "changes",
                            "cancel",
                            "registration",
                            "reminders",
                        ],
                    },
                    "default": [
                        "publish",
                        "changes",
                        "cancel",
                        "registration",
                        "reminders",
                    ],
                },
                "reminder_offsets_minutes": {
                    "type": "array",
                    "title": "Интервалы напоминаний (минут)",
                    "items": {"type": "integer", "minimum": 1},
                    "default": [1440, 60],
                },
            },
            "additionalProperties": False,
        }
