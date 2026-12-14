"""Project-scoped predefined immutable StaticZone API (/projects/{project_id}/static-zones)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_request_id,
    get_static_zone_service,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.static_zone import (
    StaticZoneActivationRequest,
    StaticZoneCreateRequest,
    StaticZoneListResponse,
    StaticZoneRead,
)
from app.services.static_zone_service import StaticZoneService

router = APIRouter(
    prefix="/projects/{project_id}/static-zones",
    tags=["static-zones"],
)


@router.get(
    "",
    response_model=StaticZoneListResponse,
    status_code=status.HTTP_200_OK,
    summary="List predefined immutable StaticZones for inspection in any project mode",
)
def list_static_zones(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[StaticZoneService, Depends(get_static_zone_service)],
    active_only: Annotated[bool | None, Query()] = None,
) -> StaticZoneListResponse:
    return service.list_static_zones(db, auth=auth, active_only=active_only)


@router.post(
    "",
    response_model=StaticZoneRead,
    status_code=status.HTTP_201_CREATED,
    summary="Register a predefined, boundary-immutable StaticZone (even while in DYNAMIC mode)",
)
def register_static_zone(
    payload: StaticZoneCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[StaticZoneService, Depends(get_static_zone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> StaticZoneRead:
    return service.register_static_zone(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/{static_zone_id}/activation",
    response_model=StaticZoneRead,
    status_code=status.HTTP_200_OK,
    summary="Activate or deactivate a StaticZone without altering its fixed polygon boundary",
)
def set_static_zone_activation(
    static_zone_id: Annotated[uuid.UUID, Path()],
    payload: StaticZoneActivationRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[StaticZoneService, Depends(get_static_zone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> StaticZoneRead:
    return service.set_static_zone_activation(
        db,
        auth=auth,
        static_zone_id=static_zone_id,
        payload=payload,
        request_id=request_id,
    )
