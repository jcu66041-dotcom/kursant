"""Data-access layer for study materials."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.groups.models import GroupMember
from app.modules.study_materials.models import StudyMaterial


class StudyMaterialRepository:
    model = StudyMaterial

    @staticmethod
    async def get(session: Any, material_id: int) -> StudyMaterial | None:
        return (
            await session.execute(
                select(StudyMaterial)
                .options(selectinload(StudyMaterial.group))
                .where(StudyMaterial.id == material_id)
            )
        ).scalar_one_or_none()

    @staticmethod
    async def list_visible_for_user(
        session: Any, user_id: int, *, limit: int = 50
    ) -> Sequence[StudyMaterial]:
        """Materials visible to a user: public ones plus their groups'."""
        group_subq = select(GroupMember.group_id).where(GroupMember.user_id == user_id)
        return (
            await session.execute(
                select(StudyMaterial)
                .options(selectinload(StudyMaterial.group))
                .where(
                    (StudyMaterial.group_id.is_(None))
                    | (StudyMaterial.group_id.in_(group_subq))
                )
                .order_by(StudyMaterial.created_at.desc())
                .limit(limit)
            )
        ).scalars().all()
