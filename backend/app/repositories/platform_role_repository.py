"""Persistence repository for global PlatformRole and UserPlatformRole assignments."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import PlatformRoleCode
from app.db.base import utc_now
from app.models.platform_role import PlatformRole
from app.models.user_platform_role import UserPlatformRole


class PlatformRoleRepository:
    """Database persistence operations for installation-wide platform admin roles."""

    def get_role_by_code(
        self,
        session: Session,
        role_code: PlatformRoleCode | str,
    ) -> PlatformRole | None:
        code_str = role_code.value if isinstance(role_code, PlatformRoleCode) else role_code.strip()
        stmt = select(PlatformRole).where(PlatformRole.code == code_str)
        return session.scalar(stmt)

    def list_active_for_user(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
    ) -> list[UserPlatformRole]:
        stmt = (
            select(UserPlatformRole)
            .options(joinedload(UserPlatformRole.platform_role))
            .where(
                UserPlatformRole.user_id == user_id,
                UserPlatformRole.is_active.is_(True),
            )
            .order_by(UserPlatformRole.created_at.asc(), UserPlatformRole.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def count_active_by_code(
        self,
        session: Session,
        *,
        role_code: PlatformRoleCode = PlatformRoleCode.PLATFORM_ADMINISTRATOR,
    ) -> int:
        stmt = (
            select(func.count(UserPlatformRole.id))
            .join(PlatformRole, PlatformRole.id == UserPlatformRole.platform_role_id)
            .where(
                PlatformRole.code == role_code.value,
                UserPlatformRole.is_active.is_(True),
            )
        )
        return int(session.scalar(stmt) or 0)

    def list_assignments(
        self,
        session: Session,
        *,
        include_inactive: bool = False,
    ) -> list[UserPlatformRole]:
        stmt = (
            select(UserPlatformRole)
            .options(
                joinedload(UserPlatformRole.user),
                joinedload(UserPlatformRole.platform_role),
            )
        )
        if not include_inactive:
            stmt = stmt.where(UserPlatformRole.is_active.is_(True))
        stmt = stmt.order_by(
            UserPlatformRole.is_active.desc(),
            UserPlatformRole.created_at.asc(),
            UserPlatformRole.id.asc(),
        )
        return list(session.scalars(stmt).unique())

    def get_active_assignment(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        platform_role_id: uuid.UUID,
        for_update: bool = False,
    ) -> UserPlatformRole | None:
        stmt = (
            select(UserPlatformRole)
            .options(
                joinedload(UserPlatformRole.user),
                joinedload(UserPlatformRole.platform_role),
            )
            .where(
                UserPlatformRole.user_id == user_id,
                UserPlatformRole.platform_role_id == platform_role_id,
                UserPlatformRole.is_active.is_(True),
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserPlatformRole)
        return session.scalar(stmt)

    def create_assignment(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        platform_role_id: uuid.UUID,
        assigned_by_user_id: uuid.UUID | None,
    ) -> UserPlatformRole:
        row = UserPlatformRole(
            user_id=user_id,
            platform_role_id=platform_role_id,
            is_active=True,
            assigned_by_user_id=assigned_by_user_id,
        )
        session.add(row)
        session.flush()
        return row

    def deactivate_assignment(
        self,
        session: Session,
        row: UserPlatformRole,
        *,
        deactivated_by_user_id: uuid.UUID | None,
    ) -> UserPlatformRole:
        now = utc_now()
        row.is_active = False
        row.deactivated_at = now
        row.deactivated_by_user_id = deactivated_by_user_id
        row.updated_at = now
        session.flush()
        return row
