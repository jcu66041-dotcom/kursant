"""Aggregate import surface for all ORM models.

Importing this module registers every table on ``Base.metadata`` so Alembic
autogenerate and test fixtures see the complete schema. New models must be
added here.
"""

from app.core.audit import AuditLog
from app.core.database import Base
from app.core.events.models import OutboxEvent
from app.core.modules.models import Module, ModuleSetting
from app.core.notifications.models import (
    Notification,
    NotificationBatch,
    NotificationDelivery,
)
from app.groups.models import Group, GroupMember
from app.modules.canteen.models import DailyMenu, MenuItem, daily_menu_groups
from app.modules.duties.models import (
    Duty,
    DutyAcknowledgement,
    DutyAssignment,
    DutyReminder,
    duty_groups,
)
from app.modules.events.models import Event, EventParticipant, event_groups
from app.modules.lost_found.models import LostFoundItem, LostFoundResponse
from app.modules.schedule.models import Schedule, schedule_groups
from app.modules.schedule_changes.models import (
    ScheduleChange,
    ScheduleChangeHistory,
    schedule_change_groups,
)
from app.modules.study_materials.models import StudyMaterial
from app.users.models import (
    Invitation,
    Permission,
    Role,
    User,
    UserRole,
    role_permissions,
)

__all__ = [
    "Base",
    "AuditLog",
    "OutboxEvent",
    "Module",
    "ModuleSetting",
    "Notification",
    "NotificationBatch",
    "NotificationDelivery",
    "Group",
    "GroupMember",
    "DailyMenu",
    "MenuItem",
    "daily_menu_groups",
    "Duty",
    "DutyAcknowledgement",
    "DutyAssignment",
    "DutyReminder",
    "duty_groups",
    "Event",
    "EventParticipant",
    "event_groups",
    "LostFoundItem",
    "LostFoundResponse",
    "Schedule",
    "schedule_groups",
    "ScheduleChange",
    "ScheduleChangeHistory",
    "schedule_change_groups",
    "StudyMaterial",
    "Invitation",
    "Permission",
    "Role",
    "User",
    "UserRole",
    "role_permissions",
]
