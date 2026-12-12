"""Advisory AI evidence inspection screening and history endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Body, Depends, Path, status
from sqlalchemy.orm import Session

from app.ai.services.inspection_service import AIInspectionService
from app.api.v1.dependencies import (
    get_ai_inspection_service,
    get_app_settings,
    get_db_session,
    get_http_client,
    get_request_id,
    require_project_permission,
)
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.ai_inspection import (
    AIScreeningExecutionResponse,
    AIScreeningHistoryResponse,
    AIScreeningTriggerRequest,
)

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["ai-inspection"],
)


@router.post(
    "/evidence/{evidence_id}/ai-screening",
    response_model=AIScreeningExecutionResponse,
    status_code=status.HTTP_200_OK,
    summary="Trigger explicit advisory AI visual screening for an evidence photo",
)
async def trigger_evidence_ai_screening(
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.AI_SCREENING_RUN)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AIInspectionService, Depends(get_ai_inspection_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    http_client: Annotated[httpx.AsyncClient | None, Depends(get_http_client)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    payload: Annotated[AIScreeningTriggerRequest | None, Body()] = None,
) -> AIScreeningExecutionResponse:
    _ = payload
    return await service.trigger_screening(
        db,
        auth=auth,
        evidence_id=evidence_id,
        settings=settings,
        http_client=http_client,
        http_request_id=request_id,
    )


@router.get(
    "/evidence/{evidence_id}/ai-screening",
    response_model=AIScreeningHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List deterministic advisory AI visual screening history for an evidence photo",
)
def get_evidence_ai_screening_history(
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[AIInspectionService, Depends(get_ai_inspection_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AIScreeningHistoryResponse:
    return service.list_screening_history(
        db,
        auth=auth,
        evidence_id=evidence_id,
        settings=settings,
    )
