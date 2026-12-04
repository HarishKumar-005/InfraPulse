"""Authoritative Quality Inspector human decision and inspection ledger endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_human_inspection_service,
    get_request_id,
    require_project_permission,
    require_project_roles,
)
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.schemas.inspection import (
    HumanDecisionRequest,
    WorkPackageInspectionDecisionHistoryResponse,
    WorkPackageInspectionDecisionResponse,
)
from app.services.human_inspection_service import HumanInspectionService

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["inspection"],
)


@router.get(
    "/work-packages/{work_package_id}/inspection-decisions",
    response_model=WorkPackageInspectionDecisionHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="Read recorded human inspection decisions for an authorized work package",
)
def list_work_package_inspection_decisions(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[HumanInspectionService, Depends(get_human_inspection_service)],
) -> WorkPackageInspectionDecisionHistoryResponse:
    return service.list_decisions_for_work_package(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.post(
    "/work-packages/{work_package_id}/inspection-decision",
    response_model=WorkPackageInspectionDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Record QUALITY_INSPECTOR ACCEPTED or REWORK_REQUIRED decision atomically",
)
def record_work_package_inspection_decision(
    work_package_id: Annotated[uuid.UUID, Path()],
    payload: HumanDecisionRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.QUALITY_INSPECTOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[HumanInspectionService, Depends(get_human_inspection_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageInspectionDecisionResponse:
    return service.record_decision(
        db,
        auth=auth,
        work_package_id=work_package_id,
        payload=payload,
        request_id=request_id,
    )
