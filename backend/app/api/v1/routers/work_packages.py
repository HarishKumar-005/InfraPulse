"""Project-scoped work-request submission, work-package reads, and reservation endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_request_id,
    get_work_execution_service,
    get_work_request_service,
    require_project_permission,
    require_project_roles,
)
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.schemas.work_package import (
    AssignableEngineersListResponse,
    ReservationCancelRequest,
    ReservationCancelResponse,
    ReservationCheckRequest,
    ReservationCheckResponse,
    ReservationListResponse,
    ReservationStatus,
    WorkPackageAssignEngineerRequest,
    WorkPackageAssignEngineerResponse,
    WorkPackageCreateRequest,
    WorkPackageListResponse,
    WorkPackageRead,
    WorkPackageReserveSlotRequest,
    WorkPackageStatus,
    WorkPackageSubmissionResponse,
    WorkPackageTransitionResponse,
)
from app.services.work_execution_service import WorkExecutionService
from app.services.work_request_service import WorkRequestService

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["work-packages", "reservations"],
)


@router.post(
    "/reservations/check",
    response_model=ReservationCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Advisory 3D reservation conflict preview without persisting records",
)
def check_reservation_availability(
    payload: ReservationCheckRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.CONTRACTOR_SUPERVISOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
) -> ReservationCheckResponse:
    return service.check_reservation_availability(
        db,
        auth=auth,
        payload=payload,
    )


@router.post(
    "/reservations/{reservation_id}/cancel",
    response_model=ReservationCancelResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel an eligible confirmed reservation and its work package atomically",
)
def cancel_reservation(
    reservation_id: uuid.UUID,
    payload: ReservationCancelRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(
            require_project_roles(
                RoleCode.PROJECT_ADMINISTRATOR,
                RoleCode.CONTRACTOR_SUPERVISOR,
            )
        ),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> ReservationCancelResponse:
    return service.cancel_reservation(
        db,
        auth=auth,
        reservation_id=reservation_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/work-packages",
    response_model=WorkPackageSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a contractor work request and run 3D reservation conflict evaluation",
)
def submit_work_package_request(
    payload: WorkPackageCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.CONTRACTOR_SUPERVISOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageSubmissionResponse:
    return service.submit_work_request(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.get(
    "/work-packages",
    response_model=WorkPackageListResponse,
    status_code=status.HTTP_200_OK,
    summary="List authorised project work packages respecting contractor and engineer scope",
)
def list_work_packages(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    status_filter: Annotated[WorkPackageStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> WorkPackageListResponse:
    return service.list_work_packages(
        db,
        auth=auth,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/work-packages/assignable-engineers",
    response_model=AssignableEngineersListResponse,
    status_code=status.HTTP_200_OK,
    summary="List active Field Engineers eligible for work-package assignment",
)
def list_assignable_engineers(
    auth: Annotated[
        ProjectAuthContext,
        Depends(
            require_project_roles(
                RoleCode.PROJECT_ADMINISTRATOR,
                RoleCode.CONTRACTOR_SUPERVISOR,
            )
        ),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    contractor_id: Annotated[uuid.UUID | None, Query()] = None,
) -> AssignableEngineersListResponse:
    return service.list_assignable_engineers(
        db,
        auth=auth,
        contractor_id=contractor_id,
    )


@router.get(
    "/work-packages/{work_package_id}",
    response_model=WorkPackageRead,
    status_code=status.HTTP_200_OK,
    summary="Get an authorised project work package by ID",
)
def get_work_package(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
) -> WorkPackageRead:
    return service.get_work_package(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.post(
    "/work-packages/{work_package_id}/reservation",
    response_model=WorkPackageSubmissionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reserve a non-conflicting schedule slot for an existing REQUESTED work package",
)
def reserve_existing_work_package_slot(
    work_package_id: Annotated[uuid.UUID, Path()],
    payload: WorkPackageReserveSlotRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.CONTRACTOR_SUPERVISOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageSubmissionResponse:
    return service.reserve_existing_work_package(
        db,
        auth=auth,
        work_package_id=work_package_id,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/work-packages/{work_package_id}/assign",
    response_model=WorkPackageAssignEngineerResponse,
    status_code=status.HTTP_200_OK,
    summary="Assign, reassign, or clear a Field Engineer on an authorised work package",
)
def assign_work_package_engineer(
    work_package_id: Annotated[uuid.UUID, Path()],
    payload: WorkPackageAssignEngineerRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(
            require_project_roles(
                RoleCode.PROJECT_ADMINISTRATOR,
                RoleCode.CONTRACTOR_SUPERVISOR,
            )
        ),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageAssignEngineerResponse:
    return service.assign_engineer(
        db,
        auth=auth,
        work_package_id=work_package_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/work-packages/{work_package_id}/start",
    response_model=WorkPackageTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Start execution on an authorised READY_TO_START work package (assigned FE only)",
)
def start_work_package(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.FIELD_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkExecutionService, Depends(get_work_execution_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageTransitionResponse:
    return service.start_work_package(
        db,
        auth=auth,
        work_package_id=work_package_id,
        request_id=request_id,
    )


@router.post(
    "/work-packages/{work_package_id}/submit-for-evidence",
    response_model=WorkPackageTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Mark IN_PROGRESS work completed and transition to EVIDENCE_PENDING (assigned FE only)",
)
def submit_work_package_for_evidence(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.FIELD_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkExecutionService, Depends(get_work_execution_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageTransitionResponse:
    return service.submit_for_evidence(
        db,
        auth=auth,
        work_package_id=work_package_id,
        request_id=request_id,
    )


@router.get(
    "/reservations",
    response_model=ReservationListResponse,
    status_code=status.HTTP_200_OK,
    summary="List reservations scoped to the authorised project",
)
def list_reservations(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.RESERVATION_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[WorkRequestService, Depends(get_work_request_service)],
    status_filter: Annotated[ReservationStatus | None, Query(alias="status")] = None,
    work_package_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReservationListResponse:
    return service.list_reservations(
        db,
        auth=auth,
        status_filter=status_filter,
        work_package_id=work_package_id,
        limit=limit,
        offset=offset,
    )
