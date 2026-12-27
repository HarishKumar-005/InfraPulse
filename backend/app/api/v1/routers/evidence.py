"""Evidence checklist, upload, integrity-checked retrieval, and inspection gate endpoints."""

from __future__ import annotations

import hashlib
import uuid
from typing import Annotated

import httpx
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    File,
    Form,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from app.ai.services.inspection_service import AIInspectionService
from app.api.v1.dependencies import (
    get_ai_inspection_service,
    get_app_settings,
    get_checklist_admin_service,
    get_db_session,
    get_evidence_service,
    get_gemini_client,
    get_geofence_service,
    get_http_client,
    get_request_id,
    require_project_permission,
    require_project_roles,
)
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.db.session import get_session_factory
from app.schemas.capture import Receipt, SessionInfo, Start
from app.schemas.evidence import (
    ActivityEvidenceChecklistConfigResponse,
    EvidenceGeofenceEvaluationResponse,
    EvidenceRequirementMutationResponse,
    EvidenceUploadResponse,
    GeofenceReevaluateRequest,
    ProjectEvidenceRequirementCreateRequest,
    ProjectEvidenceRequirementUpdateRequest,
    ReopenForReworkRequest,
    WorkPackageEvidenceChecklistResponse,
    WorkPackageInspectionSubmissionResponse,
    WorkPackageInspectionTimelineResponse,
    WorkPackageReopenResponse,
    WorkPackageSubmissionHistoryResponse,
)
from app.services.capture_service import Capture, error
from app.services.capture_upload import submit
from app.services.checklist_admin_service import ChecklistAdminService
from app.services.evidence_service import EvidenceService
from app.services.geofence_service import GeofenceService
from app.storage.image_processor import ImageValidationError, read_upload_bounded

router = APIRouter(
    prefix="/projects/{project_id}",
    tags=["evidence"],
)


