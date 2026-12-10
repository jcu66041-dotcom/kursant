"""Keyboards for the canteen module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    """Main user menu for the canteen module."""
    buttons = [
        ("📅 Меню на сегодня", "canteen:today"),
        ("📆 Меню на завтра", "canteen:tomorrow"),
        ("🗓 Выбрать дату", "canteen:date"),
        ("◀️ Назад", "canteen:menu"),
    ]
    return grid(buttons, columns=2)


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    """Admin menu for the canteen module."""
    buttons = [
        ("➕ Создать меню", "canteen:admin:create"),
        ("📋 Все меню", "canteen:admin:all"),
        ("📅 На сегодня", "canteen:admin:today"),
        ("🔔 Опубликовать", "canteen:admin:publish"),
        ("🗓 Опубликовать на дни", "canteen:admin:publish_range"),
        ("✏️ Редактировать", "canteen:admin:edit"),
        ("📣 Срочное объявление", "canteen:admin:urgent"),
        ("🗑 Убрать из показа", "canteen:admin:unpublish"),
        ("◀️ Назад", "canteen:menu"),
    ]
    return grid(buttons, columns=2)


def meal_type_keyboard() -> InlineKeyboardMarkup:
    """Keyboard to select meal type when adding a dish."""
    from app.modules.canteen.enums import MEAL_TYPE_LABELS

    buttons = [
        (label, f"canteen:fsm:meal:{code}")
        for code, label in MEAL_TYPE_LABELS.items()
    ]
    buttons.append(("✅ Готово", "canteen:fsm:dishes_done"))
    buttons.append(("❌ Отмена", "canteen:fsm:cancel"))
    return grid(buttons, columns=1)


def more_dishes_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("➕ Добавить блюдо", "canteen:fsm:add_dish"),
            ("✅ Готово", "canteen:fsm:dishes_done"),
            ("❌ Отмена", "canteen:fsm:cancel"),
        ],
        columns=1,
    )


def publish_choice_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("🔔 Опубликовать сейчас", "canteen:fsm:publish_yes"),
            ("💾 Сохранить черновиком", "canteen:fsm:publish_no"),
            ("❌ Отмена", "canteen:fsm:cancel"),
        ],
        columns=1,
    )


def confirm_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return grid(
        [
            ("✅ Подтвердить", f"{prefix}:yes"),
            ("❌ Отмена", f"{prefix}:no"),
        ],
        columns=2,
    )


def menu_picker_keyboard(menus, prefix: str) -> InlineKeyboardMarkup:
    buttons = [
        (f"{m.menu_date:%d.%m.%Y} — {m.title or 'Меню'}", f"{prefix}:{m.id}")
        for m in menus
    ]
    buttons.append(("◀️ Назад", "canteen:admin:menu"))
    return grid(buttons, columns=1)


def groups_keyboard(groups, selected: set[int], prefix: str) -> InlineKeyboardMarkup:
    buttons = [
        (
            f"{'✅' if g.id in selected else '⬜'} {g.name}",
            f"{prefix}:{g.id}",
        )
        for g in groups
    ]
    buttons.append(("✔️ Готово", "canteen:fsm:groups_done"))
    buttons.append(("❌ Отмена", "canteen:fsm:cancel"))
    return grid(buttons, columns=2)
