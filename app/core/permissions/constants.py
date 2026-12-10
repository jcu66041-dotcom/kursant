"""Built-in role names and core permission codes.

Functional modules register their own permissions via
:meth:`BaseModule.register_permissions`; the codes defined here belong to the
core (users, groups, module administration, audit, settings).
"""

from __future__ import annotations


class Roles:
    """Canonical role slugs (stored in ``roles.name``)."""

    SUPERADMIN = "superadmin"
    ADMIN = "admin"
    MODERATOR = "moderator"
    USER = "user"

    # Display order matters for admin listings.
    ALL = (SUPERADMIN, ADMIN, MODERATOR, USER)


class Permissions:
    """Core permission codes."""

    # --- Users ---------------------------------------------------------------
    USER_VIEW = "core.user.view"           # view own profile
    USER_MANAGE = "core.user.manage"       # create/block/invite users
    USER_IMPORT = "core.user.import"       # CSV import

    # --- Groups --------------------------------------------------------------
    GROUP_MANAGE = "core.group.manage"     # create/edit/assign groups

    # --- Modules / administration -------------------------------------------
    MODULE_MANAGE = "core.module.manage"   # enable/disable modules
    AUDIT_VIEW = "core.audit.view"         # read the audit log
    SETTINGS_EDIT = "core.settings.edit"   # change global settings
    NOTIFY_SEND = "core.notify.send"       # send broadcast notifications


#: Default permission grants for the built-in roles. ``SUPERADMIN`` is omitted
#: on purpose — it bypasses every permission check.
BUILTIN_ROLE_DEFAULTS: dict[str, set[str]] = {
    Roles.ADMIN: {
        Permissions.USER_VIEW,
        Permissions.USER_MANAGE,
        Permissions.USER_IMPORT,
        Permissions.GROUP_MANAGE,
        Permissions.MODULE_MANAGE,
        Permissions.AUDIT_VIEW,
        Permissions.SETTINGS_EDIT,
        Permissions.NOTIFY_SEND,
    },
    Roles.MODERATOR: {
        Permissions.USER_VIEW,
    },
    Roles.USER: {
        Permissions.USER_VIEW,
    },
}