def capture_service(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[ProjectAuthContext, Depends(require_project_roles(RoleCode.FIELD_ENGINEER))],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> Capture:
    return Capture(db, auth, work_package_id, settings.FIELD_CAPTURE, request_id, service)


@router.post("/work-packages/{work_package_id}/capture-sessions", status_code=201)
def issue_capture(
    body: Start,
    response: Response,
    capture: Annotated[Capture, Depends(capture_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> SessionInfo:
    response.headers["Cache-Control"] = "private, no-store"
    return capture.issue(body, settings.MAX_UPLOAD_BYTES)


@router.get("/work-packages/{work_package_id}/capture-sessions/{session_id}")
def capture_status(
    session_id: uuid.UUID, response: Response, capture: Annotated[Capture, Depends(capture_service)]
) -> Receipt:
    response.headers["Cache-Control"] = "private, no-store"
    return capture.receipt(session_id)


@router.delete("/work-packages/{work_package_id}/capture-sessions/{session_id}")
def cancel_capture(
    session_id: uuid.UUID, capture: Annotated[Capture, Depends(capture_service)]
) -> Receipt:
    return capture.receipt(session_id, cancel=True)


@router.get(
    "/work-packages/{work_package_id}/evidence/checklist",
    response_model=WorkPackageEvidenceChecklistResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve activity evidence requirements and server-calculated checklist state",
)
def get_work_package_evidence_checklist(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> WorkPackageEvidenceChecklistResponse:
    result = service.get_checklist(
        db,
        auth=auth,
        work_package_id=work_package_id,
        policy=settings.FIELD_CAPTURE,
    )
    if settings.FIELD_CAPTURE.active(auth.project_id):
        result.capture_policy = settings.FIELD_CAPTURE.public()
    return result


@router.post(
    "/work-packages/{work_package_id}/evidence",
    response_model=EvidenceUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and normalize photo evidence to private SeaweedFS storage (assigned FE only)",
)
async def upload_work_package_evidence(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.FIELD_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    requirement_id: Annotated[uuid.UUID, Form(...)],
    file: Annotated[UploadFile, File(...)],
    location_metadata: Annotated[str | None, Form()] = None,
    capture_envelope: Annotated[str | None, Form()] = None,
    integrity_token: Annotated[str | None, Form()] = None,
) -> EvidenceUploadResponse:
    digest = hashlib.sha256()
    try:
        raw_bytes = await read_upload_bounded(
            file,
            max_bytes=settings.MAX_UPLOAD_BYTES,
            on_chunk=digest.update if capture_envelope else None,
        )
    except ImageValidationError as exc:
        raise AppError(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
        ) from exc
    finally:
        await file.close()

    policy = settings.FIELD_CAPTURE
    if capture_envelope:
        if location_metadata or not policy.active(auth.project_id):
            raise error("INVALID_CAPTURE_MODE")
        capture = Capture(db, auth, work_package_id, policy, request_id, service)
        result = await run_in_threadpool(
            submit,
            capture,
            requirement_id,
            raw_bytes,
            file.content_type,
            digest.hexdigest(),
            capture_envelope,
            integrity_token,
            settings,
        )
        result.checklist.capture_policy = policy.public()
        return result
    if integrity_token or (policy.active(auth.project_id) and policy.session_required):
        raise error("CAPTURE_REQUIRED", "Use Capture on site for this project.")
    result = await run_in_threadpool(
        service.upload_evidence,
        db,
        auth=auth,
        work_package_id=work_package_id,
        requirement_id=requirement_id,
        raw_bytes=raw_bytes,
        declared_content_type=file.content_type,
        raw_filename=file.filename,
        settings=settings,
        raw_location_metadata=location_metadata,
        request_id=request_id,
    )
    if policy.active(auth.project_id):
        result.checklist.capture_policy = policy.public()
    return result


@router.get(
    "/evidence/{evidence_id}/content",
    status_code=status.HTTP_200_OK,
    summary="Fetch normalised evidence image after RBAC and SHA-256 integrity check",
)
def download_evidence_content(
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> Response:
    raw_bytes, media_type, safe_filename, sha256_hex = service.download_evidence_content(
        db,
        auth=auth,
        evidence_id=evidence_id,
    )
    header_filename = safe_filename.replace('"', "").replace("\r", "").replace("\n", "")
    return Response(
        content=raw_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{header_filename}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
            "ETag": f'"{sha256_hex}"',
        },
    )


@router.get(
    "/evidence/{evidence_id}/geofence",
    response_model=EvidenceGeofenceEvaluationResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect persisted advisory PostGIS geofence status and evaluation history",
)
def get_evidence_geofence_status(
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    geofence_service: Annotated[GeofenceService, Depends(get_geofence_service)],
) -> EvidenceGeofenceEvaluationResponse:
    return geofence_service.get_geofence_history(
        db,
        auth=auth,
        evidence_id=evidence_id,
    )


@router.post(
    "/evidence/{evidence_id}/geofence/re-evaluate",
    response_model=EvidenceGeofenceEvaluationResponse,
    status_code=status.HTTP_200_OK,
    summary="Re-evaluate evidence location against current assigned work zone (PA/QI only)",
)
def re_evaluate_evidence_geofence(
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.PROJECT_ADMINISTRATOR, RoleCode.QUALITY_INSPECTOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    geofence_service: Annotated[GeofenceService, Depends(get_geofence_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    payload: Annotated[GeofenceReevaluateRequest | None, Body()] = None,
) -> EvidenceGeofenceEvaluationResponse:
    _ = payload
    return geofence_service.re_evaluate_evidence(
        db,
        auth=auth,
        evidence_id=evidence_id,
        settings=settings,
        request_id=request_id,
    )


@router.post(
    "/work-packages/{work_package_id}/submit-for-inspection",
    response_model=WorkPackageInspectionSubmissionResponse,
    status_code=status.HTTP_200_OK,
    summary="Verify complete mandatory evidence checklist and transition to UNDER_INSPECTION",
)
async def submit_work_package_for_inspection(
    work_package_id: Annotated[uuid.UUID, Path()],
    background_tasks: BackgroundTasks,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.FIELD_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    ai_service: Annotated[AIInspectionService, Depends(get_ai_inspection_service)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    http_client: Annotated[httpx.AsyncClient | None, Depends(get_http_client)],
    gemini_client: Annotated[object | None, Depends(get_gemini_client)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> WorkPackageInspectionSubmissionResponse:
    result = await run_in_threadpool(
        service.submit_for_inspection,
        db,
        policy=settings.FIELD_CAPTURE,
        auth=auth,
        work_package_id=work_package_id,
        request_id=request_id,
    )
    if (
        settings.AI_INSPECTION_ENABLED
        and result.mutation_status == "SUBMITTED_FOR_INSPECTION"
        and result.submission_id is not None
    ):
        bind = db.get_bind()
        target_bind = getattr(bind, "engine", bind)
        session_factory = (
            sessionmaker(
                bind=target_bind,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
            )
            if target_bind is not None
            else get_session_factory()
        )
        background_tasks.add_task(
            ai_service.screen_submission_evidence_background,
            session_factory=session_factory,
            auth=auth,
            work_package_id=work_package_id,
            submission_id=result.submission_id,
            settings=settings,
            http_client=http_client,
            gemini_client=gemini_client,
            http_request_id=request_id,
        )
        return result.model_copy(update={"ai_screening_queued": True})
    return result


@router.get(
    "/work-packages/{work_package_id}/evidence/history",
    response_model=WorkPackageSubmissionHistoryResponse,
    status_code=status.HTTP_200_OK,
    summary="List chronological evidence submission cycles and linked human decisions",
)
def list_work_package_submission_history(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> WorkPackageSubmissionHistoryResponse:
    return service.get_submission_history(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.get(
    "/work-packages/{work_package_id}/inspection-timeline",
    response_model=WorkPackageInspectionTimelineResponse,
    status_code=status.HTTP_200_OK,
    summary="List chronological persisted inspection timeline entries for one work package",
)
def get_work_package_inspection_timeline(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.EVIDENCE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> WorkPackageInspectionTimelineResponse:
    return service.get_inspection_timeline(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.post(
    "/work-packages/{work_package_id}/reopen-for-rework",
    response_model=WorkPackageReopenResponse,
    status_code=status.HTTP_200_OK,
    summary="Supersede REWORK_REQUIRED submission and start fresh DRAFT cycle (assigned FE only)",
)
def reopen_work_package_for_rework(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.FIELD_ENGINEER)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[EvidenceService, Depends(get_evidence_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    payload: Annotated[ReopenForReworkRequest | None, Body()] = None,
) -> WorkPackageReopenResponse:
    return service.reopen_for_rework(
        db,
        auth=auth,
        work_package_id=work_package_id,
        payload=payload,
        request_id=request_id,
    )


@router.get(
    "/activities/{activity_type_id}/evidence-requirements",
    response_model=ActivityEvidenceChecklistConfigResponse,
    status_code=status.HTTP_200_OK,
    summary="List inherited global baseline, project overrides/additions, and effective checklist",
)
def get_activity_evidence_requirements(
    activity_type_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ChecklistAdminService, Depends(get_checklist_admin_service)],
    include_inactive: Annotated[bool, Query()] = False,
) -> ActivityEvidenceChecklistConfigResponse:
    return service.get_activity_checklist_config(
        db,
        auth=auth,
        activity_type_id=activity_type_id,
        include_inactive=include_inactive,
    )


@router.post(
    "/activities/{activity_type_id}/evidence-requirements",
    response_model=EvidenceRequirementMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a project-specific evidence requirement or baseline override (PA only)",
)
def create_project_evidence_requirement(
    activity_type_id: Annotated[uuid.UUID, Path()],
    payload: ProjectEvidenceRequirementCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.PROJECT_ADMINISTRATOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ChecklistAdminService, Depends(get_checklist_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> EvidenceRequirementMutationResponse:
    return service.create_project_requirement(
        db,
        auth=auth,
        activity_type_id=activity_type_id,
        payload=payload,
        request_id=request_id,
    )


@router.patch(
    "/evidence-requirements/{requirement_id}",
    response_model=EvidenceRequirementMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Edit or toggle a project-specific evidence requirement (PA only)",
)
def update_project_evidence_requirement(
    requirement_id: Annotated[uuid.UUID, Path()],
    payload: ProjectEvidenceRequirementUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.PROJECT_ADMINISTRATOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ChecklistAdminService, Depends(get_checklist_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> EvidenceRequirementMutationResponse:
    return service.update_project_requirement(
        db,
        auth=auth,
        requirement_id=requirement_id,
        payload=payload,
        request_id=request_id,
    )


@router.delete(
    "/evidence-requirements/{requirement_id}",
    response_model=EvidenceRequirementMutationResponse,
    status_code=status.HTTP_200_OK,
    summary="Soft-deactivate a project-specific evidence requirement (PA only)",
)
def deactivate_project_evidence_requirement(
    requirement_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_roles(RoleCode.PROJECT_ADMINISTRATOR)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[ChecklistAdminService, Depends(get_checklist_admin_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> EvidenceRequirementMutationResponse:
    return service.deactivate_project_requirement(
        db,
        auth=auth,
        requirement_id=requirement_id,
        request_id=request_id,
    )
