"""Tests for the dynamic main menu."""

from app.bot.menu import build_main_menu
from app.users.services import UserService


async def test_main_menu_contains_modules_and_core_items(seeded):
    service = UserService()
    user, _ = await service.register_or_update(
        seeded, telegram_id=1, username=None, first_name="A", last_name=None
    )

    markup = await build_main_menu(seeded, user)
    buttons = [button for row in markup.inline_keyboard for button in row]
    texts = {button.text for button in buttons}

    assert "📋 Мои наряды" in texts
    assert "📚 Расписание" in texts
    assert "🔔 Изменения расписания" in texts
    assert "🍽 Столовая" in texts
    assert "🔎 Бюро находок" in texts
    assert "🎯 Мероприятия" in texts
    assert "📚 Учебные материалы" in texts
    assert "👤 Мой профиль" in texts
    assert "⚙️ Настройки" in texts
    assert len(buttons) == 12  # schedule: 4 items + 6 other modules + 2 core


async def test_main_menu_hides_disabled_modules(seeded):
    from app.core.modules.registry import module_registry

    service = UserService()
    user, _ = await service.register_or_update(
        seeded, telegram_id=2, username=None, first_name="B", last_name=None
    )
    await module_registry.set_enabled(seeded, "canteen", False)
    await seeded.commit()

    markup = await build_main_menu(seeded, user)
    texts = {b.text for row in markup.inline_keyboard for b in row}
    assert "🍽 Столовая" not in texts
    assert "📋 Мои наряды" in texts
