"""Tests for the module system: discovery, enablement, dependencies, menu."""

from app.core.exceptions import ModuleNotFoundError
from app.core.modules.base import BaseModule, MenuItem
from app.core.modules.registry import ModuleRegistry, module_registry

EXPECTED_MODULES = {"duties", "schedule", "schedule_changes", "canteen", "lost_found", "events"}


def test_discovery_finds_all_modules():
    assert EXPECTED_MODULES <= module_registry.installed_names()


async def test_sync_and_enablement(seeded):
    enabled = await module_registry.get_enabled_names(seeded)
    assert EXPECTED_MODULES <= enabled

    # Disable one module; data is not deleted, it just disappears from enabled.
    await module_registry.set_enabled(seeded, "duties", False)
    await seeded.commit()
    enabled = await module_registry.get_enabled_names(seeded)
    assert "duties" not in enabled
    assert "schedule" in enabled

    await module_registry.set_enabled(seeded, "duties", True)
    await seeded.commit()
    assert "duties" in await module_registry.get_enabled_names(seeded)


async def test_menu_built_from_enabled_modules(seeded):
    items = module_registry.build_menu({"duties", "schedule"}, set(), is_superadmin=False)
    titles = {i.title for i in items}
    assert "📋 Мои наряды" in titles
    assert "📚 Расписание" in titles
    # Disabled modules are absent.
    assert not any(i.module == "canteen" for i in items)


def test_dependency_resolution():
    registry = ModuleRegistry()

    class A(BaseModule):
        name = "a"
        title = "A"

    class B(BaseModule):
        name = "b"
        title = "B"
        dependencies = ("a",)

    class C(BaseModule):
        name = "c"
        title = "C"
        dependencies = ("b",)

    for mod in (A(), B(), C()):
        registry.register(mod)

    assert registry._resolve_dependencies({"a", "b", "c"}) == {"a", "b", "c"}
    # C requires B which is disabled -> only A resolves.
    assert registry._resolve_dependencies({"a", "c"}) == {"a"}


def test_menu_permission_filtering():
    registry = ModuleRegistry()

    class Secret(BaseModule):
        name = "secret"
        title = "Secret"

        def register_menu_items(self):
            return [MenuItem(key="s", title="Secret item", callback="secret:menu",
                             module="secret", permission="secret.view")]

    registry.register(Secret())

    assert len(registry.build_menu({"secret"}, {"secret.view"}, False)) == 1
    assert len(registry.build_menu({"secret"}, set(), False)) == 0
    assert len(registry.build_menu({"secret"}, set(), True)) == 1  # superadmin


def test_get_unknown_module_raises():
    try:
        module_registry.get("does_not_exist")
    except ModuleNotFoundError:
        pass
    else:
        raise AssertionError("expected ModuleNotFoundError")
