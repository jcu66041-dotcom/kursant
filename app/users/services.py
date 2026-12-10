"""User, role, invitation and import business logic.

Handlers only orchestrate I/O and format results; all decisions (registration,
role grants, invitation redemption, blocking) live here so they can be unit
tested without Telegram.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.core.audit import record_audit
from app.core.config import settings
from app.core.exceptions import PermissionDeniedError, ValidationError
from app.core.logging import get_logger
from app.core.permissions.constants import Roles
from app.groups.repositories import GroupRepository
from app.shared.utils import generate_token
from app.users.models import Invitation, User, UserRole
from app.users.repositories import InvitationRepository, RoleRepository, UserRepository
from app.users.schemas import ImportResult, UserImportRow

logger = get_logger(__name__)


class UserService:
    """Application service for users, roles, invitations and imports."""

    def __init__(self) -> None:
        self.users = UserRepository
        self.roles = RoleRepository
        self.invitations = InvitationRepository
        self.groups = GroupRepository

    # --- registration -----------------------------------------------------------

    async def register_or_update(
        self,
        session: Any,
        *,
        telegram_id: int,
        username: str | None,
        first_name: str,
        last_name: str | None,
    ) -> tuple[User, bool]:
        """Create (or refresh) a user on /start.

        New users receive the ``USER`` role; the IDs listed in
        ``SUPERADMIN_IDS`` additionally receive ``SUPERADMIN``. Returns
        ``(user, created)``.
        """
        user = await self.users.get_by_telegram_id(session, telegram_id)
        created = user is None
        if user is None:
            user = await self.users.create(
                session,
                telegram_id=telegram_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                bot_started=True,
                timezone=settings.app_timezone,
            )
            await self.grant_role(session, user, Roles.USER)
            if telegram_id in settings.superadmin_ids:
                await self.grant_role(session, user, Roles.SUPERADMIN)
        else:
            user.username = username or user.username
            user.first_name = first_name or user.first_name
            user.last_name = last_name or user.last_name
            user.bot_started = True
        await self.users.touch_seen(session, user)
        await session.commit()
        # Re-fetch with roles eagerly loaded so callers can inspect them safely
        # (lazy loading is not available on fresh instances in asyncio).
        refreshed = await self.users.get_by_telegram_id(session, telegram_id)
        assert refreshed is not None
        return refreshed, created

    # --- roles ------------------------------------------------------------------

    async def grant_role(
        self,
        session: Any,
        user: User,
        role_name: str,
        *,
        granted_by: int | None = None,
    ) -> UserRole:
        role = await self.roles.get_by_name(session, role_name)
        if role is None:
            raise ValidationError(f"Роль {role_name!r} не найдена.")
        existing = (
            await session.execute(
                select(UserRole).where(
                    UserRole.user_id == user.id, UserRole.role_id == role.id
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        link = UserRole(user_id=user.id, role_id=role.id, granted_by=granted_by)
        session.add(link)
        await session.flush()
        return link

    async def revoke_role(self, session: Any, user: User, role_name: str) -> bool:
        role = await self.roles.get_by_name(session, role_name)
        if role is None:
            return False
        link = (
            await session.execute(
                select(UserRole).where(
                    UserRole.user_id == user.id, UserRole.role_id == role.id
                )
            )
        ).scalar_one_or_none()
        if link is None:
            return False
        if role_name == Roles.SUPERADMIN and user.telegram_id in settings.superadmin_ids:
            raise ValidationError("Нельзя снять роль супер-администратора у владельца системы.")
        await session.delete(link)
        await session.flush()
        return True

    # --- blocking ---------------------------------------------------------------

    async def set_blocked(self, session: Any, user: User, blocked: bool, *, actor_id: int | None) -> None:
        if user.is_superadmin:
            raise PermissionDeniedError("Нельзя заблокировать супер-администратора.")
        user.is_blocked = blocked
        await record_audit(
            session,
            action="user.blocked" if blocked else "user.unblocked",
            user_id=actor_id,
            entity_type="user",
            entity_id=user.id,
            details={"telegram_id": user.telegram_id},
        )
        await session.flush()

    # --- invitations --------------------------------------------------------------

    async def create_invitation(
        self,
        session: Any,
        *,
        created_by: int | None,
        role_name: str = Roles.USER,
        group_id: int | None = None,
        max_uses: int = 1,
        expires_at: datetime | None = None,
        ttl_days: int | None = None,
    ) -> Invitation:
        role = await self.roles.get_by_name(session, role_name)
        if role is None:
            raise ValidationError(f"Роль {role_name!r} не найдена.")
        if expires_at is None and ttl_days is not None:
            expires_at = datetime.now() + timedelta(days=ttl_days)
        invitation = await self.invitations.create(
            session,
            token=generate_token(),
            created_by=created_by,
            role_id=role.id,
            group_id=group_id,
            max_uses=max_uses,
            expires_at=expires_at,
        )
        await session.commit()
        return invitation

    async def redeem_invitation(self, session: Any, user: User, token: str) -> Invitation:
        invitation = await self.invitations.get_by_token(session, token)
        if invitation is None or not invitation.is_active:
            raise ValidationError("Приглашение не найдено или отозвано.")
        if invitation.is_expired:
            raise ValidationError("Срок действия приглашения истёк.")
        if invitation.is_consumed:
            raise ValidationError("Приглашение уже использовано.")

        await self.grant_role(session, user, invitation.role.name)
        if invitation.group_id is not None:
            await self.groups.add_member(session, invitation.group_id, user.id)

        invitation.uses += 1
        if invitation.is_consumed:
            invitation.is_active = False
        await record_audit(
            session,
            action="invitation.redeemed",
            user_id=user.id,
            entity_type="invitation",
            entity_id=invitation.id,
            details={"token": token},
        )
        await session.commit()
        return invitation

    # --- CSV import ---------------------------------------------------------------

    async def import_users_csv(
        self,
        session: Any,
        rows: list[UserImportRow],
        *,
        actor_id: int | None = None,
        default_role: str = Roles.USER,
    ) -> ImportResult:
        """Bulk-create/update users from CSV rows (see :class:`UserImportRow`)."""
        result = ImportResult()
        default_role_obj = await self.roles.get_by_name(session, default_role)

        for row in rows:
            try:
                user = await self.users.get_by_telegram_id(session, row.telegram_id)
                if user is None:
                    user = await self.users.create(
                        session,
                        telegram_id=row.telegram_id,
                        username=row.username,
                        first_name=row.first_name or "",
                        last_name=row.last_name,
                        timezone=settings.app_timezone,
                    )
                    if default_role_obj is not None:
                        await self.grant_role(session, user, default_role)
                    result.created += 1
                else:
                    if row.username:
                        user.username = row.username
                    if row.first_name:
                        user.first_name = row.first_name
                    if row.last_name:
                        user.last_name = row.last_name
                    result.updated += 1

                if row.role:
                    await self.grant_role(session, user, row.role, granted_by=actor_id)
                if row.group:
                    await self._assign_group(session, user, row.group)
            except (ValueError, ValidationError) as exc:
                result.skipped += 1
                result.errors.append(f"telegram_id={row.telegram_id}: {exc}")

        await record_audit(
            session,
            action="users.imported",
            user_id=actor_id,
            entity_type="users",
            details={"created": result.created, "updated": result.updated},
        )
        await session.commit()
        return result

    async def _assign_group(self, session: Any, user: User, group_name: str) -> None:
        group = await self.groups.get_by_name(session, group_name)
        if group is None:
            group = await self.groups.create(session, name=group_name)
        await self.groups.add_member(session, group.id, user.id)
