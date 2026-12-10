"""Text formatting for the lost & found module."""

from __future__ import annotations

from app.modules.lost_found.enums import (
    CATEGORY_LABELS,
    STATUS_LABELS,
    TYPE_LABELS,
)
from app.modules.lost_found.models import LostFoundItem, LostFoundResponse


def format_date(value) -> str:
    return f"{value:%d.%m.%Y}"


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(category, category)


def item_summary(item: LostFoundItem) -> str:
    status = f" · {STATUS_LABELS.get(item.status, item.status)}"
    return (
        f"{TYPE_LABELS.get(item.item_type, item.item_type)} · {item.title}\n"
        f"{category_label(item.category)} · 📅 {format_date(item.event_date)}"
        f"{status}"
    )


def item_detail(item: LostFoundItem, *, show_private: bool = False) -> str:
    lines = [
        f"<b>{TYPE_LABELS.get(item.item_type, item.item_type)}: {item.title}</b>",
        f"Статус: {STATUS_LABELS.get(item.status, item.status)}",
        f"Категория: {category_label(item.category)}",
        f"📅 {format_date(item.event_date)}",
        f"📍 {item.location or '—'}",
        "",
        item.description or "Описание не указано.",
    ]
    if item.photo_file_id:
        lines.append("")
        lines.append("📷 К объявлению приложено фото.")
    if show_private:
        lines.append("")
        lines.append(
            f"Автор ID: {item.reporter_id or '—'} · "
            f"контакт: {item.contact or '—'} · "
            f"согласие: {'да' if item.contact_consent else 'нет'}"
        )
        if item.moderation_comment:
            lines.append(f"Комментарий модератора: {item.moderation_comment}")
    return "\n".join(lines)


def response_text(response: LostFoundResponse) -> str:
    sender = getattr(response, "sender", None)
    name = "Пользователь"
    if sender is not None:
        name = " ".join(
            part for part in (sender.first_name, sender.last_name) if part
        ) or sender.username or f"ID {sender.id}"
    mark = "" if response.is_read else "🆕 "
    return f"{mark}<b>{name}</b> · {format_date(response.created_at)}\n{response.message}"
