"""Domain event value objects and canonical event types."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.db.mixins import utcnow


class EventTypes:
    """Canonical event type strings.

    Functional modules publish additional types; these are the ones the core
    and the upcoming modules are expected to use. The versioned payload keeps
    subscribers forward/backward compatible.
    """

    DUTY_CREATED = "duty.created"
    DUTY_UPDATED = "duty.updated"
    SCHEDULE_PUBLISHED = "schedule.published"
    SCHEDULE_LESSON_CHANGED = "schedule.lesson_changed"
    CANTEEN_MENU_UPDATED = "canteen.menu_updated"
    LOST_FOUND_ITEM_CREATED = "lost_found.item_created"
    EVENT_CREATED = "event.created"


class DomainEvent(BaseModel):
    """An immutable domain event published on the :class:`EventBus`.

    ``event_id`` doubles as the idempotency key: subscribers must ignore an
    event whose id they have already processed.
    """

    model_config = ConfigDict(extra="allow", frozen=True)

    type: str
    event_id: str = Field(default_factory=lambda: uuid4().hex)
    version: int = 1
    created_at: datetime = Field(default_factory=utcnow)
    payload: dict[str, Any] = Field(default_factory=dict)
    aggregate_type: str | None = None
    aggregate_id: str | None = None

    def with_payload(self, **updates: Any) -> DomainEvent:
        """Return a copy with merged payload fields (convenience for modules)."""
        return self.model_copy(update={"payload": {**self.payload, **updates}})
