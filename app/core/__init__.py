"""Core subsystem of DutyNotify: config, database, module system, events, etc."""

from app.core.config import get_settings

__all__ = ["get_settings"]
