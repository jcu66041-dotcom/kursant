"""Text formatting for the schedule module."""

from __future__ import annotations

from datetime import UTC

from app.core.config import settings
from app.modules.schedule.models import Schedule


def format_dt(dt) -> str:
    """Format a naive UTC datetime in the organisation timezone."""
    local = dt.astimezone(settings.tz) if dt.tzinfo else dt.replace(tzinfo=UTC).astimezone(settings.tz)
    return f"{local:%d.%m.%Y %H:%M}"


def schedule_summary(schedule: Schedule) -> str:
    """One-line summary of a schedule entry."""
    return (
        f"{schedule.type_label} • {schedule.title}\n"
        f"🕐 {format_dt(schedule.starts_at)} — {format_dt(schedule.ends_at)}\n"
        f"📍 {schedule.location or '—'} | 👨‍🏫 {schedule.teacher or '—'}"
    )


def schedule_detail(schedule: Schedule) -> str:
    """Detailed view of a schedule entry."""
    groups = ", ".join(g.name for g in schedule.groups) or "—"
    lines = [
        f"<b>{schedule.type_label}</b> — {schedule.title}",
        f"Предмет: {schedule.subject or '—'}",
        f"🕐 {format_dt(schedule.starts_at)} — {format_dt(schedule.ends_at)}",
        f"📍 {schedule.location or '—'}",
        f"👨‍🏫 Преподаватель: {schedule.teacher or '—'}",
        f"👥 Группы: {groups}",
    ]
    if schedule.note:
        lines.append(f"📝 {schedule.note}")
    if schedule.is_cancelled:
        lines.append("⛔ <b>Занятие отменено.</b>")
    return "\n".join(lines)
