"""Project-scoped RBAC authorization and contractor-scope enforcement service."""
from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import (
    CONTRACTOR_SCOPED_ROLES,
    Permission,
    PlatformAuthContext,
    PlatformPermission,
    PlatformRoleCode,
    ProjectAuthContext,
    ProjectMembershipGrant,
    RoleCode,
    get_platform_role_permissions,
    get_role_permissions,
    parse_platform_role_code,
    parse_role_code,
)
from app.models.user import User
from app.repositories.membership_repository import MembershipRepository
from app.repositories.platform_role_repository import PlatformRoleRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository


class AuthorizationService:
    """Resolves active database memberships and enforces role/contractor invariants."""

    def __init__(
        self,
        *,
        membership_repo: MembershipRepository | None = None,
        project_contractor_repo: ProjectContractorRepository | None = None,
        platform_role_repo: PlatformRoleRepository | None = None,
    ) -> None:
        self._membership_repo = membership_repo or MembershipRepository()
        self._pc_repo = project_contractor_repo or ProjectContractorRepository()
        self._platform_role_repo = platform_role_repo or PlatformRoleRepository()

    def get_active_platform_roles_for_user(
        self,
        session: Session,
        *,
        user: User,
    ) -> list[PlatformRoleCode]:
        """Resolve active server-side global platform roles for an active user."""
        if not user.is_active:
            return []
        rows = self._platform_role_repo.list_active_for_user(session, user_id=user.id)
        return [parse_platform_role_code(row.platform_role.code) for row in rows]

    def resolve_platform_context(
        self,
        session: Session,
        *,
        user: User,
        required_permission: PlatformPermission | None = None,
    ) -> PlatformAuthContext:
        """Resolve server-side PlatformAuthContext from user_platform_roles in PostgreSQL."""
        if not user.is_active:
            raise AppError(
                code="UNAUTHENTICATED",
                message="User account is inactive.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        roles = tuple(self.get_active_platform_roles_for_user(session, user=user))
        if not roles:
            raise AppError(
                code="PLATFORM_ACCESS_DENIED",
                message="Platform Administrator privileges are required for this operation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        permissions_set: set[PlatformPermission] = set()
        for role_code in roles:
            permissions_set.update(get_platform_role_permissions(role_code))
        permissions = frozenset(permissions_set)

        if required_permission is not None and required_permission not in permissions:
            raise AppError(
                code="PERMISSION_DENIED",
                message=f"Missing required platform permission '{required_permission.value}'.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        return PlatformAuthContext(
            user_id=user.id,
            user_email=user.email,
            user_display_name=user.display_name,
            platform_roles=roles,
            permissions=permissions,
        )

    def resolve_project_context(
        self,
        session: Session,
        *,
        user: User,
        project_id: uuid.UUID,
        required_roles: tuple[RoleCode, ...] = (),
        required_permission: Permission | None = None,
    ) -> ProjectAuthContext:
        """Resolve the user's single active PostgreSQL ProjectAuthContext for project_id.

        Non-members and non-existent projects intentionally share HTTP 403
        PROJECT_ACCESS_DENIED so callers cannot enumerate external project UUIDs.
        """
        if not user.is_active:
            raise AppError(
                code="UNAUTHENTICATED",
                message="User account is inactive.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        rows = self._membership_repo.list_active_for_user_project(
            session,
            user_id=user.id,
            project_id=project_id,
        )
        if not rows:
            raise AppError(
                code="PROJECT_ACCESS_DENIED",
                message="Active project membership is required to access this resource.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if len(rows) > 1:
            raise AppError(
                code="AMBIGUOUS_PROJECT_MEMBERSHIP",
                message="Multiple active roles in one project are not permitted.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        row = rows[0]
        role_code = parse_role_code(row.role.code)
        permissions = get_role_permissions(role_code)
        grant = ProjectMembershipGrant(
            membership_id=row.id,
            project_id=row.project_id,
            role_code=role_code,
            contractor_id=row.contractor_id,
            permissions=permissions,
        )

        if required_roles and role_code not in required_roles:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Your project role does not permit this operation.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if required_permission is not None and required_permission not in permissions:
            raise AppError(
                code="PERMISSION_DENIED",
                message=(
                    f"Missing required permission '{required_permission.value}' "
                    "for this project."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Contractor-scoped roles require an active global contractor AND active project link.
        if role_code in CONTRACTOR_SCOPED_ROLES:
            if row.contractor_id is None or row.contractor is None:
                raise AppError(
                    code="INVALID_MEMBERSHIP_CONFIGURATION",
                    message="Contractor-scoped membership is missing an assigned contractor.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if row.contractor.status != "ACTIVE":
                raise AppError(
                    code="CONTRACTOR_INACTIVE",
                    message="Assigned contractor organisation is globally inactive.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            assoc = self._pc_repo.get_by_project_and_contractor(
                session,
                project_id=project_id,
                contractor_id=row.contractor_id,
            )
            if assoc is None or not assoc.is_active:
                raise AppError(
                    code="CONTRACTOR_ASSOCIATION_INACTIVE",
                    message="Contractor association with this project is not active.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

        project = row.project
        return ProjectAuthContext(
            user_id=user.id,
            user_email=user.email,
            user_display_name=user.display_name,
            project_id=project.id,
            project_status=project.status,
            membership_id=grant.membership_id,
            role_code=role_code,
            contractor_id=grant.contractor_id,
            permissions=permissions,
            grants=(grant,),
        )

    def enforce_contractor_scope(
        self,
        auth: ProjectAuthContext,
        *,
        resource_project_id: uuid.UUID,
        resource_contractor_id: uuid.UUID | None,
        resource_assigned_engineer_id: uuid.UUID | None = None,
        require_engineer_assignment: bool = False,
    ) -> None:
        """Enforce project and contractor/engineer boundaries on a domain resource.

        Cross-project resources raise 404 to conceal existence across project
        boundaries. Cross-contractor or unassigned-engineer access raises 403.
        """
        if resource_project_id != auth.project_id:
            raise AppError(
                code="RESOURCE_NOT_FOUND",
                message="Requested resource was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if auth.role_code in CONTRACTOR_SCOPED_ROLES:
            if auth.contractor_id is None:
                raise AppError(
                    code="CONTRACTOR_SCOPE_DENIED",
                    message="Membership lacks an authorised contractor association.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if resource_contractor_id is None or resource_contractor_id != auth.contractor_id:
                raise AppError(
                    code="CONTRACTOR_SCOPE_DENIED",
                    message="You are not authorised to access another contractor's resource.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            if (
                require_engineer_assignment
                and auth.role_code == RoleCode.FIELD_ENGINEER
                and resource_assigned_engineer_id != auth.user_id
            ):
                raise AppError(
                    code="ENGINEER_ASSIGNMENT_REQUIRED",
                    message="This resource is not assigned to your user account.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
