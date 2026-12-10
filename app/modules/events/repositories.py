"""Data-access layer for events and participant registrations."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import selectinload

from app.db.mixins import utcnow
from app.groups.models import GroupMember
from app.modules.events.enums import EventStatus, ParticipantStatus
from app.modules.events.models import Event, EventParticipant, event_groups


def _audience_subquery(user_id: int):
    """Event ids whose target groups include one of the user's groups."""
    user_groups = select(GroupMember.group_id).where(GroupMember.user_id == user_id)
    return select(event_groups.c.event_id).where(
        event_groups.c.group_id.in_(user_groups)
    )


class EventRepository:
    model = Event

    @staticmethod
    async def get(session: Any, event_id: int) -> Event | None:
        result = await session.execute(
            select(Event)
            .options(
                selectinload(Event.groups),
                selectinload(Event.participants),
            )
            .where(Event.id == event_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_published(
        session: Any,
        *,
        user_id: int | None = None,
        include_past: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[Event]:
        stmt = (
            select(Event)
            .options(
                selectinload(Event.groups),
                selectinload(Event.participants),
            )
            .where(Event.status == EventStatus.PUBLISHED.value)
            .order_by(Event.starts_at, Event.id)
            .offset(offset)
            .limit(limit)
        )
        if not include_past:
            stmt = stmt.where(Event.starts_at >= utcnow())
        if user_id is not None:
            stmt = stmt.where(
                or_(~Event.groups.any(), Event.id.in_(_audience_subquery(user_id)))
            )
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_all(
        session: Any,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> Sequence[Event]:
        stmt = (
            select(Event)
            .options(
                selectinload(Event.groups),
                selectinload(Event.participants),
            )
            .order_by(Event.starts_at.desc(), Event.id.desc())
            .offset(offset)
            .limit(limit)
        )
        if status:
            stmt = stmt.where(Event.status == status)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any, user_id: int, *, limit: int = 50
    ) -> Sequence[Event]:
        stmt = (
            select(Event)
            .options(
                selectinload(Event.groups),
                selectinload(Event.participants),
            )
            .join(EventParticipant, EventParticipant.event_id == Event.id)
            .where(
                EventParticipant.user_id == user_id,
                EventParticipant.status.in_(
                    (
                        ParticipantStatus.REGISTERED.value,
                        ParticipantStatus.WAITLIST.value,
                        ParticipantStatus.ATTENDED.value,
                    )
                ),
            )
            .order_by(Event.starts_at.desc(), Event.id.desc())
            .distinct()
            .limit(limit)
        )
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def count_confirmed(session: Any, event_id: int) -> int:
        result = await session.execute(
            select(func.count(EventParticipant.id)).where(
                EventParticipant.event_id == event_id,
                EventParticipant.status.in_(
                    (
                        ParticipantStatus.REGISTERED.value,
                        ParticipantStatus.ATTENDED.value,
                    )
                ),
            )
        )
        return int(result.scalar_one() or 0)


class EventParticipantRepository:
    model = EventParticipant

    @staticmethod
    async def get(session: Any, participant_id: int) -> EventParticipant | None:
        result = await session.execute(
            select(EventParticipant)
            .options(selectinload(EventParticipant.user))
            .where(EventParticipant.id == participant_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def get_for_user(
        session: Any, event_id: int, user_id: int
    ) -> EventParticipant | None:
        result = await session.execute(
            select(EventParticipant).where(
                EventParticipant.event_id == event_id,
                EventParticipant.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_event(
        session: Any,
        event_id: int,
        *,
        statuses: tuple[str, ...] | None = None,
    ) -> Sequence[EventParticipant]:
        stmt = (
            select(EventParticipant)
            .options(selectinload(EventParticipant.user))
            .where(EventParticipant.event_id == event_id)
            .order_by(
                EventParticipant.waitlist_position,
                EventParticipant.registered_at,
                EventParticipant.id,
            )
        )
        if statuses:
            stmt = stmt.where(EventParticipant.status.in_(statuses))
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def next_waitlist_position(session: Any, event_id: int) -> int:
        result = await session.execute(
            select(func.max(EventParticipant.waitlist_position)).where(
                EventParticipant.event_id == event_id,
                EventParticipant.status == ParticipantStatus.WAITLIST.value,
            )
        )
        return int(result.scalar_one_or_none() or 0) + 1

    @staticmethod
    async def first_waitlisted(session: Any, event_id: int) -> EventParticipant | None:
        result = await session.execute(
            select(EventParticipant)
            .where(
                EventParticipant.event_id == event_id,
                EventParticipant.status == ParticipantStatus.WAITLIST.value,
            )
            .order_by(
                EventParticipant.waitlist_position,
                EventParticipant.registered_at,
                EventParticipant.id,
            )
            .limit(1)
        )
        return result.scalar_one_or_none()
