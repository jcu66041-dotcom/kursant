"""Schedule module: расписание занятий."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class ScheduleModule(BaseModule):
    name = "schedule"
    title = "Расписание"
    version = "1.0.0"
    description = "Расписание занятий: лекции, практики, лабораторные, экзамены"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="schedule",
                title="📚 Расписание",
                callback="schedule:menu",
                module="schedule",
                permission=None,
                order=20,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="schedule", description="Расписание"),
            CommandSpec(command="newschedule", description="Создать занятие (админ)", permission="schedule.manage"),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="schedule.view", title="Просмотр расписания", module="schedule"),
            Permission(code="schedule.manage", title="Управление расписанием", module="schedule"),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.schedule.handlers import router

        dispatcher.include_router(router)

    def get_settings_schema(self) -> dict:
        return {
            "type": "object",
            "title": self.title,
            "properties": {},
            "additionalProperties": False,
        }
