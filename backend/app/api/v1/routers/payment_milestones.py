"""Payment Phase 1 milestone authorization endpoints (non-custodial, INR-only)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, Depends, Header, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_evidence_service,
    get_payment_milestone_service,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.payment_milestone import (
    AuthorizeMilestonePayload,
    CancelMilestoneRequest,
    ContractualVerificationRequest,
    ManualHoldRequest,
    PaymentMilestoneCreateRequest,
    PaymentMilestoneDetailResponse,
    PaymentMilestoneEvaluationResponse,
    PaymentMilestoneListResponse,
    PaymentMilestoneRead,
    PaymentMilestoneStatus,
    PaymentMilestoneTransitionResponse,
    PaymentMilestoneUpdateRequest,
    PaymentMilestoneWorkPackageLinkRequest,
    RequestAuthorizationPayload,
)
from app.services.evidence_service import EvidenceService
from app.services.payment_milestone_service import PaymentMilestoneService

router = APIRouter(
    prefix="/projects/{project_id}/payment-milestones",
    tags=["payment-milestones"],
)


@router.get(
    "",
    response_model=PaymentMilestoneListResponse,
    status_code=status.HTTP_200_OK,
    summary="List payment milestones within project (and contractor) scope",
)
def list_payment_milestones(
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    status_filter: Annotated[PaymentMilestoneStatus | None, Query(alias="status")] = None,
    contractor_id: Annotated[uuid.UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaymentMilestoneListResponse:
    return service.list_milestones(
        db,
        auth=auth,
        status_filter=status_filter,
        contractor_id=contractor_id,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_201_CREATED,
    summary="Create a non-custodial payment milestone (PROJECT_ADMINISTRATOR only)",
)
def create_payment_milestone(
    payload: PaymentMilestoneCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.create_milestone(
        db,
        auth=auth,
        payload=payload,
        request_id=request_id,
    )


@router.get(
    "/{milestone_id}",
    response_model=PaymentMilestoneDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get milestone-scoped review detail including QA, evidence metadata, and events",
)
def get_payment_milestone_detail(
    milestone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
) -> PaymentMilestoneDetailResponse:
    return service.get_milestone_detail(
        db,
        auth=auth,
        milestone_id=milestone_id,
    )


@router.patch(
    "/{milestone_id}",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Update milestone metadata or INR financial terms before authorization request",
)
def update_payment_milestone(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: PaymentMilestoneUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.update_milestone(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/work-packages",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Bind a mandatory Work Package to the milestone (PROJECT_ADMINISTRATOR only)",
)
def link_milestone_work_package(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: PaymentMilestoneWorkPackageLinkRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.link_work_package(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.delete(
    "/{milestone_id}/work-packages/{work_package_id}",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Deactivate a milestone Work Package binding while preserving history",
)
def unlink_milestone_work_package(
    milestone_id: Annotated[uuid.UUID, Path()],
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.unlink_work_package(
        db,
        auth=auth,
        milestone_id=milestone_id,
        work_package_id=work_package_id,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/contractual-verification",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Record explicit Project Administrator attestation of contractual conditions",
)
def verify_milestone_contractual_conditions(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: ContractualVerificationRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.verify_contractual_conditions(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/evaluate",
    response_model=PaymentMilestoneEvaluationResponse,
    status_code=status.HTTP_200_OK,
    summary="Run deterministic milestone eligibility evaluation (PA / FINANCE_APPROVER only)",
)
def evaluate_payment_milestone(
    milestone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_EVALUATE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneEvaluationResponse:
    return service.evaluate_eligibility(
        db,
        auth=auth,
        milestone_id=milestone_id,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/hold",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Apply a manual compliance hold (payment:hold — PA / FINANCE_APPROVER only)",
)
def apply_milestone_manual_hold(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: ManualHoldRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_HOLD)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.apply_manual_hold(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/hold/clear",
    response_model=PaymentMilestoneRead,
    status_code=status.HTTP_200_OK,
    summary="Clear an active manual compliance hold and re-evaluate all eligibility rules",
)
def clear_milestone_manual_hold(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: ManualHoldRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_HOLD)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneRead:
    return service.clear_manual_hold(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/request-authorization",
    response_model=PaymentMilestoneTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Request internal payment authorization (owning CONTRACTOR_SUPERVISOR only)",
)
def request_milestone_authorization(
    milestone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_REQUEST_AUTH)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    payload: Annotated[RequestAuthorizationPayload | None, Body()] = None,
) -> PaymentMilestoneTransitionResponse:
    return service.request_authorization(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload or RequestAuthorizationPayload(),
        idempotency_key=idempotency_key,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/authorize",
    response_model=PaymentMilestoneTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Authorize milestone internally (FINANCE_APPROVER only; non-settlement)",
)
def authorize_payment_milestone(
    milestone_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    payload: Annotated[AuthorizeMilestonePayload | None, Body()] = None,
) -> PaymentMilestoneTransitionResponse:
    return service.authorize_milestone(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload or AuthorizeMilestonePayload(),
        idempotency_key=idempotency_key,
        request_id=request_id,
    )


@router.post(
    "/{milestone_id}/cancel",
    response_model=PaymentMilestoneTransitionResponse,
    status_code=status.HTTP_200_OK,
    summary="Cancel a pre-AUTHORIZED milestone and release active WP bindings",
)
def cancel_payment_milestone(
    milestone_id: Annotated[uuid.UUID, Path()],
    payload: CancelMilestoneRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_CANCEL)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> PaymentMilestoneTransitionResponse:
    return service.cancel_milestone(
        db,
        auth=auth,
        milestone_id=milestone_id,
        payload=payload,
        request_id=request_id,
    )


@router.get(
    "/{milestone_id}/evidence/{evidence_id}/content",
    status_code=status.HTTP_200_OK,
    summary="Fetch frozen evidence photo linked to this milestone (least-privilege)",
)
def download_milestone_evidence_content(
    milestone_id: Annotated[uuid.UUID, Path()],
    evidence_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PAYMENT_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentMilestoneService, Depends(get_payment_milestone_service)],
    evidence_service: Annotated[EvidenceService, Depends(get_evidence_service)],
) -> Response:
    raw_bytes, media_type, safe_filename, sha256_hex = (
        service.download_milestone_evidence_content(
            db,
            auth=auth,
            milestone_id=milestone_id,
            evidence_id=evidence_id,
            evidence_service=evidence_service,
        )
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
