"""Human-readable formatting for duties (organization timezone)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from app.core.config import settings

if TYPE_CHECKING:  # pragma: no cover
    from app.modules.duties.models import Duty


def format_dt(dt: datetime) -> str:
    """Format a (naive UTC) datetime in the organization timezone."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(settings.tz).strftime("%d.%m.%Y %H:%M")


def duty_summary(duty: Duty) -> str:
    """One-line duty description for lists."""
    return (
        f"<b>{duty.title}</b>\n"
        f"🕐 {format_dt(duty.starts_at)} — {format_dt(duty.ends_at)}\n"
        f"📍 {duty.location or '—'}"
    )


def duty_detail(duty: Duty) -> str:
    """Full duty description for a detail view."""
    assignees = ", ".join(a.user.full_name for a in duty.assignments) or "—"
    responsible = duty.responsible.full_name if duty.responsible else "—"
    groups = ", ".join(g.name for g in duty.groups) or "—"
    status = {
        "scheduled": "🟢 запланирован",
        "cancelled": "⛔ отменён",
        "completed": "✅ завершён",
    }.get(duty.status, duty.status)
    return (
        f"📋 <b>{duty.title}</b>\n"
        f"Статус: {status}\n"
        f"🕐 Начало: {format_dt(duty.starts_at)}\n"
        f"🕐 Окончание: {format_dt(duty.ends_at)}\n"
        f"📍 Место: {duty.location or '—'}\n"
        f"👥 Группы: {groups}\n"
        f"👤 Ответственный: {responsible}\n"
        f"👷 Назначены: {assignees}\n"
        + (f"📝 Инструкции:\n{duty.description}\n" if duty.description else "")
    )


def humanize_offset(offset_minutes: int) -> str:
    """Turn a reminder offset into a Russian label (1440 → «24 часа»)."""
    if offset_minutes >= 1440 and offset_minutes % 1440 == 0:
        return f"{offset_minutes // 1440} ч."
    if offset_minutes >= 60 and offset_minutes % 60 == 0:
        return f"{offset_minutes // 60} ч."
    return f"{offset_minutes} мин."
