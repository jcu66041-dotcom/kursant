"""Group business logic."""

from __future__ import annotations

from typing import Any

from app.core.audit import record_audit
from app.core.exceptions import DuplicateError, NotFoundError
from app.groups.models import Group
from app.groups.repositories import GroupRepository


class GroupService:
    def __init__(self) -> None:
        self.repo = GroupRepository

    async def create_group(
        self,
        session: Any,
        *,
        name: str,
        description: str = "",
        actor_id: int | None = None,
    ) -> Group:
        if await self.repo.get_by_name(session, name) is not None:
            raise DuplicateError(f"Группа {name!r} уже существует.")
        group = await self.repo.create(session, name=name, description=description)
        await record_audit(
            session,
            action="group.created",
            user_id=actor_id,
            entity_type="group",
            entity_id=group.id,
            details={"name": name},
        )
        await session.commit()
        return group

    async def rename_group(
        self, session: Any, group_id: int, name: str, *, actor_id: int | None = None
    ) -> Group:
        group = await self.repo.get(session, group_id)
        if group is None:
            raise NotFoundError("Группа не найдена.")
        group.name = name
        await record_audit(
            session,
            action="group.renamed",
            user_id=actor_id,
            entity_type="group",
            entity_id=group_id,
            details={"name": name},
        )
        await session.commit()
        return group

    async def add_member(
        self,
        session: Any,
        group_id: int,
        user_id: int,
        *,
        is_leader: bool = False,
        actor_id: int | None = None,
    ) -> None:
        await self.repo.add_member(session, group_id, user_id, is_leader=is_leader)
        await record_audit(
            session,
            action="group.member_added",
            user_id=actor_id,
            entity_type="group",
            entity_id=group_id,
            details={"user_id": user_id},
        )
        await session.commit()

    async def remove_member(
        self, session: Any, group_id: int, user_id: int, *, actor_id: int | None = None
    ) -> bool:
        removed = await self.repo.remove_member(session, group_id, user_id)
        if removed:
            await record_audit(
                session,
                action="group.member_removed",
                user_id=actor_id,
                entity_type="group",
                entity_id=group_id,
                details={"user_id": user_id},
            )
            await session.commit()
        return removed
