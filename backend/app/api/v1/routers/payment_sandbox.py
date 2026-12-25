"""Hardened sandbox-only Payment Phase 2 API routes (fail-closed when disabled)."""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_app_settings,
    get_db_session,
    get_request_id,
    require_project_permission,
)
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.payment_execution import (
    SandboxExceptionResolveRequest,
    SandboxExecutionEventRead,
    SandboxInstructionCreateRequest,
    SandboxInstructionRead,
    SandboxInstructionReversalRequest,
    SandboxOnboardingInitiateRequest,
    SandboxOnboardingRead,
    SandboxOnboardingRefreshRequest,
    SandboxOutboxJobRead,
    SandboxReconciliationRecordRead,
    SandboxReconciliationRunRequest,
    SandboxReconciliationSummaryResponse,
    SandboxWebhookReceiptRead,
)
from app.services.payment_execution_service import PaymentExecutionService

router = APIRouter(tags=["payment-sandbox"])


def get_payment_execution_service(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> PaymentExecutionService:
    return PaymentExecutionService(settings=settings)


@router.get(
    "/projects/{project_id}/payment-sandbox/onboardings",
    response_model=list[SandboxOnboardingRead],
)
def list_sandbox_onboardings(
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_READ))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> list[SandboxOnboardingRead]:
    rows = service.list_onboardings(session, auth=auth)
    return [SandboxOnboardingRead.model_validate(r) for r in rows]


