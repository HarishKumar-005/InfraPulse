"""Project-scoped activity catalogue and compatibility rule endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_activity_compatibility_service,
    get_db_session,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.activity_compatibility import (
    ActivityCompatibilityDeleteResponse,
    ActivityCompatibilityImpactResponse,
    ActivityCompatibilityListResponse,
    ActivityCompatibilityUpsertRequest,
    ActivityCompatibilityUpsertResponse,
    ProjectActivitiesListResponse,
)
from app.services.activity_compatibility_service import ActivityCompatibilityService

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["activities"],
)


@router.get(
    "/activities",
    response_model=ProjectActivitiesListResponse,
    status_code=status.HTTP_200_OK,
    summary="List the effective activity catalogue available to the project",
)
def list_project_activities(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[
        ActivityCompatibilityService,
        Depends(get_activity_compatibility_service),
    ],
    include_inactive: Annotated[bool, Query()] = False,
) -> ProjectActivitiesListResponse:
    return service.list_project_activities(
        db,
        auth=auth,
        include_inactive=include_inactive,
    )


@router.get(
    "/activity-compatibility",
    response_model=ActivityCompatibilityListResponse,
    status_code=status.HTTP_200_OK,
    summary="List configured activity compatibility rules for the project",
)
def list_activity_compatibility_rules(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[
        ActivityCompatibilityService,
        Depends(get_activity_compatibility_service),
    ],
) -> ActivityCompatibilityListResponse:
    return service.list_compatibility_rules(db, auth=auth)


@router.get(
    "/activity-compatibility/{activity_a_id}/{activity_b_id}/impact",
    response_model=ActivityCompatibilityImpactResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect existing overlapping confirmed reservations for an activity pair",
)
def get_activity_compatibility_impact(
    activity_a_id: Annotated[uuid.UUID, Path()],
    activity_b_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[
        ActivityCompatibilityService,
        Depends(get_activity_compatibility_service),
    ],
) -> ActivityCompatibilityImpactResponse:
    return service.assess_pair_impact(
        db,
        auth=auth,
        activity_a_id=activity_a_id,
        activity_b_id=activity_b_id,
    )


@router.put(
    "/activity-compatibility/{activity_a_id}/{activity_b_id}",
    response_model=ActivityCompatibilityUpsertResponse,
    status_code=status.HTTP_200_OK,
    summary="Idempotently configure a symmetric activity compatibility rule (PA only)",
)
def upsert_activity_compatibility_rule(
    activity_a_id: Annotated[uuid.UUID, Path()],
    activity_b_id: Annotated[uuid.UUID, Path()],
    payload: ActivityCompatibilityUpsertRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[
        ActivityCompatibilityService,
        Depends(get_activity_compatibility_service),
    ],
    request_id: Annotated[str | None, Depends(get_request_id)],
    response: Response,
) -> ActivityCompatibilityUpsertResponse:
    result, created_new = service.upsert_compatibility_rule(
        db,
        auth=auth,
        activity_a_id=activity_a_id,
        activity_b_id=activity_b_id,
        payload=payload,
        request_id=request_id,
    )
    response.status_code = (
        status.HTTP_201_CREATED if created_new else status.HTTP_200_OK
    )
    return result


@router.delete(
    "/activity-compatibility/{activity_a_id}/{activity_b_id}",
    response_model=ActivityCompatibilityDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Remove a configured project activity compatibility rule (PA only)",
)
def delete_activity_compatibility_rule(
    activity_a_id: Annotated[uuid.UUID, Path()],
    activity_b_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[
        ActivityCompatibilityService,
        Depends(get_activity_compatibility_service),
    ],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ActivityCompatibilityDeleteResponse:
    return service.delete_compatibility_rule(
        db,
        auth=auth,
        activity_a_id=activity_a_id,
        activity_b_id=activity_b_id,
        request_id=request_id,
    )
