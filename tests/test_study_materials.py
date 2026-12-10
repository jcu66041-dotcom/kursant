"""Tests for the demo study_materials module: registration and extensibility."""

from sqlalchemy import select

from app.core.events.models import OutboxEvent
from app.core.modules.registry import module_registry
from app.core.notifications.models import NotificationBatch
from app.core.permissions.registry import permission_registry
from app.groups.models import GroupMember
from app.groups.services import GroupService
from app.modules.study_materials.repositories import StudyMaterialRepository
from app.modules.study_materials.services import study_material_service
from app.users.services import UserService

user_service = UserService()
group_service = GroupService()


async def _user(seeded, tg_id: int, name: str = "A"):
    user, _ = await user_service.register_or_update(
        seeded, telegram_id=tg_id, username=None, first_name=name, last_name=None
    )
    return user


async def _group(seeded, name: str):
    return await group_service.create_group(seeded, name=name)


def test_module_is_discovered_and_registered():
    assert "study_materials" in module_registry.installed_names()
    module = module_registry.get("study_materials")
    assert module.title == "Учебные материалы"
    # It exposes menu, permissions and commands without touching the core.
    assert any(i.callback == "study_materials:menu" for i in module.register_menu_items())
    codes = {p.code for p in module.register_permissions()}
    assert codes == {"study_materials.view", "study_materials.manage"}
    assert "study_materials.view" in permission_registry


async def test_enable_and_disable(seeded):
    assert "study_materials" in await module_registry.get_enabled_names(seeded)

    await module_registry.set_enabled(seeded, "study_materials", False)
    await seeded.commit()
    assert "study_materials" not in await module_registry.get_enabled_names(seeded)

    await module_registry.set_enabled(seeded, "study_materials", True)
    await seeded.commit()
    assert "study_materials" in await module_registry.get_enabled_names(seeded)


async def test_group_scoped_visibility(seeded):
    group = await _group(seeded, "211")
    member = await _user(seeded, 501, "Иван")
    outsider = await _user(seeded, 502, "Пётр")
    seeded.add(GroupMember(group_id=group.id, user_id=member.id))
    await seeded.flush()

    material = await study_material_service.create_material(
        seeded, title="Лекция 1", description="Конспект", content="...",
        group_id=group.id, created_by=member.id,
    )
    assert material.id is not None

    visible_to_member = await StudyMaterialRepository.list_visible_for_user(seeded, member.id)
    visible_to_outsider = await StudyMaterialRepository.list_visible_for_user(seeded, outsider.id)
    assert any(m.id == material.id for m in visible_to_member)
    assert not any(m.id == material.id for m in visible_to_outsider)


async def test_event_and_notification_emitted(seeded):
    group = await _group(seeded, "212")
    admin = await _user(seeded, 503, "Админ")

    await study_material_service.create_material(
        seeded, title="Методичка", description="", content="",
        group_id=group.id, created_by=admin.id,
    )

    # Domain event published to the outbox.
    events = (await seeded.execute(select(OutboxEvent))).scalars().all()
    assert any(e.event_type == "study_materials.material_created" for e in events)

    # A group notification batch was staged for the shared NotificationService.
    batches = (await seeded.execute(select(NotificationBatch))).scalars().all()
    assert any(b.target_type == "groups" for b in batches)


async def test_public_material_visible_to_everyone(seeded):
    admin = await _user(seeded, 504)
    outsider = await _user(seeded, 505)
    material = await study_material_service.create_material(
        seeded, title="Публичный файл", description="", content="",
        group_id=None, created_by=admin.id,
    )
    visible = await StudyMaterialRepository.list_visible_for_user(seeded, outsider.id)
    assert any(m.id == material.id for m in visible)
