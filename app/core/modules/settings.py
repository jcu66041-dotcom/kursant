"""Module setting helpers shared by functional modules."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.core.modules.models import Module, ModuleSetting


async def get_module_setting(
    session: Any, module_name: str, key: str, default: Any = None
) -> Any:
    """Return a module setting value (stored as JSON) or ``default``."""
    result = await session.execute(
        select(ModuleSetting.value)
        .join(Module, Module.id == ModuleSetting.module_id)
        .where(Module.name == module_name, ModuleSetting.key == key)
    )
    value = result.scalar_one_or_none()
    return default if value is None else value


async def notifications_enabled(session: Any, module_name: str) -> bool:
    """Whether a module is allowed to enqueue notifications."""
    value = await get_module_setting(session, module_name, "notifications_enabled", True)
    return bool(value)


async def notification_category_enabled(
    session: Any, module_name: str, category: str
) -> bool:
    """Whether a notification category is enabled for a module.

    A missing setting means "all categories enabled"; an explicit list limits
    the categories the module may broadcast.
    """
    value = await get_module_setting(session, module_name, "notify_categories", None)
    if not isinstance(value, (list, tuple)):
        return True
    return category in value


async def setting_int(session: Any, module_name: str, key: str, default: int) -> int:
    value = await get_module_setting(session, module_name, key, default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
