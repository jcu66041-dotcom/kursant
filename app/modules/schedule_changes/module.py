"""Schedule changes module: изменения расписания."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class ScheduleChangesModule(BaseModule):
    name = "schedule_changes"
    title = "Изменения расписания"
    version = "1.0.0"
    description = "Отмена, перенос, замена преподавателя/аудитории, внеплановые занятия"
    dependencies = ("schedule",)

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="schedule_changes",
                title="🔔 Изменения расписания",
                callback="schedule_changes:menu",
                module="schedule_changes",
                permission=None,
                order=30,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="schedule_changes", description="Изменения расписания"),
            CommandSpec(command="schedule_change", description="Создать изменение (админ)", permission="schedule_changes.manage"),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="schedule_changes.view", title="Просмотр изменений", module="schedule_changes"),
            Permission(code="schedule_changes.manage", title="Управление изменениями", module="schedule_changes"),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.schedule_changes.handlers import router

        dispatcher.include_router(router)

    def get_settings_schema(self) -> dict:
        return {
            "type": "object",
            "title": self.title,
            "properties": {},
            "additionalProperties": False,
        }
