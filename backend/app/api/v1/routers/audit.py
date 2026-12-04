"""Read-only project Audit Trail retrieval endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_audit_service,
    get_db_session,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.audit import AuditEventListResponse
from app.schemas.work_package import UtcDatetime
from app.services.audit_service import AuditService

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["audit"],
)


@router.get(
    "/audit-events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="List sanitized project Audit Trail events with deterministic pagination",
)
def list_project_audit_events(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.AUDIT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AuditService, Depends(get_audit_service)],
    work_package_id: Annotated[uuid.UUID | None, Query()] = None,
    action: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    submission_id: Annotated[uuid.UUID | None, Query()] = None,
    start_date: Annotated[UtcDatetime | None, Query()] = None,
    end_date: Annotated[UtcDatetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditEventListResponse:
    return service.list_project_audit_events(
        db,
        auth=auth,
        work_package_id=work_package_id,
        action=action,
        actor_id=actor_id,
        submission_id=submission_id,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
        offset=offset,
    )
