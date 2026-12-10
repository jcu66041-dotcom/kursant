"""Text formatting for the canteen module."""

from __future__ import annotations

from app.modules.canteen.enums import MEAL_TYPE_LABELS, MEAL_TYPE_ORDER
from app.modules.canteen.models import DailyMenu


def format_date(value) -> str:
    return f"{value:%d.%m.%Y}"


def meal_title(meal_type: str) -> str:
    return MEAL_TYPE_LABELS.get(meal_type, meal_type)


def menu_summary(menu: DailyMenu) -> str:
    status = "🟢 опубликовано" if menu.is_published else "⚪ черновик"
    return f"🍽 {format_date(menu.menu_date)} — {menu.title or 'Меню'} ({status})"


def menu_text(menu: DailyMenu, *, show_status: bool = True) -> str:
    lines = [f"🍽 <b>{menu.title or 'Меню столовой'}</b>", f"📅 {format_date(menu.menu_date)}"]
    if show_status and not menu.is_published:
        lines.append("⚪ <i>Черновик — пользователям не видно.</i>")
    if menu.description:
        lines.append("")
        lines.append(menu.description)

    for meal_type in sorted(
        {i.meal_type for i in menu.items},
        key=lambda m: MEAL_TYPE_ORDER.get(m, 99),
    ):
        lines.append("")
        lines.append(f"<b>{meal_title(meal_type)}</b>")
        for item in menu.get_items_by_meal(meal_type):
            row = f"• {item.title}"
            if item.description:
                row += f" — {item.description}"
            if item.calories:
                row += f" ({item.calories} ккал)"
            if item.allergens:
                row += f" ⚠️ {item.allergens}"
            if item.photo_file_id:
                row += " 📷"
            lines.append(row)

    if not menu.items:
        lines.append("")
        lines.append("Меню ещё не заполнено.")

    if menu.change_note:
        lines.append("")
        lines.append(f"📝 <b>Изменения меню:</b> {menu.change_note}")
    if menu.urgent_announcement:
        lines.append("")
        lines.append(f"📣 <b>Срочно:</b> {menu.urgent_announcement}")
    return "\n".join(lines)


def empty_menu_text(day_label: str) -> str:
    return f"На {day_label} меню пока не опубликовано. 🍽"
