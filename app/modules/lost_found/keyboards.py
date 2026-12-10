"""Keyboards for the lost & found module."""

from __future__ import annotations

from aiogram.types import InlineKeyboardMarkup

from app.modules.lost_found.enums import CATEGORY_LABELS
from app.shared.keyboards import grid


def user_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("📋 Объявления", "lost_found:browse"),
            ("🔎 Найдено", "lost_found:browse:found"),
            ("🆘 Потеряно", "lost_found:browse:lost"),
            ("📄 Мои объявления", "lost_found:my"),
            ("➕ Сообщить о находке", "lost_found:create:found"),
            ("🆘 Сообщить о потере", "lost_found:create:lost"),
            ("◀️ Назад", "lost_found:menu"),
        ],
        columns=2,
    )


def admin_menu_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("⏳ На модерации", "lost_found:admin:pending"),
            ("📋 Все объявления", "lost_found:admin:all"),
            ("◀️ Назад", "lost_found:menu"),
        ],
        columns=1,
    )


def type_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("🔎 Я нашёл вещь", "lost_found:create:found"),
            ("🆘 Я потерял вещь", "lost_found:create:lost"),
            ("◀️ Назад", "lost_found:menu"),
        ],
        columns=1,
    )


def category_keyboard(prefix: str = "lost_found:fsm:category") -> InlineKeyboardMarkup:
    buttons = [(label, f"{prefix}:{code}") for code, label in CATEGORY_LABELS.items()]
    buttons.append(("❌ Отмена", "lost_found:fsm:cancel"))
    return grid(buttons, columns=1)


def photo_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("⏭ Без фото", "lost_found:fsm:skip_photo"),
            ("❌ Отмена", "lost_found:fsm:cancel"),
        ],
        columns=1,
    )


def consent_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("✅ Разрешаю показать контакт", "lost_found:fsm:consent:yes"),
            ("🔒 Только через бота", "lost_found:fsm:consent:no"),
            ("❌ Отмена", "lost_found:fsm:cancel"),
        ],
        columns=1,
    )


def confirm_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("✅ Отправить на проверку", "lost_found:fsm:submit"),
            ("❌ Отмена", "lost_found:fsm:cancel"),
        ],
        columns=1,
    )


def browse_keyboard() -> InlineKeyboardMarkup:
    return grid(
        [
            ("🔎 Найдено", "lost_found:browse:found"),
            ("🆘 Потеряно", "lost_found:browse:lost"),
            ("📋 Все", "lost_found:browse"),
            ("◀️ Назад", "lost_found:menu"),
        ],
        columns=2,
    )


def item_keyboard(item, *, is_moderator: bool = False) -> InlineKeyboardMarkup:
    buttons: list[tuple[str, str]] = []
    if item.can_respond:
        buttons.append(("💬 Откликнуться", f"lost_found:respond:{item.id}"))
    if is_moderator:
        buttons.append(("🛠 Модерация", f"lost_found:admin:item:{item.id}"))
    buttons.append(("◀️ К списку", "lost_found:browse"))
    return grid(buttons, columns=1)


def item_picker_keyboard(items, prefix: str, back: str = "lost_found:my") -> InlineKeyboardMarkup:
    buttons = [
        (f"{item.type_label} {item.title} [{item.status_label}]", f"{prefix}:{item.id}")
        for item in items
    ]
    buttons.append(("◀️ Назад", back))
    return grid(buttons, columns=1)


def moderation_keyboard(item) -> InlineKeyboardMarkup:
    buttons: list[tuple[str, str]] = []
    from app.modules.lost_found.enums import LostFoundStatus

    if item.status == LostFoundStatus.PENDING.value:
        buttons.append(("✅ Одобрить", f"lost_found:admin:approve:{item.id}"))
        buttons.append(("⛔ Отклонить", f"lost_found:admin:reject:{item.id}"))
    if item.status in {
        LostFoundStatus.PUBLISHED.value,
        LostFoundStatus.MATCHED.value,
    }:
        buttons.append(("🤝 Совпадение", f"lost_found:admin:matched:{item.id}"))
        buttons.append(("✅ Возвращено", f"lost_found:admin:returned:{item.id}"))
        buttons.append(("🔒 Закрыть", f"lost_found:admin:close:{item.id}"))
        buttons.append(("🙈 Скрыть", f"lost_found:admin:hide:{item.id}"))
    buttons.append(("✏️ Редактировать", f"lost_found:admin:edit:{item.id}"))
    buttons.append(("🕓 История", f"lost_found:admin:history:{item.id}"))
    buttons.append(("💬 Обращения", f"lost_found:admin:responses:{item.id}"))
    buttons.append(("◀️ Назад", "lost_found:admin:pending"))
    return grid(buttons, columns=1)
