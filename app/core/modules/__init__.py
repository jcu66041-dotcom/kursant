"""Module system: extension interface, registry and discovery."""

from app.core.modules.base import (
    BaseModule,
    CommandSpec,
    MenuItem,
    ModuleContext,
)
from app.core.modules.registry import ModuleRegistry, module_registry

__all__ = [
    "BaseModule",
    "CommandSpec",
    "MenuItem",
    "ModuleContext",
    "ModuleRegistry",
    "module_registry",
]
