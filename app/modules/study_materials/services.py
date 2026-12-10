"""Study materials business logic (demo — mirrors the real module pattern)."""

from __future__ import annotations

from typing import Any

from app.core.audit import record_audit
from app.core.container import event_bus as _event_bus
from app.core.container import notification_service as _notification_service
from app.core.events.base import DomainEvent
from app.core.logging import get_logger
from app.modules.study_materials.models import StudyMaterial
from app.modules.study_materials.repositories import StudyMaterialRepository

logger = get_logger(__name__)


class StudyMaterialService:
    """Application service for study materials."""

    def __init__(self, event_bus: Any = None, notifications: Any = None) -> None:
        self.event_bus = event_bus if event_bus is not None else _event_bus
        self.notifications = notifications if notifications is not None else _notification_service
        self.repo = StudyMaterialRepository

    async def create_material(
        self,
        session: Any,
        *,
        title: str,
        description: str,
        content: str,
        group_id: int | None,
        created_by: int | None,
    ) -> StudyMaterial:
        material = StudyMaterial(
            title=title.strip(),
            description=description.strip(),
            content=content.strip(),
            group_id=group_id,
            created_by=created_by,
        )
        session.add(material)
        await session.flush()

        # Publish a domain event (transactional outbox).
        await self.event_bus.publish(
            DomainEvent(
                type="study_materials.material_created",
                aggregate_type="study_material",
                aggregate_id=str(material.id),
                payload={
                    "material_id": material.id,
                    "title": material.title,
                    "group_id": group_id,
                },
            ),
            session=session,
        )
        await record_audit(
            session, action="study_materials.material_created", user_id=created_by,
            entity_type="study_material", entity_id=material.id,
        )
        await session.flush()

        # Notify the target group via the shared NotificationService.
        if group_id is not None:
            await self.notifications.enqueue_batch(
                session,
                type="study_materials.published",
                title="📚 Новый учебный материал",
                body=f"{material.title}\n{description}",
                payload={"material_id": material.id},
                target_type="groups",
                target_ids=[group_id],
                dedup_key=f"study_materials:{material.id}:group",
            )
        await session.commit()
        return material


#: Process-wide service singleton.
study_material_service = StudyMaterialService()
