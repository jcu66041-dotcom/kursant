"""Text formatting for the schedule_changes module."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.config import settings
from app.modules.schedule_changes.models import CHANGE_TYPE_LABELS, ScheduleChange


def format_dt(dt) -> str:
    """Format a naive UTC datetime in the organisation timezone."""
    local = dt.astimezone(settings.tz) if dt.tzinfo else dt.replace(tzinfo=UTC).astimezone(settings.tz)
    return f"{local:%d.%m.%Y %H:%M}"


def change_summary(change: ScheduleChange) -> str:
    """One-line summary of a schedule change."""
    urgent = "🚨 " if change.is_urgent else ""
    return (
        f"{urgent}<b>{change.type_label}</b> — {change.title}\n"
        f"🕐 {format_dt(change.starts_at) if change.starts_at else '—'}\n"
        f"📅 Статус: {'Опубликовано' if change.is_published else 'Черновик'}\n"
        f"👥 Групп: {len(change.groups)}"
    )


def change_detail(change: ScheduleChange) -> str:
    """Detailed view of a schedule change."""
    groups = ", ".join(g.name for g in change.groups) or "—"
    original = change.original_lesson
    original_info = ""
    if original:
        original_info = (
            f"\n📚 Исходное занятие: {original.title}\n"
            f"🕐 Было: {format_dt(original.starts_at)} — {format_dt(original.ends_at)}\n"
            f"📍 Было: {original.location or '—'}\n"
            f"👨‍🏫 Было: {original.teacher or '—'}"
        )
    lines = [
        f"<b>{change.type_label}</b> — {change.title}",
        f"Тип: {change.change_type}",
        f"Описание: {change.description or '—'}",
        f"🕐 Начало: {format_dt(change.starts_at) if change.starts_at else '—'}",
        f"🕐 Окончание: {format_dt(change.ends_at) if change.ends_at else '—'}",
        f"📍 Аудитория: {change.location or '—'}",
        f"👨‍🏫 Преподаватель: {change.teacher or '—'}",
        f"📚 Предмет: {change.subject or '—'}",
        f"👥 Группы: {groups}",
        f"📅 Статус: {'Опубликовано' if change.is_published else 'Черновик'}",
        f"🚨 Срочное: {'Да' if change.is_urgent else 'Нет'}",
    ]
    if change.comment:
        lines.append(f"💬 Комментарий: {change.comment}")
    if original_info:
        lines.append(original_info)
    lines.append(f"Создано: {format_dt(change.created_at)}")
    if change.is_published and change.published_at:
        lines.append(f"Опубликовано: {format_dt(change.published_at)}")
    return "\n".join(lines)


def change_notification_text(change: ScheduleChange, old_info: str = "", new_info: str = "") -> str:
    """Text for a notification about a schedule change."""
    urgent_prefix = "🚨 <b>СРОЧНОЕ ИЗМЕНЕНИЕ</b>\n\n" if change.is_urgent else ""
    lines = [
        f"{urgent_prefix}<b>{change.type_label}</b> — {change.title}",
        f"Тип: {change.change_type}",
        f"📅 Дата: {format_dt(change.starts_at) if change.starts_at else '—'}",
    ]
    if old_info:
        lines.append(f"➖ Было: {old_info}")
    if new_info:
        lines.append(f"➕ Стало: {new_info}")
    if change.comment:
        lines.append(f"💬 Комментарий администратора: {change.comment}")
    lines.append(f"👥 Затронутые группы: {', '.join(g.name for g in change.groups) or '—'}")
    return "\n".join(lines)


def history_entry_text(entry) -> str:
    """Format a single history entry."""
    author = entry.author.full_name if entry.author else "Неизвестно"
    old = entry.old_value or "—"
    new = entry.new_value or "—"
    return (
        f"• {entry.field_name}: {old} → {new}\n"
        f"  Автор: {author}, {entry.created_at:%d.%m.%Y %H:%M}"
    )
