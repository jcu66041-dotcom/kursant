"""Event enumerations."""

from __future__ import annotations

from enum import StrEnum


class EventStatus(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class ParticipantStatus(StrEnum):
    REGISTERED = "registered"
    WAITLIST = "waitlist"
    CANCELLED = "cancelled"
    ATTENDED = "attended"


STATUS_LABELS: dict[str, str] = {
    EventStatus.DRAFT: "📝 Черновик",
    EventStatus.PUBLISHED: "🟢 Опубликовано",
    EventStatus.CANCELLED: "⛔ Отменено",
    EventStatus.COMPLETED: "✅ Завершено",
}

PARTICIPANT_LABELS: dict[str, str] = {
    ParticipantStatus.REGISTERED: "✅ Записан",
    ParticipantStatus.WAITLIST: "⏳ Лист ожидания",
    ParticipantStatus.CANCELLED: "❌ Отменено",
    ParticipantStatus.ATTENDED: "🎉 Посетил",
}
