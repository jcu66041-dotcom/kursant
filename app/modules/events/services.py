"""Event business logic: create/publish/update/cancel, registration, waitlist.

Registration capacity and access rules are enforced here, independent of the
Telegram interface. Notifications go through the shared NotificationService and
domain events through the transactional outbox.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, select

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.core.modules.settings import (
    get_module_setting,
    notification_category_enabled,
    notifications_enabled,
)
from app.db.enums import NotificationTargetType
from app.db.mixins import utcnow
from app.groups.models import GroupMember
from app.modules.events.enums import EventStatus, ParticipantStatus
from app.modules.events.models import (
    Event,
    EventParticipant,
    event_groups,
)
from app.modules.events.repositories import (
    EventParticipantRepository,
    EventRepository,
)

logger = get_logger(__name__)


class EventsService:
    """Application service for the events module."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = (
            notifications if notifications is not None else _notification_service
        )
        self.repo = EventRepository
        self.participants = EventParticipantRepository

    # ------------------------------------------------------------------ create/edit

    async def create_event(
        self,
        session: Any,
        *,
        title: str,
        description: str,
        starts_at: datetime,
        ends_at: datetime,
        location: str,
        group_ids: list[int],
        created_by: int | None,
        registration_deadline: datetime | None = None,
        capacity: int | None = None,
        waitlist_enabled: bool = True,
        image_file_id: str | None = None,
        status: str = EventStatus.DRAFT.value,
    ) -> Event:
        self._validate_times(starts_at, ends_at, registration_deadline)
        self._validate_capacity(capacity)
        if status not in {
            EventStatus.DRAFT.value,
            EventStatus.PUBLISHED.value,
        }:
            raise ValidationError("Мероприятие можно создать только черновиком или опубликованным.")
        group_ids = self._dedupe(group_ids)

        event = Event(
            title=title.strip(),
            description=description.strip(),
            starts_at=starts_at,
            ends_at=ends_at,
            location=location.strip(),
            image_file_id=image_file_id,
            status=status,
            registration_deadline=registration_deadline,
            capacity=capacity,
            waitlist_enabled=waitlist_enabled,
            created_by=created_by,
            published_by=created_by if status == EventStatus.PUBLISHED.value else None,
            published_at=utcnow() if status == EventStatus.PUBLISHED.value else None,
        )
        session.add(event)
        await session.flush()
        await self._set_groups(session, event, group_ids)

        await self._emit(session, "events.event_created", event, group_ids=group_ids)
        if status == EventStatus.PUBLISHED.value:
            await self._emit(session, "events.event_published", event, group_ids=group_ids)
            await self._notify_audience(
                session,
                event,
                type="events.event_published",
                title=f"🎯 {event.title}",
                body=self._event_body(event),
                category="publish",
                group_ids=group_ids,
                dedup_key=f"events:published:{event.id}",
            )
        await record_audit(
            session,
            action="events.event_created",
            user_id=created_by,
            entity_type="event",
            entity_id=event.id,
            details={"title": event.title, "status": status, "groups": group_ids},
        )
        await session.commit()
        await session.refresh(event)
        return event

    async def update_event(
        self,
        session: Any,
        event: Event,
        *,
        title: str,
        description: str,
        starts_at: datetime,
        ends_at: datetime,
        location: str,
        group_ids: list[int],
        actor_id: int | None,
        registration_deadline: datetime | None = None,
        capacity: int | None = None,
        waitlist_enabled: bool = True,
        image_file_id: str | None = None,
    ) -> Event:
        if event.status in {
            EventStatus.CANCELLED.value,
            EventStatus.COMPLETED.value,
        }:
            raise ValidationError("Нельзя редактировать отменённое или завершённое мероприятие.")
        self._validate_times(starts_at, ends_at, registration_deadline)
        self._validate_capacity(capacity)
        group_ids = self._dedupe(group_ids)

        time_changed = event.starts_at != starts_at or event.ends_at != ends_at
        place_changed = event.location != location.strip()
        title_changed = event.title != title.strip()

        event.title = title.strip()
        event.description = description.strip()
        event.starts_at = starts_at
        event.ends_at = ends_at
        event.location = location.strip()
        event.registration_deadline = registration_deadline
        event.capacity = capacity
        event.waitlist_enabled = waitlist_enabled
        if image_file_id is not None:
            event.image_file_id = image_file_id
        await self._set_groups(session, event, group_ids)

        await self._emit(
            session,
            "events.event_updated",
            event,
            group_ids=group_ids,
            time_changed=time_changed,
            place_changed=place_changed,
            title_changed=title_changed,
        )
        if event.status == EventStatus.PUBLISHED.value:
            changes: list[str] = []
            if title_changed:
                changes.append("название")
            if time_changed:
                changes.append("время")
            if place_changed:
                changes.append("место")
            body = self._event_body(event)
            if changes:
                body = "Изменено: " + ", ".join(changes) + "\n\n" + body
            await self._notify_audience(
                session,
                event,
                type="events.event_updated",
                title="✏️ Мероприятие изменено",
                body=body,
                category="changes",
                group_ids=group_ids,
                dedup_key=f"events:updated:{event.id}:{utcnow():%Y%m%d%H%M%S}",
            )
        await record_audit(
            session,
            action="events.event_updated",
            user_id=actor_id,
            entity_type="event",
            entity_id=event.id,
            details={
                "time_changed": time_changed,
                "place_changed": place_changed,
                "groups": group_ids,
            },
        )
        await session.commit()
        await session.refresh(event)
        await self.schedule_reminders(session, event)
        return event

    async def publish_event(
        self, session: Any, event: Event, *, actor_id: int | None
    ) -> Event:
        if event.status != EventStatus.DRAFT.value:
            raise ValidationError("Опубликовать можно только черновик.")
        self._validate_times(event.starts_at, event.ends_at, event.registration_deadline)
        event.status = EventStatus.PUBLISHED.value
        event.published_at = utcnow()
        event.published_by = actor_id
        group_ids = await self._group_ids(session, event.id)

        await self._emit(session, "events.event_published", event, group_ids=group_ids)
        await self._notify_audience(
            session,
            event,
            type="events.event_published",
            title=f"🎯 {event.title}",
            body=self._event_body(event),
            category="publish",
            group_ids=group_ids,
            dedup_key=f"events:published:{event.id}",
        )
        await record_audit(
            session,
            action="events.event_published",
            user_id=actor_id,
            entity_type="event",
            entity_id=event.id,
            details={"title": event.title, "groups": group_ids},
        )
        await session.commit()
        await session.refresh(event)
        await self.schedule_reminders(session, event)
        return event

    async def cancel_event(
        self,
        session: Any,
        event: Event,
        *,
        actor_id: int | None,
        reason: str = "",
    ) -> Event:
        if event.status in {
            EventStatus.CANCELLED.value,
            EventStatus.COMPLETED.value,
        }:
            raise ValidationError("Мероприятие уже отменено или завершено.")
        event.status = EventStatus.CANCELLED.value
        event.cancelled_at = utcnow()
        event.cancellation_reason = reason.strip() or None
        group_ids = await self._group_ids(session, event.id)

        await self._emit(session, "events.event_cancelled", event, group_ids=group_ids, reason=reason)
        body = f"«{event.title}»\n📅 {self._format_dt(event.starts_at)}"
        if reason:
            body += f"\nПричина: {reason}"
        await self._notify_audience(
            session,
            event,
            type="events.event_cancelled",
            title="⛔ Мероприятие отменено",
            body=body,
            category="cancel",
            group_ids=group_ids,
            priority=10,
            dedup_key=f"events:cancelled:{event.id}",
        )
        for participant in await self.participants.list_for_event(
            session,
            event.id,
            statuses=(ParticipantStatus.REGISTERED.value, ParticipantStatus.WAITLIST.value),
        ):
            await self._notify_user(
                session,
                participant.user_id,
                type="events.event_cancelled",
                title="⛔ Мероприятие отменено",
                body=body,
                payload={"event_id": event.id},
                category="cancel",
                priority=10,
                dedup_key=f"events:cancelled:{event.id}:{participant.user_id}",
            )
        await record_audit(
            session,
            action="events.event_cancelled",
            user_id=actor_id,
            entity_type="event",
            entity_id=event.id,
            details={"reason": reason},
        )
        await session.commit()
        await session.refresh(event)
        return event

    async def complete_event(
        self, session: Any, event: Event, *, actor_id: int | None
    ) -> Event:
        if event.status != EventStatus.PUBLISHED.value:
            raise ValidationError("Завершить можно только опубликованное мероприятие.")
        event.status = EventStatus.COMPLETED.value
        event.completed_at = utcnow()
        await self._emit(session, "events.event_completed", event)
        await record_audit(
            session,
            action="events.event_completed",
            user_id=actor_id,
            entity_type="event",
            entity_id=event.id,
        )
        await session.commit()
        await session.refresh(event)
        return event

    # ---------------------------------------------------------------- registration

    async def register(
        self, session: Any, event: Event, *, user_id: int
    ) -> EventParticipant:
        if not event.is_registration_open:
            raise ValidationError("Регистрация на мероприятие закрыта.")
        if not await self._user_in_audience(session, event, user_id):
            raise ValidationError("Мероприятие недоступно для вашей группы.")

        existing = await self.participants.get_for_user(session, event.id, user_id)
        if existing is not None and existing.status in {
            ParticipantStatus.REGISTERED.value,
            ParticipantStatus.WAITLIST.value,
            ParticipantStatus.ATTENDED.value,
        }:
            raise ValidationError("Вы уже записаны на мероприятие.")

        confirmed = await self.repo.count_confirmed(session, event.id)
        waitlisted = False
        if event.capacity is not None and confirmed >= event.capacity:
            if not event.waitlist_enabled:
                raise ValidationError("Свободных мест нет.")
            waitlisted = True

        if existing is None:
            participant = EventParticipant(
                event_id=event.id,
                user_id=user_id,
                status=(
                    ParticipantStatus.WAITLIST.value
                    if waitlisted
                    else ParticipantStatus.REGISTERED.value
                ),
                waitlist_position=(
                    await self.participants.next_waitlist_position(session, event.id)
                    if waitlisted
                    else None
                ),
                registered_at=utcnow(),
            )
            session.add(participant)
        else:
            # Re-registration after a cancellation reuses the row (unique key).
            participant = existing
            participant.status = (
                ParticipantStatus.WAITLIST.value
                if waitlisted
                else ParticipantStatus.REGISTERED.value
            )
            participant.waitlist_position = (
                await self.participants.next_waitlist_position(session, event.id)
                if waitlisted
                else None
            )
            participant.registered_at = utcnow()
            participant.cancelled_at = None

        await session.flush()
        await self._emit(
            session,
            "events.participant_registered",
            event,
            participant_id=participant.id,
            user_id=user_id,
            waitlisted=waitlisted,
        )
        body = f"«{event.title}»\n📅 {self._format_dt(event.starts_at)}\n📍 {event.location or '—'}"
        if waitlisted:
            await self._notify_user(
                session,
                user_id,
                type="events.participant_waitlisted",
                title="⏳ Вы в листе ожидания",
                body=body + "\n\nМы сообщим, если появится свободное место.",
                payload={"event_id": event.id},
                category="registration",
                dedup_key=f"events:waitlist:{event.id}:{user_id}",
            )
        else:
            await self._notify_user(
                session,
                user_id,
                type="events.participant_registered",
                title="✅ Вы записаны на мероприятие",
                body=body,
                payload={"event_id": event.id},
                category="registration",
                dedup_key=f"events:registered:{event.id}:{user_id}",
            )
        await record_audit(
            session,
            action="events.participant_registered",
            user_id=user_id,
            entity_type="event",
            entity_id=event.id,
            details={"waitlisted": waitlisted},
        )
        await session.commit()
        await session.refresh(participant)
        if not waitlisted:
            await self.schedule_reminders(session, event, user_id=user_id)
        return participant

    async def cancel_registration(
        self, session: Any, event: Event, *, user_id: int
    ) -> EventParticipant:
        participant = await self.participants.get_for_user(session, event.id, user_id)
        if participant is None or participant.status not in {
            ParticipantStatus.REGISTERED.value,
            ParticipantStatus.WAITLIST.value,
        }:
            raise ValidationError("Вы не записаны на это мероприятие.")

        was_registered = participant.status == ParticipantStatus.REGISTERED.value
        participant.status = ParticipantStatus.CANCELLED.value
        participant.cancelled_at = utcnow()
        participant.waitlist_position = None
        await session.flush()

        await self._emit(
            session,
            "events.participant_cancelled",
            event,
            participant_id=participant.id,
            user_id=user_id,
        )
        await self._notify_user(
            session,
            user_id,
            type="events.participant_cancelled",
            title="❌ Запись отменена",
            body=f"Вы отменили запись на «{event.title}».",
            payload={"event_id": event.id},
            category="registration",
        )
        if was_registered:
            promoted = await self._promote_waitlist(session, event)
            promoted_user_id = promoted.user_id if promoted is not None else None
            if promoted is not None:
                await self._notify_user(
                    session,
                    promoted.user_id,
                    type="events.waitlist_promoted",
                    title="🎉 Свободное место!",
                    body=(
                        f"Вы приглашены на «{event.title}».\n"
                        f"📅 {self._format_dt(event.starts_at)}\n📍 {event.location or '—'}"
                    ),
                    payload={"event_id": event.id},
                    category="registration",
                    dedup_key=f"events:promoted:{event.id}:{promoted.user_id}",
                )
        else:
            promoted_user_id = None
        await record_audit(
            session,
            action="events.participant_cancelled",
            user_id=user_id,
            entity_type="event",
            entity_id=event.id,
        )
        await session.commit()
        await session.refresh(participant)
        if promoted_user_id is not None:
            await self.schedule_reminders(session, event, user_id=promoted_user_id)
        return participant

    async def _promote_waitlist(
        self, session: Any, event: Event
    ) -> EventParticipant | None:
        if event.capacity is None:
            return None
        confirmed = await self.repo.count_confirmed(session, event.id)
        if confirmed >= event.capacity:
            return None
        participant = await self.participants.first_waitlisted(session, event.id)
        if participant is None:
            return None
        participant.status = ParticipantStatus.REGISTERED.value
        participant.waitlist_position = None
        participant.registered_at = utcnow()
        await session.flush()
        await self._emit(
            session,
            "events.participant_promoted",
            event,
            participant_id=participant.id,
            user_id=participant.user_id,
        )
        return participant

    # ------------------------------------------------------------------ reminders

    async def schedule_reminders(
        self, session: Any, event: Event, *, user_id: int | None = None
    ) -> int:
        """Enqueue personal reminders for registered participants."""
        if event.status != EventStatus.PUBLISHED.value:
            return 0
        offsets = await get_module_setting(
            session, "events", "reminder_offsets_minutes", [1440, 60]
        )
        if not isinstance(offsets, (list, tuple)):
            offsets = [1440, 60]
        offsets = sorted({int(x) for x in offsets if int(x) > 0})
        now = utcnow()

        if user_id is not None:
            user_ids = [user_id]
        else:
            rows = await self.participants.list_for_event(
                session, event.id, statuses=(ParticipantStatus.REGISTERED.value,)
            )
            user_ids = [p.user_id for p in rows]
        sent = 0
        for uid in user_ids:
            for offset in offsets:
                send_at = event.starts_at - timedelta(minutes=offset)
                if send_at <= now:
                    continue
                result = await self._notify_user(
                    session,
                    uid,
                    type="events.event_reminder",
                    title="⏰ Скоро мероприятие",
                    body=(
                        f"«{event.title}» начнётся {self._format_dt(event.starts_at)}.\n"
                        f"📍 {event.location or '—'}"
                    ),
                    payload={"event_id": event.id},
                    category="reminders",
                    scheduled_for=send_at,
                    dedup_key=(
                        f"events:reminder:{event.id}:{uid}:{offset}:"
                        f"{event.starts_at.isoformat()}"
                    ),
                )
                if result is not None:
                    sent += 1
        await session.commit()
        return sent

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _validate_times(
        starts_at: datetime,
        ends_at: datetime,
        registration_deadline: datetime | None,
    ) -> None:
        if starts_at >= ends_at:
            raise ValidationError("Время окончания должно быть позже начала.")
        if registration_deadline is not None and registration_deadline > starts_at:
            raise ValidationError("Срок регистрации не может быть позже начала мероприятия.")

    @staticmethod
    def _validate_capacity(capacity: int | None) -> None:
        if capacity is not None and capacity <= 0:
            raise ValidationError("Количество участников должно быть положительным.")

    @staticmethod
    def _dedupe(ids: list[int]) -> list[int]:
        return list(dict.fromkeys(int(i) for i in ids))

    @staticmethod
    def _format_dt(value: datetime) -> str:
        return f"{value:%d.%m.%Y %H:%M}"

    @staticmethod
    def _event_body(event: Event) -> str:
        parts = [
            f"📅 {event.starts_at:%d.%m.%Y %H:%M} — {event.ends_at:%H:%M}",
            f"📍 {event.location or '—'}",
        ]
        if event.registration_deadline:
            parts.append(f"⏳ Регистрация до {event.registration_deadline:%d.%m.%Y %H:%M}")
        if event.capacity is not None:
            parts.append(f"👥 Мест: {event.capacity}")
        if event.description:
            parts.append("")
            parts.append(event.description)
        return "\n".join(parts)

    async def _group_ids(self, session: Any, event_id: int) -> set[int]:
        result = await session.execute(
            select(event_groups.c.group_id).where(event_groups.c.event_id == event_id)
        )
        return {row[0] for row in result.all()}

    async def _set_groups(
        self, session: Any, event: Event, group_ids: list[int]
    ) -> None:
        await session.execute(
            delete(event_groups).where(event_groups.c.event_id == event.id)
        )
        if group_ids:
            await session.execute(
                event_groups.insert().values(
                    [{"event_id": event.id, "group_id": gid} for gid in group_ids]
                )
            )
        await session.flush()

    async def _user_in_audience(
        self, session: Any, event: Event, user_id: int
    ) -> bool:
        group_ids = await self._group_ids(session, event.id)
        if not group_ids:
            return True
        result = await session.execute(
            select(GroupMember.id).where(
                GroupMember.user_id == user_id,
                GroupMember.group_id.in_(group_ids),
            )
        )
        return result.first() is not None

    async def is_visible_to_user(
        self, session: Any, event: Event, user_id: int
    ) -> bool:
        """Published events are public if they have no target groups."""
        if event.status not in {
            EventStatus.PUBLISHED.value,
            EventStatus.COMPLETED.value,
        }:
            return False
        return await self._user_in_audience(session, event, user_id)

    async def _emit(
        self,
        session: Any,
        event_type: str,
        event: Event,
        *,
        group_ids: list[int] | set[int] | None = None,
        **extra: Any,
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="event",
                aggregate_id=str(event.id),
                payload={
                    "event_id": event.id,
                    "title": event.title,
                    "status": event.status,
                    "starts_at": event.starts_at.isoformat(),
                    "location": event.location,
                    "group_ids": sorted(group_ids or []),
                    **extra,
                },
            ),
            session=session,
        )

    async def _notify_audience(
        self,
        session: Any,
        event: Event,
        *,
        type: str,
        title: str,
        body: str,
        category: str,
        group_ids: list[int] | set[int] | None = None,
        priority: int = 0,
        dedup_key: str | None = None,
    ) -> None:
        if not await notifications_enabled(session, "events"):
            return
        if not await notification_category_enabled(session, "events", category):
            return
        target_ids = sorted({int(g) for g in (group_ids or [])})
        if target_ids:
            target_type = NotificationTargetType.GROUPS.value
        else:
            target_type = NotificationTargetType.ALL.value
        await self.notifications.enqueue_batch(
            session,
            type=type,
            title=title,
            body=body,
            target_type=target_type,
            target_ids=target_ids,
            priority=priority,
            dedup_key=dedup_key,
        )

    async def _notify_user(
        self,
        session: Any,
        user_id: int,
        *,
        type: str,
        title: str,
        body: str,
        payload: dict[str, Any] | None = None,
        category: str | None = None,
        priority: int = 0,
        scheduled_for: Any | None = None,
        dedup_key: str | None = None,
    ) -> Any:
        if not await notifications_enabled(session, "events"):
            return None
        if category and not await notification_category_enabled(
            session, "events", category
        ):
            return None
        return await self.notifications.enqueue(
            session,
            recipient_id=user_id,
            type=type,
            title=title,
            body=body,
            payload=payload or {},
            priority=priority,
            scheduled_for=scheduled_for,
            dedup_key=dedup_key,
        )


#: Process-wide service singleton.
events_service = EventsService()
