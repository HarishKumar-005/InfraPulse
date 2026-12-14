"""Project listing, detail, metadata update, and archival endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_current_user,
    get_db_session,
    get_project_membership,
    get_project_service,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.models.user import User
from app.schemas.project import (
    ProjectDetailResponse,
    ProjectListResponse,
    ProjectStatus,
    ProjectUpdateRequest,
    ProjectZoneMode,
    ZoneModeSwitchRequest,
    ZoneModeSwitchResponse,
    ZoneModeSwitchValidationResponse,
)
from app.services.project_service import ProjectService

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get(
    "",
    response_model=ProjectListResponse,
    status_code=status.HTTP_200_OK,
    summary="List projects where the authenticated user holds an active membership",
)
def list_projects(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    status_filter: Annotated[ProjectStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectListResponse:
    return service.list_accessible_projects(
        db,
        user=current_user,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Return authorised project detail summary for an active member",
)
def get_project(
    auth: Annotated[ProjectAuthContext, Depends(get_project_membership)],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ProjectDetailResponse:
    return service.get_project_detail(db, auth=auth)


@router.patch(
    "/{project_id}",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update permitted project metadata (PROJECT_ADMINISTRATOR only)",
)
def update_project(
    payload: ProjectUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectDetailResponse:
    return service.update_project(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{project_id}/archive",
    response_model=ProjectDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Safely archive a project when no active work remains",
)
def archive_project(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectDetailResponse:
    return service.archive_project(db, auth=auth, request_id=request_id)


@router.get(
    "/{project_id}/zone-mode/validate",
    response_model=ZoneModeSwitchValidationResponse,
    status_code=status.HTTP_200_OK,
    summary="Validate switching a project between DYNAMIC and STATIC zone modes",
)
def validate_project_zone_mode_switch(
    target_mode: Annotated[ProjectZoneMode, Query()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
) -> ZoneModeSwitchValidationResponse:
    return service.validate_zone_mode_switch(
        db,
        auth=auth,
        target_mode=target_mode,
    )


@router.patch(
    "/{project_id}/zone-mode",
    response_model=ZoneModeSwitchResponse,
    status_code=status.HTTP_200_OK,
    summary="Switch project zone-management mode (DYNAMIC <-> STATIC) preserving both datasets",
)
def switch_project_zone_mode(
    payload: ZoneModeSwitchRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ProjectService, Depends(get_project_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ZoneModeSwitchResponse:
    return service.switch_zone_mode(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )
