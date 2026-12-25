"""Persistence repository for Role and UserProjectRole memberships."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.permissions import RoleCode
from app.models.role import Role
from app.models.user_project_role import UserProjectRole


class MembershipRepository:
    """Database persistence operations for project-scoped role memberships."""

    def get_role_by_code(self, session: Session, role_code: RoleCode | str) -> Role | None:
        code_str = role_code.value if isinstance(role_code, RoleCode) else str(role_code)
        stmt = select(Role).where(Role.code == code_str)
        return session.scalar(stmt)

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        membership_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> UserProjectRole | None:
        stmt = (
            select(UserProjectRole)
            .options(
                joinedload(UserProjectRole.user),
                joinedload(UserProjectRole.role),
                joinedload(UserProjectRole.contractor),
                joinedload(UserProjectRole.assigned_by_user),
            )
            .where(
                UserProjectRole.id == membership_id,
                UserProjectRole.project_id == project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserProjectRole)
        return session.scalar(stmt)

    def get_by_user_project_role(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        role_id: uuid.UUID,
        for_update: bool = False,
    ) -> UserProjectRole | None:
        stmt = (
            select(UserProjectRole)
            .options(
                joinedload(UserProjectRole.user),
                joinedload(UserProjectRole.role),
                joinedload(UserProjectRole.contractor),
                joinedload(UserProjectRole.assigned_by_user),
            )
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.project_id == project_id,
                UserProjectRole.role_id == role_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserProjectRole)
        return session.scalar(stmt)

    def get_active_for_user_project(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> UserProjectRole | None:
        stmt = (
            select(UserProjectRole)
            .options(joinedload(UserProjectRole.role))
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.project_id == project_id,
                UserProjectRole.is_active.is_(True),
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=UserProjectRole)
        return session.scalar(stmt)

    def list_active_for_user_project(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> list[UserProjectRole]:
        stmt = (
            select(UserProjectRole)
            .options(
                joinedload(UserProjectRole.role),
                joinedload(UserProjectRole.contractor),
                joinedload(UserProjectRole.project),
            )
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.project_id == project_id,
                UserProjectRole.is_active.is_(True),
            )
            .order_by(UserProjectRole.created_at.asc(), UserProjectRole.id.asc())
        )
        return list(session.scalars(stmt))

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        include_inactive: bool = True,
        role_code: RoleCode | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[UserProjectRole], int]:
        base = select(UserProjectRole).where(UserProjectRole.project_id == project_id)
        if not include_inactive:
            base = base.where(UserProjectRole.is_active.is_(True))
        if role_code is not None:
            base = base.join(UserProjectRole.role).where(Role.code == role_code.value)

        count_stmt = select(func.count()).select_from(base.subquery())
        total = int(session.scalar(count_stmt) or 0)

        items_stmt = (
            base.options(
                joinedload(UserProjectRole.user),
                joinedload(UserProjectRole.role),
                joinedload(UserProjectRole.contractor),
                joinedload(UserProjectRole.assigned_by_user),
            )
            .order_by(
                UserProjectRole.is_active.desc(),
                UserProjectRole.created_at.asc(),
                UserProjectRole.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        items = list(session.scalars(items_stmt))
        return items, total

    def count_active_admins(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> int:
        stmt = (
            select(func.count(UserProjectRole.id))
            .join(UserProjectRole.role)
            .where(
                UserProjectRole.project_id == project_id,
                UserProjectRole.is_active.is_(True),
                Role.code == RoleCode.PROJECT_ADMINISTRATOR.value,
            )
        )
        return int(session.scalar(stmt) or 0)

    def has_active_role_for_user(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        role_code: RoleCode,
    ) -> bool:
        """Return True if user holds an active membership with ``role_code`` on any project."""
        stmt = (
            select(UserProjectRole.id)
            .join(UserProjectRole.role)
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.is_active.is_(True),
                Role.code == role_code.value,
            )
            .limit(1)
        )
        return session.scalar(stmt) is not None

    def list_active_user_ids_by_role(
        self,
        session: Session,
        *,
        role_code: RoleCode,
    ) -> set[uuid.UUID]:
        """Return user IDs holding an active membership with ``role_code`` on any project."""
        stmt = (
            select(UserProjectRole.user_id)
            .join(UserProjectRole.role)
            .where(
                UserProjectRole.is_active.is_(True),
                Role.code == role_code.value,
            )
            .distinct()
        )
        return set(session.scalars(stmt))

    def create(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        role_id: uuid.UUID,
        contractor_id: uuid.UUID | None,
        assigned_by_user_id: uuid.UUID | None,
    ) -> UserProjectRole:
        membership = UserProjectRole(
            user_id=user_id,
            project_id=project_id,
            role_id=role_id,
            contractor_id=contractor_id,
            is_active=True,
            assigned_by_user_id=assigned_by_user_id,
            deactivated_at=None,
            deactivated_by_user_id=None,
        )
        session.add(membership)
        session.flush()
        return membership
