"""Event system: domain events, event bus, transactional outbox, dedup."""

from app.core.events.base import DomainEvent, EventTypes
from app.core.events.bus import EventBus
from app.core.events.dedup import Deduplicator, InMemoryDeduplicator, RedisDeduplicator
from app.core.events.models import OutboxEvent

__all__ = [
    "DomainEvent",
    "EventTypes",
    "EventBus",
    "Deduplicator",
    "InMemoryDeduplicator",
    "RedisDeduplicator",
    "OutboxEvent",
]