@router.post(
    "/projects/{project_id}/payment-sandbox/onboardings",
    response_model=SandboxOnboardingRead,
    status_code=status.HTTP_201_CREATED,
)
def initiate_sandbox_onboarding(
    payload: SandboxOnboardingInitiateRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_MANAGE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> SandboxOnboardingRead:
    row = service.initiate_onboarding(session, auth=auth, payload=payload, request_id=request_id)
    session.commit()
    return SandboxOnboardingRead.model_validate(row)


@router.post(
    "/projects/{project_id}/payment-sandbox/onboardings/{onboarding_id}/refresh",
    response_model=SandboxOnboardingRead,
)
def refresh_sandbox_onboarding(
    onboarding_id: Annotated[uuid.UUID, Path()],
    payload: SandboxOnboardingRefreshRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_MANAGE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> SandboxOnboardingRead:
    row = service.refresh_onboarding_status(
        session, auth=auth, onboarding_id=onboarding_id, payload=payload, request_id=request_id
    )
    session.commit()
    return SandboxOnboardingRead.model_validate(row)


@router.get(
    "/projects/{project_id}/payment-sandbox/instructions",
    response_model=list[SandboxInstructionRead],
)
def list_sandbox_instructions(
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_READ))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> list[SandboxInstructionRead]:
    rows = service.list_instructions(session, auth=auth)
    return [SandboxInstructionRead.model_validate(r) for r in rows]


@router.post(
    "/projects/{project_id}/payment-sandbox/instructions",
    response_model=SandboxInstructionRead,
    status_code=status.HTTP_202_ACCEPTED,
)
def create_sandbox_instruction(
    payload: SandboxInstructionCreateRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> SandboxInstructionRead:
    row = service.create_instruction(
        session,
        auth=auth,
        idempotency_key=idempotency_key,
        payload=payload,
        request_id=request_id,
    )
    session.commit()
    return SandboxInstructionRead.model_validate(row)


@router.post(
    "/projects/{project_id}/payment-sandbox/instructions/{instruction_id}/reverse",
    response_model=SandboxInstructionRead,
)
def reverse_sandbox_instruction(
    instruction_id: Annotated[uuid.UUID, Path()],
    payload: SandboxInstructionReversalRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> SandboxInstructionRead:
    row = service.request_reversal(
        session,
        auth=auth,
        instruction_id=instruction_id,
        payload=payload,
        idempotency_key=idempotency_key,
        request_id=request_id,
    )
    session.commit()
    return SandboxInstructionRead.model_validate(row)


@router.get(
    "/projects/{project_id}/payment-sandbox/events",
    response_model=list[SandboxExecutionEventRead],
)
def list_sandbox_execution_events(
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_READ))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> list[SandboxExecutionEventRead]:
    rows = service.list_execution_events(session, auth=auth)
    return [SandboxExecutionEventRead.model_validate(r) for r in rows]


@router.get(
    "/projects/{project_id}/payment-sandbox/outbox",
    response_model=list[SandboxOutboxJobRead],
)
def list_sandbox_outbox_jobs(
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> list[SandboxOutboxJobRead]:
    rows = service.list_outbox_jobs(session, auth=auth)
    return [SandboxOutboxJobRead.model_validate(r) for r in rows]


@router.get(
    "/projects/{project_id}/payment-sandbox/webhooks",
    response_model=list[SandboxWebhookReceiptRead],
)
def list_sandbox_webhook_receipts(
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> list[SandboxWebhookReceiptRead]:
    rows = service.list_webhook_receipts(session, auth=auth)
    return [SandboxWebhookReceiptRead.model_validate(r) for r in rows]


@router.post(
    "/projects/{project_id}/payment-sandbox/webhooks/{receipt_id}/retry",
    response_model=SandboxWebhookReceiptRead,
)
def retry_sandbox_dead_letter_webhook(
    receipt_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
) -> SandboxWebhookReceiptRead:
    row = service.retry_dead_letter_webhook(session, auth=auth, receipt_id=receipt_id)
    session.commit()
    return SandboxWebhookReceiptRead.model_validate(row)


@router.post(
    "/payment-sandbox/webhooks/{provider_id}",
    response_model=SandboxWebhookReceiptRead,
    status_code=status.HTTP_202_ACCEPTED,
)
async def ingest_sandbox_webhook(
    provider_id: Annotated[str, Path(min_length=1, max_length=64)],
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> SandboxWebhookReceiptRead:
    raw_body = await request.body()
    headers = dict(request.headers.items())
    try:
        receipt = service.ingest_webhook(
            session,
            provider_id=provider_id,
            raw_body=raw_body,
            headers=headers,
            request_id=request_id,
        )
    except AppError as exc:
        if exc.code.startswith("WEBHOOK_"):
            session.commit()
        raise
    session.commit()
    return SandboxWebhookReceiptRead.model_validate(receipt)


@router.post(
    "/projects/{project_id}/payment-sandbox/reconciliations",
    response_model=SandboxReconciliationSummaryResponse,
)
def run_sandbox_reconciliation(
    payload: SandboxReconciliationRunRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> SandboxReconciliationSummaryResponse:
    rows = service.run_reconciliation(session, auth=auth, payload=payload, request_id=request_id)
    session.commit()
    counts = dict(Counter(r.reconciliation_status for r in rows))
    return SandboxReconciliationSummaryResponse(
        report_batch_id=payload.report_batch_id,
        provider_id=rows[0].provider_id if rows else "local_sandbox",
        records=[SandboxReconciliationRecordRead.model_validate(r) for r in rows],
        counts=counts,
    )


@router.post(
    "/projects/{project_id}/payment-sandbox/reconciliations/{record_id}/review",
    response_model=SandboxReconciliationRecordRead,
)
def review_sandbox_reconciliation_exception(
    record_id: Annotated[uuid.UUID, Path()],
    payload: SandboxExceptionResolveRequest,
    auth: Annotated[
        ProjectAuthContext, Depends(require_project_permission(Permission.PAYMENT_AUTHORIZE))
    ],
    session: Annotated[Session, Depends(get_db_session)],
    service: Annotated[PaymentExecutionService, Depends(get_payment_execution_service)],
    request_id: Annotated[str, Depends(get_request_id)],
) -> SandboxReconciliationRecordRead:
    row = service.resolve_reconciliation_exception(
        session, auth=auth, record_id=record_id, payload=payload, request_id=request_id
    )
    session.commit()
    return SandboxReconciliationRecordRead.model_validate(row)
