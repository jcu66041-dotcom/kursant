"""Data-access layer for canteen menus and items."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.modules.canteen.models import DailyMenu, MenuItem, daily_menu_groups


class DailyMenuRepository:
    model = DailyMenu

    @staticmethod
    async def get(session: Any, menu_id: int) -> DailyMenu | None:
        result = await session.execute(
            select(DailyMenu)
            .options(
                selectinload(DailyMenu.groups),
                selectinload(DailyMenu.items),
            )
            .where(DailyMenu.id == menu_id)
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def list_menus(
        session: Any,
        *,
        group_id: int | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        include_unpublished: bool = False,
        offset: int = 0,
        limit: int = 50,
    ) -> Sequence[DailyMenu]:
        stmt = (
            select(DailyMenu)
            .options(
                selectinload(DailyMenu.groups),
                selectinload(DailyMenu.items),
            )
            .order_by(DailyMenu.menu_date.desc(), DailyMenu.id)
        )
        if group_id is not None:
            stmt = stmt.where(DailyMenu.groups.any(id=group_id))
        if from_date:
            stmt = stmt.where(DailyMenu.menu_date >= from_date)
        if to_date:
            stmt = stmt.where(DailyMenu.menu_date <= to_date)
        if not include_unpublished:
            stmt = stmt.where(DailyMenu.is_published == True)  # noqa: E712
        stmt = stmt.offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_user(
        session: Any,
        user_id: int,
        *,
        from_date: date | None = None,
        to_date: date | None = None,
        include_unpublished: bool = False,
        limit: int = 50,
    ) -> Sequence[DailyMenu]:
        """Return menus for groups the user is a member of."""
        from app.groups.models import GroupMember

        stmt = (
            select(DailyMenu)
            .join(daily_menu_groups, daily_menu_groups.c.daily_menu_id == DailyMenu.id)
            .join(GroupMember, GroupMember.group_id == daily_menu_groups.c.group_id)
            .options(
                selectinload(DailyMenu.groups),
                selectinload(DailyMenu.items),
            )
            .where(GroupMember.user_id == user_id)
            .order_by(DailyMenu.menu_date.desc(), DailyMenu.id)
            .distinct()
        )
        if from_date:
            stmt = stmt.where(DailyMenu.menu_date >= from_date)
        if to_date:
            stmt = stmt.where(DailyMenu.menu_date <= to_date)
        if not include_unpublished:
            stmt = stmt.where(DailyMenu.is_published == True)  # noqa: E712
        stmt = stmt.limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def list_for_date(
        session: Any,
        menu_date: date,
        *,
        user_id: int | None = None,
        group_id: int | None = None,
        include_unpublished: bool = False,
    ) -> Sequence[DailyMenu]:
        """Return menus for a specific date, optionally filtered by group/user."""
        from app.groups.models import GroupMember

        stmt = (
            select(DailyMenu)
            .options(
                selectinload(DailyMenu.groups),
                selectinload(DailyMenu.items),
            )
            .where(DailyMenu.menu_date == menu_date)
            .order_by(DailyMenu.id)
        )
        if not include_unpublished:
            stmt = stmt.where(DailyMenu.is_published == True)  # noqa: E712
        if group_id is not None:
            stmt = stmt.where(DailyMenu.groups.any(id=group_id))
        if user_id is not None:
            subq = (
                select(daily_menu_groups.c.daily_menu_id)
                .join(
                    GroupMember,
                    GroupMember.group_id == daily_menu_groups.c.group_id,
                )
                .where(GroupMember.user_id == user_id)
            )
            stmt = stmt.where(DailyMenu.id.in_(subq))
        return (await session.execute(stmt)).scalars().all()


class MenuItemRepository:
    model = MenuItem

    @staticmethod
    async def get(session: Any, item_id: int) -> MenuItem | None:
        result = await session.execute(select(MenuItem).where(MenuItem.id == item_id))
        return result.scalar_one_or_none()

    @staticmethod
    async def list_for_menu(session: Any, menu_id: int) -> Sequence[MenuItem]:
        result = await session.execute(
            select(MenuItem)
            .where(MenuItem.daily_menu_id == menu_id)
            .order_by(MenuItem.meal_type, MenuItem.order_index)
        )
        return result.scalars().all()
