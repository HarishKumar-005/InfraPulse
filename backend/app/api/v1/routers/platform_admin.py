"""System-level Platform Administration endpoints (/api/v1/platform-admin)."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_app_settings,
    get_audit_service,
    get_db_session,
    get_invitation_service,
    get_platform_admin_service,
    get_request_id,
    require_platform_permission,
)
from app.core.config import Settings
from app.core.permissions import PlatformAuthContext, PlatformPermission
from app.schemas.audit import AuditEventListResponse
from app.schemas.invitation import (
    InvitationCreateRequest,
    InvitationIssueResponse,
    InvitationRevokeResponse,
)
from app.schemas.platform_admin import (
    FinanceApproverAssignRequest,
    FinanceApproverListResponse,
    FinanceApproverMutationResponse,
    FinanceApproverRevokeRequest,
    PlatformAdminAssignRequest,
    PlatformAdminListResponse,
    PlatformAdminMutationResponse,
    PlatformAdminUserListResponse,
    PlatformProjectAssignAdminRequest,
    PlatformProjectCreateRequest,
    PlatformProjectCreateResponse,
    PlatformProjectDetailResponse,
    PlatformProjectListResponse,
)
from app.schemas.project import ProjectStatus
from app.schemas.work_package import UtcDatetime
from app.services.audit_service import AuditService
from app.services.invitation_service import InvitationService
from app.services.platform_admin_service import PlatformAdminService

router = APIRouter(prefix="/platform-admin", tags=["platform-admin"])


@router.get(
    "/users",
    response_model=PlatformAdminUserListResponse,
    status_code=status.HTTP_200_OK,
    summary="List active installation users eligible for Project or Platform Admin assignment",
)
def list_installation_users(
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_LIST)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> PlatformAdminUserListResponse:
    return service.list_installation_users(db, auth=auth, search=search, limit=limit)


@router.get(
    "/platform-admins",
    response_model=PlatformAdminListResponse,
    status_code=status.HTTP_200_OK,
    summary="List explicit Platform Administrator assignments",
)
def list_platform_administrators(
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    include_inactive: Annotated[bool, Query()] = False,
) -> PlatformAdminListResponse:
    return service.list_platform_admins(db, auth=auth, include_inactive=include_inactive)


@router.post(
    "/platform-admins",
    response_model=PlatformAdminMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Grant PLATFORM_ADMINISTRATOR to an active installation user",
)
def grant_platform_administrator(
    payload: PlatformAdminAssignRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PlatformAdminMutationResponse:
    return service.grant_platform_admin(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.delete(
    "/platform-admins/{user_id}",
    response_model=PlatformAdminMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke PLATFORM_ADMINISTRATOR while preserving at least one active admin",
)
def revoke_platform_administrator(
    user_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PlatformAdminMutationResponse:
    return service.revoke_platform_admin(
        db,
        auth=auth,
        target_user_id=user_id,
        request_id=request_id,
    )


@router.get(
    "/projects",
    response_model=PlatformProjectListResponse,
    status_code=status.HTTP_200_OK,
    summary="List projects across the InfraPulse installation (Platform Admin only)",
)
def list_installation_projects(
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_LIST)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlatformProjectListResponse:
    return service.list_projects(
        db,
        auth=auth,
        status_filter=status_filter,
        search=search,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/projects",
    response_model=PlatformProjectCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Atomically create a project and assign or invite its initial Project Administrator",
)
def create_installation_project(
    payload: PlatformProjectCreateRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_CREATE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PlatformProjectCreateResponse:
    return service.create_project(
        db,
        auth=auth,
        payload=payload,
        settings=settings,
        request_id=request_id,
    )


@router.get(
    "/projects/{project_id}",
    response_model=PlatformProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve installation-level project overview, administrators, and invitations",
)
def get_installation_project_detail(
    project_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_LIST)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
) -> PlatformProjectDetailResponse:
    return service.get_project_detail(db, auth=auth, project_id=project_id)


@router.post(
    "/projects/{project_id}/admins",
    response_model=PlatformProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign an existing active installation user as PROJECT_ADMINISTRATOR",
)
def assign_project_administrator(
    project_id: Annotated[uuid.UUID, Path()],
    payload: PlatformProjectAssignAdminRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PlatformProjectDetailResponse:
    return service.assign_project_admin(
        db,
        auth=auth,
        project_id=project_id,
        payload=payload,
        request_id=request_id,
    )


@router.get(
    "/projects/{project_id}/finance-approvers",
    response_model=FinanceApproverListResponse,
    status_code=status.HTTP_200_OK,
    summary="List active and historical FINANCE_APPROVER memberships on a project",
)
def list_project_finance_approvers(
    project_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_LIST)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    include_inactive: Annotated[bool, Query()] = True,
) -> FinanceApproverListResponse:
    return service.list_finance_approvers(
        db,
        auth=auth,
        project_id=project_id,
        include_inactive=include_inactive,
    )


@router.post(
    "/projects/{project_id}/finance-approvers",
    response_model=FinanceApproverMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a project-scoped FINANCE_APPROVER (Platform Admin only)",
)
def assign_project_finance_approver(
    project_id: Annotated[uuid.UUID, Path()],
    payload: FinanceApproverAssignRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> FinanceApproverMutationResponse:
    return service.assign_finance_approver(
        db,
        auth=auth,
        project_id=project_id,
        payload=payload,
        request_id=request_id,
    )


@router.delete(
    "/projects/{project_id}/finance-approvers/{user_id}",
    response_model=FinanceApproverMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Soft-deactivate a project-scoped FINANCE_APPROVER (Platform Admin only)",
)
def revoke_project_finance_approver(
    project_id: Annotated[uuid.UUID, Path()],
    user_id: Annotated[uuid.UUID, Path()],
    payload: FinanceApproverRevokeRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> FinanceApproverMutationResponse:
    return service.revoke_finance_approver(
        db,
        auth=auth,
        project_id=project_id,
        target_user_id=user_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/projects/{project_id}/invitations",
    response_model=InvitationIssueResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue a single-use PROJECT_ADMINISTRATOR onboarding invitation",
)
def issue_project_admin_invitation(
    project_id: Annotated[uuid.UUID, Path()],
    payload: InvitationCreateRequest,
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    invitation_service: Annotated[InvitationService, Depends(get_invitation_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> InvitationIssueResponse:
    return invitation_service.issue_project_admin_invitation(
        db,
        auth=auth,
        project_id=project_id,
        payload=payload,
        settings=settings,
        request_id=request_id,
    )


@router.post(
    "/projects/{project_id}/invitations/{invitation_id}/revoke",
    response_model=InvitationRevokeResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke a pending project administrator invitation before acceptance",
)
def revoke_project_admin_invitation(
    project_id: Annotated[uuid.UUID, Path()],
    invitation_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    invitation_service: Annotated[InvitationService, Depends(get_invitation_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> InvitationRevokeResponse:
    return invitation_service.revoke_invitation(
        db,
        auth=auth,
        project_id=project_id,
        invitation_id=invitation_id,
        request_id=request_id,
    )


@router.post(
    "/projects/{project_id}/archive",
    response_model=PlatformProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Archive a project with no open work packages or confirmed reservations",
)
def archive_installation_project(
    project_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PlatformAdminService, Depends(get_platform_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PlatformProjectDetailResponse:
    return service.archive_project(
        db,
        auth=auth,
        project_id=project_id,
        request_id=request_id,
    )


@router.get(
    "/audit-events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="Query sanitized system-level and installation-wide audit events",
)
def list_platform_audit_events(
    auth: Annotated[
        PlatformAuthContext,
        Depends(require_platform_permission(PlatformPermission.PLATFORM_AUDIT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    audit_service: Annotated[AuditService, Depends(get_audit_service)],
    scope: Annotated[Literal["ALL", "PLATFORM_ONLY", "PROJECT"], Query()] = "ALL",
    project_id: Annotated[uuid.UUID | None, Query()] = None,
    action: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    start_date: Annotated[UtcDatetime | None, Query()] = None,
    end_date: Annotated[UtcDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventListResponse:
    return audit_service.list_platform_audit_events(
        db,
        auth=auth,
        scope=scope,
        project_id=project_id,
        action=action,
        actor_id=actor_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )
