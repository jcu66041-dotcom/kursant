"""Lost & found enumerations and state transitions."""

from __future__ import annotations

from enum import StrEnum


class LostFoundType(StrEnum):
    LOST = "lost"
    FOUND = "found"


class LostFoundStatus(StrEnum):
    PENDING = "pending"
    PUBLISHED = "published"
    MATCHED = "matched"
    RETURNED = "returned"
    CLOSED = "closed"
    REJECTED = "rejected"


class LostFoundCategory(StrEnum):
    DOCUMENTS = "documents"
    ELECTRONICS = "electronics"
    CLOTHING = "clothing"
    KEYS = "keys"
    ACCESSORIES = "accessories"
    BAGS = "bags"
    OTHER = "other"


TYPE_LABELS: dict[str, str] = {
    LostFoundType.LOST: "🆘 Потеряно",
    LostFoundType.FOUND: "🔎 Найдено",
}

STATUS_LABELS: dict[str, str] = {
    LostFoundStatus.PENDING: "⏳ На проверке",
    LostFoundStatus.PUBLISHED: "🟢 Опубликовано",
    LostFoundStatus.MATCHED: "🤝 Найдено совпадение",
    LostFoundStatus.RETURNED: "✅ Возвращено владельцу",
    LostFoundStatus.CLOSED: "🔒 Закрыто",
    LostFoundStatus.REJECTED: "⛔ Отклонено",
}

CATEGORY_LABELS: dict[str, str] = {
    LostFoundCategory.DOCUMENTS: "📄 Документы",
    LostFoundCategory.ELECTRONICS: "📱 Электроника",
    LostFoundCategory.CLOTHING: "👕 Одежда",
    LostFoundCategory.KEYS: "🔑 Ключи",
    LostFoundCategory.ACCESSORIES: "🕶 Аксессуары",
    LostFoundCategory.BAGS: "🎒 Сумки и рюкзаки",
    LostFoundCategory.OTHER: "📦 Другое",
}

#: Allowed moderation status transitions.
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    LostFoundStatus.PENDING: {LostFoundStatus.PUBLISHED, LostFoundStatus.REJECTED},
    LostFoundStatus.PUBLISHED: {
        LostFoundStatus.MATCHED,
        LostFoundStatus.RETURNED,
        LostFoundStatus.CLOSED,
        LostFoundStatus.REJECTED,
    },
    LostFoundStatus.MATCHED: {LostFoundStatus.RETURNED, LostFoundStatus.CLOSED},
    LostFoundStatus.RETURNED: {LostFoundStatus.CLOSED},
    LostFoundStatus.CLOSED: set(),
    LostFoundStatus.REJECTED: set(),
}
