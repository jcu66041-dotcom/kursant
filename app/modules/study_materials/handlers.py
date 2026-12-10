"""Study materials handlers (demo module)."""

from __future__ import annotations

from typing import Any

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message

from app.core.authorization import has_permission
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.modules.study_materials.repositories import StudyMaterialRepository
from app.modules.study_materials.services import study_material_service

router = Router(name="study_materials")


async def _require_manage(session: Any, user: Any) -> None:
    if user.is_superadmin or await has_permission(session, user, "study_materials.manage"):
        return
    raise PermissionDeniedError()


@router.callback_query(F.data == "study_materials:menu")
async def on_menu(query: CallbackQuery, session: Any, user: Any) -> None:
    materials = await StudyMaterialRepository.list_visible_for_user(session, user.id)
    if not materials:
        await query.message.edit_text("Учебных материалов пока нет.")
        await query.answer()
        return
    lines = ["📚 <b>Учебные материалы</b>", ""]
    for m in materials:
        scope = m.group.name if m.group else "всем"
        lines.append(f"• <b>{m.title}</b> <i>({scope})</i>\n  {m.description}")
    await query.message.edit_text("\n".join(lines))
    await query.answer()


@router.message(Command("addmaterial"))
async def on_add_material(message: Message, session: Any, user: Any) -> None:
    await _require_manage(session, user)
    args = (message.text or "").split(maxsplit=3)
    if len(args) < 2:
        raise ValidationError("Использование: /addmaterial <название> [описание]")
    title = args[1]
    description = args[2] if len(args) > 2 else ""
    await study_material_service.create_material(
        session, title=title, description=description, content="",
        group_id=None, created_by=user.id,
    )
    await message.answer(f"✅ Материал «{title}» создан (доступен всем).")
