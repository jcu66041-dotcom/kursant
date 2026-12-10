"""Canteen business logic: create/edit/publish menus and dishes.

Business logic is separated from the input method (Telegram FSM today, an
Excel/CSV import or web UI later) so other front-ends can call the same service
methods without knowing about aiogram.

All notifications go through the shared :class:`NotificationService` and all
domain events through the transactional outbox of the :class:`EventBus`.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.exceptions import ValidationError
from app.core.logging import get_logger
from app.core.modules.settings import (
    notification_category_enabled,
    notifications_enabled,
)
from app.db.enums import NotificationTargetType
from app.db.mixins import utcnow
from app.modules.canteen.enums import MealType
from app.modules.canteen.models import DailyMenu, MenuItem, daily_menu_groups
from app.modules.canteen.repositories import DailyMenuRepository

logger = get_logger(__name__)


class CanteenConflictError(ValidationError):
    """A published menu already exists for the given date and groups."""

    user_message = "На эту дату для выбранных групп уже есть меню. Подтвердите перезапись."

    def __init__(self, conflicts: list[DailyMenu]) -> None:
        self.conflicts = conflicts
        super().__init__()


class CanteenService:
    """Application service for the canteen module."""

    #: Hard limit for "publish on several days" to keep one action bounded.
    MAX_PERIOD_DAYS = 31

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = (
            notifications if notifications is not None else _notification_service
        )
        self.repo = DailyMenuRepository

    # --------------------------------------------------------------- create/update

    async def create_menu(
        self,
        session: Any,
        *,
        menu_date: date,
        title: str,
        description: str,
        group_ids: list[int],
        created_by: int | None,
        items: list[dict[str, Any]] | None = None,
        is_published: bool = False,
        published_by: int | None = None,
        change_note: str | None = None,
        urgent_announcement: str | None = None,
        allow_conflicts: bool = False,
    ) -> DailyMenu:
        self._validate_date(menu_date)
        group_ids = self._dedupe(group_ids)
        if not group_ids:
            raise ValidationError("Выберите хотя бы одну группу для меню.")

        await self._ensure_no_conflicts(session, menu_date, group_ids, allow_conflicts)

        now = utcnow()
        menu = DailyMenu(
            menu_date=menu_date,
            title=title.strip(),
            description=description.strip(),
            is_published=is_published,
            published_at=now if is_published else None,
            published_by=(published_by if published_by is not None else created_by)
            if is_published
            else None,
            created_by=created_by,
            change_note=(change_note or "").strip() or None,
            urgent_announcement=(urgent_announcement or "").strip() or None,
        )
        session.add(menu)
        await session.flush()

        await self._set_groups(session, menu, group_ids)
        if items:
            await self._replace_items(session, menu, items)

        await self._emit(session, "canteen.menu_created", menu, group_ids=group_ids)
        if is_published:
            await self._notify_published(session, menu, group_ids, actor_id=created_by)
        await record_audit(
            session,
            action="canteen.menu_created",
            user_id=created_by,
            entity_type="canteen_menu",
            entity_id=menu.id,
            details={
                "title": menu.title,
                "date": menu_date.isoformat(),
                "groups": len(group_ids),
                "published": is_published,
                "items": len(items or []),
            },
        )
        await session.commit()
        await session.refresh(menu)
        return menu

    async def create_menu_batch(
        self,
        session: Any,
        *,
        start_date: date,
        end_date: date,
        title: str,
        description: str,
        group_ids: list[int],
        created_by: int | None,
        items: list[dict[str, Any]] | None = None,
        weekdays: set[int] | None = None,
        is_published: bool = False,
        allow_conflicts: bool = False,
    ) -> list[DailyMenu]:
        """Create the same menu for a date range (optionally weekdays only)."""
        dates = self._date_range(start_date, end_date, weekdays)
        created: list[DailyMenu] = []
        for day in dates:
            menu = await self.create_menu(
                session,
                menu_date=day,
                title=title,
                description=description,
                group_ids=group_ids,
                created_by=created_by,
                items=items,
                is_published=is_published,
                allow_conflicts=allow_conflicts,
            )
            created.append(menu)
        return created

    async def add_menu_item(
        self,
        session: Any,
        *,
        daily_menu_id: int,
        meal_type: str,
        title: str,
        description: str = "",
        order_index: int | None = None,
        photo_file_id: str | None = None,
        allergens: str | None = None,
        calories: int | None = None,
    ) -> MenuItem:
        """Add a dish to a daily menu."""
        menu = await self.repo.get(session, daily_menu_id)
        if menu is None:
            raise ValidationError("Меню не найдено.")
        if meal_type not in {m.value for m in MealType}:
            raise ValidationError("Неизвестный приём пищи.")

        if order_index is None:
            result = await session.execute(
                select(func.max(MenuItem.order_index)).where(
                    MenuItem.daily_menu_id == daily_menu_id,
                    MenuItem.meal_type == meal_type,
                )
            )
            order_index = (result.scalar_one_or_none() or 0) + 1

        item = MenuItem(
            daily_menu_id=daily_menu_id,
            meal_type=meal_type,
            title=title.strip(),
            description=description.strip(),
            order_index=order_index,
            photo_file_id=photo_file_id,
            allergens=(allergens or "").strip() or None,
            calories=calories,
        )
        session.add(item)
        await session.flush()
        await session.refresh(item)
        return item

    async def update_menu(
        self,
        session: Any,
        menu: DailyMenu,
        *,
        title: str,
        description: str,
        group_ids: list[int],
        actor_id: int | None,
        items: list[dict[str, Any]] | None = None,
        change_note: str | None = None,
        urgent_announcement: str | None = None,
        allow_conflicts: bool = False,
    ) -> DailyMenu:
        self._validate_date(menu.menu_date, allow_past=True)
        group_ids = self._dedupe(group_ids)
        if not group_ids:
            raise ValidationError("Выберите хотя бы одну группу для меню.")

        previous_group_ids = await self._group_ids(session, menu.id)
        if set(group_ids) != previous_group_ids:
            await self._ensure_no_conflicts(
                session, menu.menu_date, group_ids, allow_conflicts
            )

        menu.title = title.strip()
        menu.description = description.strip()
        menu.change_note = (change_note or "").strip() or None
        menu.urgent_announcement = (urgent_announcement or "").strip() or None

        await self._set_groups(session, menu, group_ids)
        if items is not None:
            await self._replace_items(session, menu, items)

        await self._emit(
            session,
            "canteen.menu_updated",
            menu,
            group_ids=group_ids,
            added_groups=sorted(set(group_ids) - previous_group_ids),
            removed_groups=sorted(previous_group_ids - set(group_ids)),
        )
        if menu.is_published:
            body = f"{menu.title}\n{menu.description}"
            if menu.change_note:
                body += f"\n\n📝 Изменения: {menu.change_note}"
            await self._notify_groups(
                session,
                type="canteen.menu_updated",
                title=f"🍽 Меню на {menu.menu_date:%d.%m.%Y} обновлено",
                body=body,
                group_ids=group_ids,
                actor_id=actor_id,
                category="update",
            )
        await record_audit(
            session,
            action="canteen.menu_updated",
            user_id=actor_id,
            entity_type="canteen_menu",
            entity_id=menu.id,
            details={
                "added_groups": sorted(set(group_ids) - previous_group_ids),
                "removed_groups": sorted(previous_group_ids - set(group_ids)),
                "items_replaced": items is not None,
            },
        )
        await session.commit()
        await session.refresh(menu)
        return menu

    async def publish_menu(
        self,
        session: Any,
        menu: DailyMenu,
        actor_id: int,
    ) -> DailyMenu:
        """Publish a draft menu so students can see it."""
        if menu.is_published:
            raise ValidationError("Меню уже опубликовано.")
        menu.is_published = True
        menu.published_at = utcnow()
        menu.published_by = actor_id

        group_ids = await self._group_ids(session, menu.id)
        await self._emit(session, "canteen.menu_published", menu, group_ids=group_ids)
        await self._notify_published(session, menu, group_ids, actor_id=actor_id)
        await record_audit(
            session,
            action="canteen.menu_published",
            user_id=actor_id,
            entity_type="canteen_menu",
            entity_id=menu.id,
            details={
                "title": menu.title,
                "date": menu.menu_date.isoformat(),
                "groups": len(group_ids),
            },
        )
        await session.commit()
        await session.refresh(menu)
        return menu

    async def publish_menu_range(
        self,
        session: Any,
        source: DailyMenu,
        *,
        start_date: date,
        end_date: date,
        actor_id: int | None,
        weekdays: set[int] | None = None,
    ) -> list[DailyMenu]:
        """Publish (clone) an existing menu for a range of days.

        The source menu's dishes and groups are copied to every selected date;
        the copies are published immediately. This is the "меню на несколько
        дней" scenario.
        """
        dates = [d for d in self._date_range(start_date, end_date, weekdays) if d != source.menu_date]
        group_ids = sorted(await self._group_ids(session, source.id))
        items = [
            {
                "meal_type": i.meal_type,
                "title": i.title,
                "description": i.description,
                "photo_file_id": i.photo_file_id,
                "allergens": i.allergens,
                "calories": i.calories,
            }
            for i in source.items
        ]
        created: list[DailyMenu] = []
        for day in dates:
            menu = await self.create_menu(
                session,
                menu_date=day,
                title=source.title,
                description=source.description,
                group_ids=group_ids,
                created_by=actor_id,
                items=items,
                is_published=True,
                published_by=actor_id,
                allow_conflicts=False,
            )
            created.append(menu)
        return created

    async def set_urgent_announcement(
        self,
        session: Any,
        menu: DailyMenu,
        *,
        text: str,
        actor_id: int | None,
    ) -> DailyMenu:
        """Attach and broadcast an urgent canteen announcement."""
        text = text.strip()
        if not text:
            raise ValidationError("Текст объявления не может быть пустым.")
        menu.urgent_announcement = text
        group_ids = await self._group_ids(session, menu.id)
        await self._notify_groups(
            session,
            type="canteen.urgent_announcement",
            title="📣 Срочное объявление столовой",
            body=f"{text}\n\n📅 {menu.menu_date:%d.%m.%Y}",
            group_ids=group_ids,
            actor_id=actor_id,
            priority=10,
            dedup_key=f"canteen:urgent:{menu.id}:{utcnow():%Y%m%d%H%M}",
            category="urgent",
        )
        await self._emit(
            session, "canteen.announcement", menu, group_ids=group_ids, text=text
        )
        await record_audit(
            session,
            action="canteen.urgent_announcement",
            user_id=actor_id,
            entity_type="canteen_menu",
            entity_id=menu.id,
            details={"text": text, "groups": group_ids},
        )
        await session.commit()
        await session.refresh(menu)
        return menu

    async def delete_menu(
        self,
        session: Any,
        menu: DailyMenu,
        actor_id: int | None,
        reason: str = "",
    ) -> DailyMenu:
        """Unpublish (soft-delete) a menu."""
        if not menu.is_published:
            raise ValidationError("Меню не опубликовано.")
        menu.is_published = False
        group_ids = await self._group_ids(session, menu.id)
        await self._emit(
            session, "canteen.menu_deleted", menu, group_ids=group_ids, reason=reason
        )
        await self._notify_groups(
            session,
            type="canteen.menu_deleted",
            title=f"🍽 Меню на {menu.menu_date:%d.%m.%Y} снято",
            body=reason or "Меню больше не отображается.",
            group_ids=group_ids,
            actor_id=actor_id,
            priority=5,
            category="delete",
        )
        await record_audit(
            session,
            action="canteen.menu_deleted",
            user_id=actor_id,
            entity_type="canteen_menu",
            entity_id=menu.id,
            details={"title": menu.title, "reason": reason},
        )
        await session.commit()
        await session.refresh(menu)
        return menu

    # ------------------------------------------------------------------ helpers

    def _validate_date(self, menu_date: date, *, allow_past: bool = False) -> None:
        today = datetime.now().date()
        if not allow_past and menu_date < today:
            raise ValidationError("Нельзя создать меню на прошедшую дату.")
        if menu_date > today + timedelta(days=366):
            raise ValidationError("Слишком далёкая дата (максимум год вперёд).")

    @staticmethod
    def _dedupe(ids: list[int]) -> list[int]:
        return list(dict.fromkeys(int(i) for i in ids))

    def _date_range(
        self, start_date: date, end_date: date, weekdays: set[int] | None
    ) -> list[date]:
        if start_date > end_date:
            raise ValidationError("Дата начала периода позже даты окончания.")
        if (end_date - start_date).days >= self.MAX_PERIOD_DAYS:
            raise ValidationError(
                f"Период слишком длинный (максимум {self.MAX_PERIOD_DAYS} дней)."
            )
        days: list[date] = []
        current = start_date
        while current <= end_date:
            if weekdays is None or current.weekday() in weekdays:
                days.append(current)
            current += timedelta(days=1)
        if not days:
            raise ValidationError("В выбранном периоде нет подходящих дней.")
        return days

    async def _group_ids(self, session: Any, menu_id: int) -> set[int]:
        result = await session.execute(
            select(daily_menu_groups.c.group_id).where(
                daily_menu_groups.c.daily_menu_id == menu_id
            )
        )
        return {row[0] for row in result.all()}

    async def _ensure_no_conflicts(
        self,
        session: Any,
        menu_date: date,
        group_ids: list[int],
        allow_conflicts: bool,
    ) -> None:
        if allow_conflicts or not group_ids:
            return
        conflicts: list[DailyMenu] = []
        for group_id in group_ids:
            result = await session.execute(
                select(DailyMenu)
                .join(
                    daily_menu_groups,
                    daily_menu_groups.c.daily_menu_id == DailyMenu.id,
                )
                .where(
                    daily_menu_groups.c.group_id == group_id,
                    DailyMenu.menu_date == menu_date,
                    DailyMenu.is_published == True,  # noqa: E712
                )
            )
            conflicts.extend(result.scalars().all())
        if conflicts:
            raise CanteenConflictError(list({m.id: m for m in conflicts}.values()))

    async def _set_groups(
        self, session: Any, menu: DailyMenu, group_ids: list[int]
    ) -> None:
        # Manipulate the association table directly (async-safe, no lazy loads).
        await session.execute(
            delete(daily_menu_groups).where(
                daily_menu_groups.c.daily_menu_id == menu.id
            )
        )
        if group_ids:
            await session.execute(
                daily_menu_groups.insert().values(
                    [
                        {"daily_menu_id": menu.id, "group_id": gid}
                        for gid in group_ids
                    ]
                )
            )
        await session.flush()

    async def _replace_items(
        self, session: Any, menu: DailyMenu, items: list[dict[str, Any]]
    ) -> None:
        if not items:
            return
        await session.execute(
            delete(MenuItem).where(MenuItem.daily_menu_id == menu.id)
        )
        counters: dict[str, int] = {}
        for raw in items:
            meal_type = str(raw.get("meal_type") or MealType.LUNCH.value)
            if meal_type not in {m.value for m in MealType}:
                raise ValidationError(f"Неизвестный приём пищи: {meal_type}.")
            title = str(raw.get("title") or "").strip()
            if not title:
                continue
            counters[meal_type] = counters.get(meal_type, 0) + 1
            session.add(
                MenuItem(
                    daily_menu_id=menu.id,
                    meal_type=meal_type,
                    title=title,
                    description=str(raw.get("description") or "").strip(),
                    order_index=int(raw.get("order_index") or counters[meal_type]),
                    photo_file_id=raw.get("photo_file_id"),
                    allergens=(str(raw.get("allergens") or "").strip() or None),
                    calories=raw.get("calories"),
                )
            )
        await session.flush()

    async def _emit(
        self,
        session: Any,
        event_type: str,
        menu: DailyMenu,
        *,
        group_ids: list[int] | set[int] | None = None,
        **extra: Any,
    ) -> None:
        await self.event_bus.publish(
            DomainEvent(
                type=event_type,
                aggregate_type="canteen_menu",
                aggregate_id=str(menu.id),
                payload={
                    "menu_id": menu.id,
                    "title": menu.title,
                    "menu_date": menu.menu_date.isoformat(),
                    "group_ids": sorted(group_ids or []),
                    **extra,
                },
            ),
            session=session,
        )

    async def _notify_published(
        self,
        session: Any,
        menu: DailyMenu,
        group_ids: list[int],
        *,
        actor_id: int | None,
    ) -> None:
        body = menu.title or "Меню столовой"
        if menu.description:
            body += f"\n{menu.description}"
        await self._notify_groups(
            session,
            type="canteen.menu_published",
            title=f"🍽 Новое меню на {menu.menu_date:%d.%m.%Y}",
            body=body,
            group_ids=group_ids,
            actor_id=actor_id,
            priority=3,
            dedup_key=f"canteen:menu:{menu.id}:published",
            category="publish",
        )

    async def _notify_groups(
        self,
        session: Any,
        *,
        type: str,
        title: str,
        body: str,
        group_ids: list[int] | set[int],
        actor_id: int | None = None,
        priority: int = 0,
        dedup_key: str | None = None,
        category: str | None = None,
    ) -> None:
        target_ids = sorted({int(g) for g in group_ids})
        if not target_ids or not await notifications_enabled(session, "canteen"):
            return
        if category and not await notification_category_enabled(
            session, "canteen", category
        ):
            return
        await self.notifications.enqueue_batch(
            session,
            type=type,
            title=title,
            body=body,
            target_type=NotificationTargetType.GROUPS.value,
            target_ids=target_ids,
            priority=priority,
            dedup_key=dedup_key,
            created_by=actor_id,
        )


#: Process-wide service singleton.
canteen_service = CanteenService()
