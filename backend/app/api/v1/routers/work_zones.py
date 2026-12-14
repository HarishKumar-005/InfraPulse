"""Project-scoped geospatial work-zone API (/projects/{project_id}/work-zones)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_request_id,
    get_work_zone_service,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.work_zone import (
    ProximityAnalysisRequest,
    ProximityAnalysisResponse,
    SpatialAnalysisRequest,
    SpatialAnalysisResponse,
    WorkZoneCreateRequest,
    WorkZoneFeature,
    WorkZoneFeatureCollection,
    WorkZoneStatus,
    WorkZoneStatusTransitionRequest,
    WorkZoneUpdateRequest,
    ZoneMode,
)
from app.services.work_zone_service import WorkZoneService

router = APIRouter(
    prefix="/projects/{project_id}/work-zones",
    tags=["work-zones"],
)


@router.get(
    "",
    response_model=WorkZoneFeatureCollection,
    status_code=status.HTTP_200_OK,
    summary="List project zones as a GeoJSON FeatureCollection for the active or inspected mode",
)
def list_work_zones(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    status_filter: Annotated[WorkZoneStatus | None, Query(alias="status")] = None,
    bbox: Annotated[str | None, Query()] = None,
    mode: Annotated[ZoneMode | None, Query()] = None,
) -> WorkZoneFeatureCollection:
    return service.list_work_zones(
        db,
        auth=auth,
        status_filter=status_filter,
        raw_bbox=bbox,
        requested_mode=mode,
    )


@router.get(
    "/{zone_id}",
    response_model=WorkZoneFeature,
    status_code=status.HTTP_200_OK,
    summary="Get a single Dynamic or Static zone as a GeoJSON Feature",
)
def get_work_zone(
    zone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    mode: Annotated[ZoneMode | None, Query()] = None,
) -> WorkZoneFeature:
    return service.get_work_zone(
        db,
        auth=auth,
        zone_id=zone_id,
        requested_mode=mode,
    )


@router.post(
    "",
    response_model=WorkZoneFeature,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new DRAFT work zone with PostGIS-validated MultiPolygon SRID 4326 geometry",
)
def create_work_zone(
    payload: WorkZoneCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkZoneFeature:
    return service.create_work_zone(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/{zone_id}",
    response_model=WorkZoneFeature,
    status_code=status.HTTP_200_OK,
    summary="Update name or geometry of an editable DRAFT work zone",
)
def update_work_zone(
    zone_id: Annotated[uuid.UUID, Path()],
    payload: WorkZoneUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkZoneFeature:
    return service.update_work_zone(
        db,
        auth=auth,
        zone_id=zone_id,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/{zone_id}/status",
    response_model=WorkZoneFeature,
    status_code=status.HTTP_200_OK,
    summary="Transition work-zone lifecycle state (ACTIVE, SUSPENDED, ARCHIVED)",
)
def transition_work_zone_status(
    zone_id: Annotated[uuid.UUID, Path()],
    payload: WorkZoneStatusTransitionRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkZoneFeature:
    return service.transition_work_zone_status(
        db,
        auth=auth,
        zone_id=zone_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{zone_id}/spatial-analysis",
    response_model=SpatialAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze GIS-03 spatial relationships and overlap areas against same-mode zones",
)
def run_spatial_analysis(
    zone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    payload: Annotated[SpatialAnalysisRequest | None, Body()] = None,
    mode: Annotated[ZoneMode | None, Query()] = None,
) -> SpatialAnalysisResponse:
    return service.analyze_spatial_relationships(
        db,
        auth=auth,
        zone_id=zone_id,
        payload=payload or SpatialAnalysisRequest(),
        requested_mode=mode,
    )


@router.post(
    "/{zone_id}/proximity-analysis",
    response_model=ProximityAnalysisResponse,
    status_code=status.HTTP_200_OK,
    summary="Analyze GIS-04 proximity search, boundary-to-boundary distance, and temporary buffer",
)
def run_proximity_analysis(
    zone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_ZONE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkZoneService, Depends(get_work_zone_service)],
    payload: Annotated[ProximityAnalysisRequest | None, Body()] = None,
    mode: Annotated[ZoneMode | None, Query()] = None,
) -> ProximityAnalysisResponse:
    return service.analyze_proximity(
        db,
        auth=auth,
        zone_id=zone_id,
        payload=payload or ProximityAnalysisRequest(),
        requested_mode=mode,
    )
