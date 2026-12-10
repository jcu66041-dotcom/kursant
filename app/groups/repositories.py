"""Data-access layer for groups and memberships."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.groups.models import Group, GroupMember


class GroupRepository:
    @staticmethod
    async def get(session: Any, group_id: int) -> Group | None:
        return await session.get(Group, group_id)

    @staticmethod
    async def get_by_name(session: Any, name: str) -> Group | None:
        result = await session.execute(select(Group).where(Group.name == name))
        return result.scalar_one_or_none()

    @staticmethod
    async def create(session: Any, *, name: str, description: str = "") -> Group:
        group = Group(name=name, description=description)
        session.add(group)
        await session.flush()
        return group

    @staticmethod
    async def list_groups(
        session: Any, *, offset: int = 0, limit: int = 100
    ) -> Sequence[Group]:
        stmt = select(Group).order_by(Group.name).offset(offset).limit(limit)
        return (await session.execute(stmt)).scalars().all()

    @staticmethod
    async def add_member(
        session: Any, group_id: int, user_id: int, *, is_leader: bool = False
    ) -> GroupMember:
        existing = await session.execute(
            select(GroupMember).where(
                GroupMember.group_id == group_id, GroupMember.user_id == user_id
            )
        )
        link = existing.scalar_one_or_none()
        if link is not None:
            link.is_leader = is_leader or link.is_leader
            await session.flush()
            return link
        link = GroupMember(group_id=group_id, user_id=user_id, is_leader=is_leader)
        session.add(link)
        await session.flush()
        return link

    @staticmethod
    async def remove_member(session: Any, group_id: int, user_id: int) -> bool:
        result = await session.execute(
            select(GroupMember).where(
                GroupMember.group_id == group_id, GroupMember.user_id == user_id
            )
        )
        link = result.scalar_one_or_none()
        if link is None:
            return False
        await session.delete(link)
        await session.flush()
        return True

    @staticmethod
    async def list_members(session: Any, group_id: int) -> Sequence[GroupMember]:
        result = await session.execute(
            select(GroupMember)
            .options(selectinload(GroupMember.user))
            .where(GroupMember.group_id == group_id)
            .order_by(GroupMember.user_id)
        )
        return result.scalars().all()
