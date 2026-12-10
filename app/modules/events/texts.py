"""Text formatting for the events module."""

from __future__ import annotations

from datetime import UTC

from app.core.config import settings
from app.modules.events.enums import PARTICIPANT_LABELS
from app.modules.events.models import Event, EventParticipant


def format_dt(value) -> str:
    """Format a naive UTC datetime in the organisation timezone."""
    local = (
        value.astimezone(settings.tz)
        if value.tzinfo
        else value.replace(tzinfo=UTC).astimezone(settings.tz)
    )
    return f"{local:%d.%m.%Y %H:%M}"


def event_summary(event: Event) -> str:
    return (
        f"🎯 {event.title}\n"
        f"📅 {format_dt(event.starts_at)}\n"
        f"📍 {event.location or '—'}"
    )


def event_detail(
    event: Event,
    *,
    participant: EventParticipant | None = None,
    show_status: bool = True,
) -> str:
    lines = [f"<b>🎯 {event.title}</b>"]
    if show_status:
        lines.append(f"Статус: {event.status_label}")
    lines.append(f"📅 {format_dt(event.starts_at)} — {format_dt(event.ends_at)}")
    lines.append(f"📍 {event.location or '—'}")
    if event.registration_deadline:
        lines.append(f"⏳ Регистрация до {format_dt(event.registration_deadline)}")
    if event.capacity is None:
        lines.append("👥 Количество мест: не ограничено")
    else:
        lines.append(
            f"👥 Мест: {event.capacity} · свободно: {event.free_places}"
            + (" · лист ожидания" if event.waitlist_enabled else "")
        )
    groups = ", ".join(g.name for g in event.groups) or "Все пользователи"
    lines.append(f"👥 Аудитория: {groups}")
    if participant is not None:
        lines.append(
            f"Ваш статус: {PARTICIPANT_LABELS.get(participant.status, participant.status)}"
        )
    if event.description:
        lines.append("")
        lines.append(event.description)
    if event.cancellation_reason:
        lines.append("")
        lines.append(f"⛔ Причина отмены: {event.cancellation_reason}")
    return "\n".join(lines)


def participants_text(event: Event, participants: list[EventParticipant]) -> str:
    lines = [f"👥 <b>Участники: {event.title}</b>", ""]
    if not participants:
        lines.append("Пока никто не записан.")
        return "\n".join(lines)
    for participant in participants:
        user = participant.user
        name = " ".join(
            part for part in (user.first_name, user.last_name) if part
        ) or user.username or f"ID {user.id}"
        lines.append(f"• {name} — {participant.status_label}")
    return "\n".join(lines)
