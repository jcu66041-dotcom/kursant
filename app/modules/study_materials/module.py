"""Study materials module (demo — demonstrates adding a new module)."""

from __future__ import annotations

from app.core.modules.base import BaseModule, CommandSpec, MenuItem
from app.core.permissions.registry import Permission


class StudyMaterialsModule(BaseModule):
    name = "study_materials"
    title = "Учебные материалы"
    version = "0.1.0"
    description = "Демонстрационный модуль: учебные материалы по группам"
    dependencies = ()

    def register_menu_items(self) -> list[MenuItem]:
        return [
            MenuItem(
                key="study_materials",
                title="📚 Учебные материалы",
                callback="study_materials:menu",
                module="study_materials",
                permission=None,
                order=70,
            )
        ]

    def register_commands(self) -> list[CommandSpec]:
        return [
            CommandSpec(command="materials", description="Учебные материалы"),
            CommandSpec(
                command="addmaterial", description="Добавить материал (админ)",
                permission="study_materials.manage",
            ),
        ]

    def register_permissions(self) -> list[Permission]:
        return [
            Permission(code="study_materials.view", title="Просмотр материалов", module="study_materials"),
            Permission(code="study_materials.manage", title="Управление материалами", module="study_materials"),
        ]

    def register_handlers(self, dispatcher) -> None:
        from app.modules.study_materials.handlers import router

        dispatcher.include_router(router)
