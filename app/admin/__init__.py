"""Administration subdomain: admin panel handlers and keyboards."""

from app.admin.handlers import router
from app.admin.keyboards import admin_menu_keyboard

__all__ = ["router", "admin_menu_keyboard"]
