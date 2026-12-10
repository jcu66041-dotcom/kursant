"""Lost & found business logic: announcements, moderation, matching, responses.

All outbound messages are enqueued through the shared NotificationService; all
domain events go through the transactional outbox. Personal contacts are never
put into public listing text and are shared only with explicit consent.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sqlalchemy import select

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.core.logging import get_logger
from app.core.modules.settings import (
    notification_category_enabled,
    notifications_enabled,
    setting_int,
)
from app.db.enums import NotificationTargetType
from app.db.mixins import utcnow
from app.modules.lost_found.enums import (
    ALLOWED_TRANSITIONS,
    CATEGORY_LABELS,
    LostFoundCategory,
    LostFoundStatus,
    LostFoundType,
)
from app.modules.lost_found.models import LostFoundItem, LostFoundResponse
from app.modules.lost_found.repositories import (
    LostFoundRepository,
    LostFoundResponseRepository,
)

logger = get_logger(__name__)


class LostFoundService:
    """Application service for the lost & found module."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = (
            notifications if notifications is not None else _notification_service
        )
        self.repo = LostFoundRepository
        self.responses = LostFoundResponseRepository

    # ---------------------------------------------------------------- create/edit

    async def create_item(
        self,
        session: Any,
        *,
        item_type: str,
        title: str,
        description: str,
        category: str,
        event_date: date,
        location: str,
        reporter_id: int | None,
        photo_file_id: str | None = None,
        contact: str | None = None,
        contact_consent: bool = False,
    ) -> LostFoundItem:
        self._validate_type(item_type)
        self._validate_category(category)
        title = title.strip()
        if not title:
            raise ValidationError("Название вещи не может быть пустым.")
        if event_date > date.today():
            raise ValidationError("Дата события не может быть в будущем.")

        item = LostFoundItem(
            item_type=item_type,
            status=LostFoundStatus.PENDING.value,
            title=title,
            description=description.strip(),
            category=category,
            photo_file_id=photo_file_id,
            event_date=event_date,
            location=location.strip(),
            reporter_id=reporter_id,
            contact=(contact or "").strip() or None,
            contact_consent=bool(contact_consent and contact),
        )
        session.add(item)
        await session.flush()

        await self._emit(session, "lost_found.item_created", item)
        await record_audit(
            session,
            action="lost_found.item_created",
            user_id=reporter_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={
                "type": item_type,
                "title": title,
                "category": category,
                "status": item.status,
            },
        )
        await session.commit()
        await session.refresh(item)
        return item

    async def update_item(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        title: str,
        description: str,
        category: str,
        event_date: date,
        location: str,
        actor_id: int | None,
    ) -> LostFoundItem:
        self._validate_category(category)
        if item.status in {
            LostFoundStatus.CLOSED.value,
            LostFoundStatus.REJECTED.value,
        }:
            raise ValidationError("Нельзя редактировать закрытое объявление.")
        item.title = title.strip()
        item.description = description.strip()
        item.category = category
        item.event_date = event_date
        item.location = location.strip()
        await self._emit(session, "lost_found.item_updated", item)
        await record_audit(
            session,
            action="lost_found.item_updated",
            user_id=actor_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={"title": item.title, "category": category},
        )
        await session.commit()
        await session.refresh(item)
        return item

    # ---------------------------------------------------------------- moderation

    async def approve_item(
        self, session: Any, item: LostFoundItem, *, moderator_id: int | None
    ) -> LostFoundItem:
        """Approve a pending announcement and publish it."""
        self._require_transition(item, LostFoundStatus.PUBLISHED)
        item.status = LostFoundStatus.PUBLISHED.value
        item.published_at = utcnow()
        item.moderated_by = moderator_id
        item.moderated_at = utcnow()
        item.moderation_comment = None

        await self._emit(session, "lost_found.item_published", item)
        await self._notify_published(session, item)
        await record_audit(
            session,
            action="lost_found.item_published",
            user_id=moderator_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={"title": item.title, "type": item.item_type},
        )
        await session.commit()
        await session.refresh(item)
        await self.notify_matches(session, item)
        return item

    async def reject_item(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        moderator_id: int | None,
        reason: str = "",
    ) -> LostFoundItem:
        if item.status not in {
            LostFoundStatus.PENDING.value,
            LostFoundStatus.PUBLISHED.value,
        }:
            raise ValidationError("Это объявление нельзя отклонить.")
        item.status = LostFoundStatus.REJECTED.value
        item.moderation_comment = reason.strip() or None
        item.moderated_by = moderator_id
        item.moderated_at = utcnow()

        await self._emit(session, "lost_found.item_rejected", item, reason=reason)
        await self._notify_user(
            session,
            item.reporter_id,
            type="lost_found.item_rejected",
            title="⛔ Объявление отклонено",
            body=(
                f"«{item.title}»\n"
                + (f"Причина: {reason}" if reason else "Объявление не прошло модерацию.")
            ),
            payload={"item_id": item.id},
            category="moderation",
        )
        await record_audit(
            session,
            action="lost_found.item_rejected",
            user_id=moderator_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={"reason": reason},
        )
        await session.commit()
        await session.refresh(item)
        return item

    async def hide_item(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        moderator_id: int | None,
        reason: str = "",
    ) -> LostFoundItem:
        """Hide inappropriate content by closing the announcement."""
        return await self._transition(
            session,
            item,
            LostFoundStatus.CLOSED,
            moderator_id=moderator_id,
            reason=reason or "Скрыто модератором.",
        )

    async def mark_matched(
        self, session: Any, item: LostFoundItem, *, moderator_id: int | None
    ) -> LostFoundItem:
        item.matched_at = utcnow()
        return await self._transition(
            session, item, LostFoundStatus.MATCHED, moderator_id=moderator_id
        )

    async def mark_returned(
        self, session: Any, item: LostFoundItem, *, moderator_id: int | None
    ) -> LostFoundItem:
        item.returned_at = utcnow()
        return await self._transition(
            session, item, LostFoundStatus.RETURNED, moderator_id=moderator_id
        )

    async def close_item(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        moderator_id: int | None,
        reason: str = "",
    ) -> LostFoundItem:
        item.closed_at = utcnow()
        return await self._transition(
            session, item, LostFoundStatus.CLOSED, moderator_id=moderator_id, reason=reason
        )

    async def _transition(
        self,
        session: Any,
        item: LostFoundItem,
        target: LostFoundStatus,
        *,
        moderator_id: int | None,
        reason: str = "",
    ) -> LostFoundItem:
        self._require_transition(item, target)
        item.status = target.value
        item.moderated_by = moderator_id
        item.moderated_at = utcnow()
        if reason:
            item.moderation_comment = reason.strip()
        if target is LostFoundStatus.CLOSED and item.closed_at is None:
            item.closed_at = utcnow()

        event_type = {
            LostFoundStatus.MATCHED: "lost_found.item_matched",
            LostFoundStatus.RETURNED: "lost_found.item_returned",
            LostFoundStatus.CLOSED: "lost_found.item_closed",
        }.get(target, "lost_found.item_status_changed")
        await self._emit(session, event_type, item, reason=reason)
        await record_audit(
            session,
            action=event_type,
            user_id=moderator_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={"status": target.value, "reason": reason},
        )
        await session.commit()
        await session.refresh(item)
        if target is LostFoundStatus.RETURNED:
            await self._notify_returned(session, item)
        return item

    # ------------------------------------------------------------------ responses

    async def respond(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        sender_id: int,
        message: str,
        sender_name: str = "",
        sender_username: str | None = None,
    ) -> LostFoundResponse:
        """Send a secure response to the announcement's author via the bot."""
        if not item.can_respond:
            raise ValidationError("На это объявление нельзя отправить обращение.")
        message = message.strip()
        if not message:
            raise ValidationError("Сообщение не может быть пустым.")
        if len(message) > 2000:
            raise ValidationError("Сообщение слишком длинное (максимум 2000 символов).")
        if item.reporter_id == sender_id:
            raise ValidationError("Нельзя отвечать на собственное объявление.")

        response = LostFoundResponse(
            item_id=item.id,
            sender_id=sender_id,
            message=message,
            is_read=False,
            created_at=utcnow(),
        )
        session.add(response)
        await session.flush()

        who = sender_name or "Пользователь"
        if sender_username:
            who += f" (@{sender_username})"
        body = f"«{item.title}»\n\n{who} написал(а):\n{message}\n\nОтветьте через бота."
        if item.contact_consent and item.contact:
            body += f"\n\n📞 Контакт автора: {item.contact}"
        await self._notify_user(
            session,
            item.reporter_id,
            type="lost_found.item_response",
            title="💬 Новое обращение по объявлению",
            body=body,
            payload={"item_id": item.id, "response_id": response.id},
            category="responses",
        )
        if item.contact_consent and item.contact:
            await self._notify_user(
                session,
                sender_id,
                type="lost_found.contact_shared",
                title="📞 Контакт автора объявления",
                body=f"По объявлению «{item.title}» автор разрешил поделиться контактом: {item.contact}",
                payload={"item_id": item.id},
                category="responses",
            )
        else:
            await self._notify_user(
                session,
                sender_id,
                type="lost_found.response_delivered",
                title="✅ Обращение отправлено",
                body=(
                    f"Ваше сообщение по объявлению «{item.title}» доставлено автору. "
                    "Он свяжется с вами через бота."
                ),
                payload={"item_id": item.id},
                category="responses",
            )

        await self._emit(
            session, "lost_found.item_responded", item, response_id=response.id
        )
        await record_audit(
            session,
            action="lost_found.item_responded",
            user_id=sender_id,
            entity_type="lost_found_item",
            entity_id=item.id,
            details={"response_id": response.id},
        )
        await session.commit()
        await session.refresh(response)
        return response

    async def get_item_responses(
        self,
        session: Any,
        item: LostFoundItem,
        *,
        user_id: int,
        is_moderator: bool = False,
        mark_read: bool = False,
    ) -> list[LostFoundResponse]:
        """Return responses, enforcing that only the author/moderator can read them."""
        if not is_moderator and item.reporter_id != user_id:
            raise PermissionDeniedError()
        responses = list(await self.responses.list_for_item(session, item.id))
        if mark_read and is_moderator:
            for response in responses:
                response.is_read = True
            await session.commit()
        return responses

    # ------------------------------------------------------------------- matching

    async def find_matches(
        self, session: Any, item: LostFoundItem
    ) -> list[LostFoundItem]:
        """Find published announcements of the opposite type that may match."""
        window = await setting_int(session, "lost_found", "match_window_days", 14)
        opposite = (
            LostFoundType.FOUND.value
            if item.item_type == LostFoundType.LOST.value
            else LostFoundType.LOST.value
        )
        return list(
            await self.repo.list_candidates_for_match(
                session,
                category=item.category,
                date_from=item.event_date - timedelta(days=window),
                date_to=item.event_date + timedelta(days=window),
                opposite_type=opposite,
                exclude_id=item.id,
            )
        )

    async def notify_matches(
        self, session: Any, item: LostFoundItem
    ) -> list[LostFoundItem]:
        """Notify both sides about possible lost/found matches (idempotent)."""
        matches = await self.find_matches(session, item)
        for match in matches:
            key = f"lost_found:match:{min(item.id, match.id)}:{max(item.id, match.id)}"
            if item.reporter_id is not None:
                await self._notify_user(
                    session,
                    item.reporter_id,
                    type="lost_found.match_suggested",
                    title="🤝 Возможное совпадение",
                    body=(
                        f"Ваше объявление «{item.title}» может быть связано с "
                        f"«{match.title}» ({match.event_date:%d.%m.%Y}, "
                        f"{match.location or 'место не указано'})."
                    ),
                    payload={"item_id": item.id, "match_id": match.id},
                    category="matches",
                    dedup_key=f"{key}:{item.reporter_id}",
                )
            if match.reporter_id is not None:
                await self._notify_user(
                    session,
                    match.reporter_id,
                    type="lost_found.match_suggested",
                    title="🤝 Возможное совпадение",
                    body=(
                        f"Ваше объявление «{match.title}» может быть связано с "
                        f"«{item.title}» ({item.event_date:%d.%m.%Y}, "
                        f"{item.location or 'место не указано'})."
                    ),
                    payload={"item_id": match.id, "match_id": item.id},
                    category="matches",
                    dedup_key=f"{key}:{match.reporter_id}",
                )
        return matches

    # ---------------------------------------------------------------- archiving

    async def archive_expired(self, session: Any, *, now: Any | None = None) -> int:
        """Archive announcements older than the configured retention period."""
        days = await setting_int(session, "lost_found", "archive_after_days", 60)
        days = max(1, days)
        now = now or utcnow()
        expired = await self.repo.list_expired(
            session, created_before=now - timedelta(days=days)
        )
        for item in expired:
            item.archived_at = now
            await self._emit(session, "lost_found.item_archived", item)
        await session.commit()
        return len(expired)

    async def history(self, session: Any, item_id: int, *, limit: int = 100) -> list:
        """Return the moderation/action history of an announcement."""
        from app.core.audit import AuditLog

        result = await session.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "lost_found_item",
                AuditLog.entity_id == str(item_id),
            )
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit)
        )
        return list(result.scalars().all())

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _validate_type(item_type: str) -> None:
        if item_type not in {t.value for t in LostFoundType}:
            raise ValidationError("Неизвестный тип объявления.")

    @staticmethod
    def _validate_category(category: str) -> None:
        if category not in {c.value for c in LostFoundCategory}:
            raise ValidationError("Неизвестная категория.")

    @staticmethod
    def _require_transition(item: LostFoundItem, target: LostFoundStatus) -> None:
        allowed = ALLOWED_TRANSITIONS.get(item.status, set())
        if target not in allowed:
            raise ValidationError(
                f"Недопустимый переход статуса: {item.status} → {target.value}."
            )

    async def _emit(
        self, session: Any, event_type: str, item: LostFoundItem, **extra: Any
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="lost_found_item",
                aggregate_id=str(item.id),
                payload={
                    "item_id": item.id,
                    "item_type": item.item_type,
                    "status": item.status,
                    "title": item.title,
                    "category": item.category,
                    **extra,
                },
            ),
            session=session,
        )

    async def _notify_published(self, session: Any, item: LostFoundItem) -> None:
        label = CATEGORY_LABELS.get(item.category, item.category)
        await self._notify_all(
            session,
            type="lost_found.item_published",
            title=f"{item.type_label}: {item.title}",
            body=(
                f"{label}\n"
                f"📅 {item.event_date:%d.%m.%Y}\n"
                f"📍 {item.location or '—'}\n\n"
                f"{item.description}"
            ).strip(),
            payload={"item_id": item.id},
            category="new_item",
            dedup_key=f"lost_found:published:{item.id}",
        )
        if item.reporter_id is not None:
            await self._notify_user(
                session,
                item.reporter_id,
                type="lost_found.item_published",
                title="✅ Ваше объявление опубликовано",
                body=f"«{item.title}» теперь видно всем пользователям.",
                payload={"item_id": item.id},
                category="own",
                dedup_key=f"lost_found:own-published:{item.id}",
            )

    async def _notify_returned(self, session: Any, item: LostFoundItem) -> None:
        if item.reporter_id is not None:
            await self._notify_user(
                session,
                item.reporter_id,
                type="lost_found.item_returned",
                title="✅ Вещь возвращена",
                body=f"Объявление «{item.title}» отмечено как возвращённое.",
                payload={"item_id": item.id},
                category="moderation",
            )
        responders = await self.responses.list_for_item(session, item.id)
        for response in responders:
            await self._notify_user(
                session,
                response.sender_id,
                type="lost_found.item_returned",
                title="✅ Объявление закрыто",
                body=f"По объявлению «{item.title}» вещь возвращена владельцу.",
                payload={"item_id": item.id},
                category="responses",
                dedup_key=f"lost_found:returned:{item.id}:{response.sender_id}",
            )

    async def _notify_user(
        self,
        session: Any,
        user_id: int | None,
        *,
        type: str,
        title: str,
        body: str,
        payload: dict[str, Any] | None = None,
        category: str | None = None,
        dedup_key: str | None = None,
    ) -> None:
        if user_id is None:
            return
        if not await notifications_enabled(session, "lost_found"):
            return
        if category and not await notification_category_enabled(
            session, "lost_found", category
        ):
            return
        await self.notifications.enqueue(
            session,
            recipient_id=user_id,
            type=type,
            title=title,
            body=body,
            payload=payload or {},
            dedup_key=dedup_key,
        )

    async def _notify_all(
        self,
        session: Any,
        *,
        type: str,
        title: str,
        body: str,
        payload: dict[str, Any] | None = None,
        category: str | None = None,
        dedup_key: str | None = None,
    ) -> None:
        if not await notifications_enabled(session, "lost_found"):
            return
        if category and not await notification_category_enabled(
            session, "lost_found", category
        ):
            return
        await self.notifications.enqueue_batch(
            session,
            type=type,
            title=title,
            body=body,
            target_type=NotificationTargetType.ALL.value,
            payload=payload or {},
            dedup_key=dedup_key,
        )


#: Process-wide service singleton.
lost_found_service = LostFoundService()
