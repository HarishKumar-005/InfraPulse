"""Project-scoped contractor roster and shared contractor association endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_contractor_service,
    get_db_session,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.contractor import (
    AttachProjectContractorRequest,
    AvailableContractorSummary,
    ContractorProfileUpdateRequest,
    CreateAndAttachContractorRequest,
    ProjectContractorListResponse,
    ProjectContractorRead,
    ProjectContractorStatusUpdateRequest,
)
from app.services.contractor_service import ContractorService

router = APIRouter(
    prefix="/projects/{project_id}/contractors",
    tags=["contractors"],
)


@router.get(
    "",
    response_model=ProjectContractorListResponse,
    status_code=status.HTTP_200_OK,
    summary="List contractor organisations associated with the project",
)
def list_project_contractors(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.CONTRACTOR_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    include_inactive: Annotated[bool, Query()] = True,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectContractorListResponse:
    return service.list_project_contractors(
        db,
        auth=auth,
        include_inactive=include_inactive,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/available",
    response_model=list[AvailableContractorSummary],
    status_code=status.HTTP_200_OK,
    summary="List globally active contractors available to attach to this project",
)
def list_available_contractors(
    project_id: Annotated[uuid.UUID, Path()],
    _auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[AvailableContractorSummary]:
    contractors = service.list_available_contractors(
        db,
        project_id=project_id,
        limit=limit,
    )
    return [AvailableContractorSummary.model_validate(c) for c in contractors]


@router.post(
    "",
    response_model=ProjectContractorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Attach an existing active global contractor or reactivate its link",
)
def attach_contractor_to_project(
    payload: AttachProjectContractorRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    response: Response,
) -> ProjectContractorRead:
    assoc, created_new = service.attach_existing_contractor(
        db,
        auth=auth,
        contractor_id=payload.contractor_id,
        request_id=request_id,
    )
    response.status_code = (
        status.HTTP_201_CREATED if created_new else status.HTTP_200_OK
    )
    return assoc


@router.post(
    "/create-and-associate",
    response_model=ProjectContractorRead,
    status_code=status.HTTP_201_CREATED,
    summary="Atomically create a canonical global contractor and associate it with the project",
)
def create_and_associate_contractor(
    payload: CreateAndAttachContractorRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectContractorRead:
    return service.create_and_associate_contractor(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/{contractor_id}",
    response_model=ProjectContractorRead,
    status_code=status.HTTP_200_OK,
    summary="Deactivate or reactivate a contractor's participation in this project",
)
def update_project_contractor_status(
    contractor_id: Annotated[uuid.UUID, Path()],
    payload: ProjectContractorStatusUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectContractorRead:
    return service.set_association_active(
        db,
        auth=auth,
        contractor_id=contractor_id,
        is_active=payload.is_active,
        request_id=request_id,
    )


@router.delete(
    "/{contractor_id}",
    response_model=ProjectContractorRead,
    status_code=status.HTTP_200_OK,
    summary="Soft-deactivate a contractor's association with this project",
)
def deactivate_project_contractor(
    contractor_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectContractorRead:
    return service.set_association_active(
        db,
        auth=auth,
        contractor_id=contractor_id,
        is_active=False,
        request_id=request_id,
    )


@router.patch(
    "/{contractor_id}/profile",
    response_model=ProjectContractorRead,
    status_code=status.HTTP_200_OK,
    summary="Update global contractor profile only when exclusively associated with this project",
)
def update_exclusive_contractor_profile(
    contractor_id: Annotated[uuid.UUID, Path()],
    payload: ContractorProfileUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ContractorService, Depends(get_contractor_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ProjectContractorRead:
    return service.update_exclusive_contractor_profile(
        db,
        auth=auth,
        contractor_id=contractor_id,
        payload=payload,
        request_id=request_id,
    )
