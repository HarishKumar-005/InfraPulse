"""Payment Phase 2 pre-provider hardened sandbox execution service.

Guarantees enforced:
- Never modifies Phase 1 payment_milestones.status, human_decisions, or contractual_conditions_met.
- Fails closed whenever PAYMENT_PROVIDER_MODE != "sandbox".
- Stores zero raw Aadhaar/PAN/identity/bank/OTP data.
- Durable PostgreSQL outbox + FOR UPDATE SKIP LOCKED worker avoids holding DB transactions open
  during provider calls and prevents lost submissions.
- Verified webhooks persist durably as RECEIVED (202 Accepted) and process asynchronously with
  bounded retries, exponential backoff, monotonic out-of-order protection, and DEAD_LETTER state.
- Provider-reported success (PROVIDER_CONFIRMED_SUCCESS) stays UNRECONCILED until explicit
  reconciliation verifies exact match -> MATCHED (reconciled_at).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.error_handlers import AppError
from app.core.audit_sanitizer import validate_audit_details
from app.core.config import Settings
from app.core.permissions import ProjectAuthContext, RoleCode
from app.db.locks import (
    LOCK_NAMESPACE_PAYMENT,
    LOCK_NAMESPACE_PAYMENT_EXECUTION,
    acquire_project_advisory_lock,
)
from app.models.contractor import Contractor
from app.models.contractor_provider_onboarding import ContractorProviderOnboarding
from app.models.payment_execution_event import PaymentExecutionEvent
from app.models.payment_execution_outbox import PaymentExecutionOutboxJob
from app.models.payment_instruction import PaymentInstruction
from app.models.payment_milestone import PaymentMilestone
from app.models.payment_reconciliation_record import PaymentReconciliationRecord
from app.models.payment_webhook_receipt import PaymentWebhookReceipt
from app.models.project_contractor import ProjectContractor
from app.payments.provider_base import (
    PaymentProviderAdapter,
    PaymentProviderError,
    ProviderInstructionRequest,
    ProviderOnboardingRequest,
    ProviderReconciliationItem,
    ProviderRejectedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    WebhookSignatureError,
    WebhookTimestampError,
)
from app.payments.sandbox_provider import SandboxPaymentProvider
from app.schemas.payment_execution import (
    SandboxExceptionResolveRequest,
    SandboxInstructionCreateRequest,
    SandboxInstructionReversalRequest,
    SandboxOnboardingInitiateRequest,
    SandboxOnboardingRefreshRequest,
    SandboxReconciliationRunRequest,
)

# Monotonic rank prevents out-of-order stale webhooks from rolling execution state backward.
_STATUS_RANK: dict[str, int] = {
    "INSTRUCTION_CREATED": 10,
    "SUBMITTED_TO_PROVIDER": 20,
    "PROCESSING": 30,
    "RECONCILIATION_REQUIRED": 35,
    "FAILED": 50,
    "CANCELLED": 50,
    "PROVIDER_CONFIRMED_SUCCESS": 60,
    "REVERSED": 70,
}

_WEBHOOK_EVENT_TO_STATUS: dict[str, str] = {
    "instruction.processing": "PROCESSING",
    "instruction.succeeded": "PROVIDER_CONFIRMED_SUCCESS",
    "instruction.failed": "FAILED",
    "instruction.cancelled": "CANCELLED",
    "instruction.reversed": "REVERSED",
}

_PROHIBITED_KYC_PAYLOAD_KEYS = frozenset(
    {"aadhaar", "aadhaar_number", "pan", "pan_number", "otp", "kyc_document", "bank_credential"}
)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _payload_sha256(obj: dict[str, Any]) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _redact_webhook_dict(raw_payload: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for k, v in raw_payload.items():
        if str(k).lower() in _PROHIBITED_KYC_PAYLOAD_KEYS or "secret" in str(k).lower():
            cleaned[str(k)] = "[REDACTED]"
        elif isinstance(v, (str, int, float, bool)) or v is None:
            cleaned[str(k)] = v
    return cleaned


class PaymentExecutionService:
    """Hardened sandbox-only Phase 2 service with durable outbox and async webhook processing."""

    def __init__(self, settings: Settings, adapter: PaymentProviderAdapter | None = None) -> None:
        self._settings = settings
        self._adapter = adapter

    def _require_sandbox_mode(self) -> PaymentProviderAdapter:
        if self._settings.PAYMENT_PROVIDER_MODE != "sandbox":
            raise AppError(
                code="PAYMENT_PROVIDER_DISABLED",
                message="Payment provider integration is disabled in this environment.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        if self._adapter is not None:
            return self._adapter
        secret = (
            self._settings.PAYMENT_WEBHOOK_SECRET.get_secret_value()
            if self._settings.PAYMENT_WEBHOOK_SECRET is not None
            else None
        )
        self._adapter = SandboxPaymentProvider(
            webhook_secret=secret,
            replay_window_seconds=self._settings.PAYMENT_WEBHOOK_REPLAY_WINDOW_SECONDS,
            timeout_seconds=self._settings.PAYMENT_PROVIDER_TIMEOUT_SECONDS,
        )
        return self._adapter

    def _require_role(self, auth: ProjectAuthContext, allowed: frozenset[RoleCode]) -> None:
        if auth.role_code not in allowed:
            raise AppError(
                code="FORBIDDEN",
                message="Role is not permitted for this sandbox payment execution action.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def _lock_execution(self, session: Session, *, project_id: uuid.UUID) -> None:
        # Canonical order: LOCK_NAMESPACE_PAYMENT (2004) -> LOCK_NAMESPACE_PAYMENT_EXECUTION (2005)
        acquire_project_advisory_lock(
            session, namespace=LOCK_NAMESPACE_PAYMENT, project_id=project_id
        )
        acquire_project_advisory_lock(
            session, namespace=LOCK_NAMESPACE_PAYMENT_EXECUTION, project_id=project_id
        )

    def _record_event(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        event_type: str,
        previous_status: str | None = None,
        new_status: str | None = None,
        instruction_id: uuid.UUID | None = None,
        onboarding_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        actor_role_code: str | None = None,
        provider_id: str | None = None,
        provider_ref: str | None = None,
        amount_snapshot: Decimal | None = None,
        currency_code: str | None = None,
        notes: str | None = None,
        metadata: dict[str, Any] | None = None,
        request_id: str | None = None,
    ) -> PaymentExecutionEvent:
        safe_meta = validate_audit_details(metadata or {})
        ev = PaymentExecutionEvent(
            project_id=project_id,
            instruction_id=instruction_id,
            onboarding_id=onboarding_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            provider_id=provider_id,
            provider_ref=provider_ref,
            amount_snapshot=amount_snapshot,
            currency_code=currency_code,
            notes=notes,
            metadata_json=safe_meta,
            request_id=request_id,
            occurred_at=_utc_now(),
        )
        session.add(ev)
        session.flush()
        return ev

    # ------------------------------------------------------------------
    # 1. Delegated Contractor Onboarding (PA-only mutate; zero raw KYC)
    # ------------------------------------------------------------------
    def initiate_onboarding(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: SandboxOnboardingInitiateRequest,
        request_id: str,
    ) -> ContractorProviderOnboarding:
        adapter = self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.PROJECT_ADMINISTRATOR}))
        self._lock_execution(session, project_id=auth.project_id)

        contractor = session.scalar(
            select(Contractor).where(Contractor.id == payload.contractor_id)
        )
        pc = session.scalar(
            select(ProjectContractor).where(
                ProjectContractor.project_id == auth.project_id,
                ProjectContractor.contractor_id == payload.contractor_id,
                ProjectContractor.is_active.is_(True),
            )
        )
        if contractor is None or pc is None:
            raise AppError(
                code="CONTRACTOR_NOT_IN_PROJECT",
                message="Active contractor not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        existing = session.scalar(
            select(ContractorProviderOnboarding).where(
                ContractorProviderOnboarding.project_id == auth.project_id,
                ContractorProviderOnboarding.contractor_id == payload.contractor_id,
                ContractorProviderOnboarding.provider_id == adapter.capabilities.provider_id,
                ContractorProviderOnboarding.onboarding_status.in_(
                    ("SESSION_CREATED", "PENDING_VERIFICATION", "VERIFIED")
                ),
            )
        )
        if existing is not None:
            return existing

        try:
            resp = adapter.create_onboarding_session(
                ProviderOnboardingRequest(
                    project_id=auth.project_id,
                    contractor_id=contractor.id,
                    contractor_display_name=contractor.name,
                    consent_reference=payload.consent_reference,
                    correlation_id=request_id,
                    simulation_directive=payload.simulation_directive,
                )
            )
        except ProviderUnavailableError as exc:
            raise AppError(
                code=exc.code,
                message=str(exc),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc

        row = ContractorProviderOnboarding(
            project_id=auth.project_id,
            contractor_id=contractor.id,
            provider_id=resp.provider_id,
            external_onboarding_ref=resp.external_onboarding_ref,
            hosted_session_ref=resp.hosted_session_ref,
            onboarding_status=resp.canonical_status,
            provider_status_code=resp.provider_status_code,
            consent_reference=payload.consent_reference,
            initiated_by=auth.user_id,
            verified_at=resp.verified_at,
            expires_at=resp.expires_at,
            is_sandbox=True,
        )
        session.add(row)
        session.flush()

        self._record_event(
            session,
            project_id=auth.project_id,
            onboarding_id=row.id,
            event_type="ONBOARDING_SESSION_CREATED",
            previous_status=None,
            new_status=row.onboarding_status,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=row.provider_id,
            provider_ref=row.external_onboarding_ref,
            metadata={"is_simulated": True, "provider_status_code": row.provider_status_code},
            request_id=request_id,
        )
        return row

    def refresh_onboarding_status(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        onboarding_id: uuid.UUID,
        payload: SandboxOnboardingRefreshRequest,
        request_id: str,
    ) -> ContractorProviderOnboarding:
        adapter = self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.PROJECT_ADMINISTRATOR}))
        self._lock_execution(session, project_id=auth.project_id)

        row = session.scalar(
            select(ContractorProviderOnboarding).where(
                ContractorProviderOnboarding.id == onboarding_id,
                ContractorProviderOnboarding.project_id == auth.project_id,
            )
        )
        if row is None:
            raise AppError(
                code="ONBOARDING_NOT_FOUND",
                message="Contractor onboarding record not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        resp = adapter.get_onboarding_status(
            external_onboarding_ref=row.external_onboarding_ref,
            simulation_directive=payload.simulation_directive,
        )
        prev = row.onboarding_status
        row.onboarding_status = resp.canonical_status
        row.provider_status_code = resp.provider_status_code
        row.verified_at = resp.verified_at
        row.expires_at = resp.expires_at
        session.flush()

        self._record_event(
            session,
            project_id=auth.project_id,
            onboarding_id=row.id,
            event_type="ONBOARDING_STATUS_UPDATED",
            previous_status=prev,
            new_status=row.onboarding_status,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=row.provider_id,
            provider_ref=row.external_onboarding_ref,
            metadata={"is_simulated": True, "provider_status_code": row.provider_status_code},
            request_id=request_id,
        )
        return row

    def list_onboardings(
        self, session: Session, *, auth: ProjectAuthContext
    ) -> list[ContractorProviderOnboarding]:
        self._require_sandbox_mode()
        self._require_role(
            auth, frozenset({RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER})
        )
        return list(
            session.scalars(
                select(ContractorProviderOnboarding)
                .where(ContractorProviderOnboarding.project_id == auth.project_id)
                .order_by(ContractorProviderOnboarding.created_at.desc())
            ).all()
        )

    # ------------------------------------------------------------------
    # 2. Durable Outbox Payment Instructions (Zero external calls inside TX)
    # ------------------------------------------------------------------
    def create_instruction(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        idempotency_key: str,
        payload: SandboxInstructionCreateRequest,
        request_id: str,
        max_attempts: int = 3,
    ) -> PaymentInstruction:
        """Persist instruction + transactional outbox job atomically; never calls provider in TX."""
        adapter = self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        clean_key = idempotency_key.strip()
        if not clean_key or len(clean_key) > 128:
            raise AppError(
                code="INVALID_IDEMPOTENCY_KEY",
                message="Idempotency-Key header is required (1–128 chars).",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        self._lock_execution(session, project_id=auth.project_id)
        req_hash = _payload_sha256(
            {
                "milestone_id": str(payload.milestone_id),
                "provider_id": adapter.capabilities.provider_id,
            }
        )

        existing = session.scalar(
            select(PaymentInstruction).where(
                PaymentInstruction.project_id == auth.project_id,
                PaymentInstruction.idempotency_key == clean_key,
            )
        )
        if existing is not None:
            if existing.payload_sha256 != req_hash:
                raise AppError(
                    code="IDEMPOTENCY_KEY_CONFLICT",
                    message="Idempotency-Key was already used for a different instruction payload.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            return existing

        milestone = session.scalar(
            select(PaymentMilestone).where(
                PaymentMilestone.id == payload.milestone_id,
                PaymentMilestone.project_id == auth.project_id,
            )
        )
        if milestone is None:
            raise AppError(
                code="MILESTONE_NOT_FOUND",
                message="Payment milestone not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if milestone.status != "AUTHORIZED":
            raise AppError(
                code="MILESTONE_NOT_AUTHORIZED",
                message=(
                    f"Milestone must be in Phase 1 AUTHORIZED state (current: {milestone.status})."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if (
            milestone.amount is None
            or milestone.amount <= Decimal("0")
            or milestone.currency_code != "INR"
        ):
            raise AppError(
                code="INVALID_MILESTONE_AMOUNT",
                message="Authorized milestone must have a positive INR amount.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        onboarding = session.scalar(
            select(ContractorProviderOnboarding).where(
                ContractorProviderOnboarding.project_id == auth.project_id,
                ContractorProviderOnboarding.contractor_id == milestone.contractor_id,
                ContractorProviderOnboarding.provider_id == adapter.capabilities.provider_id,
                ContractorProviderOnboarding.onboarding_status == "VERIFIED",
            )
        )
        if onboarding is None:
            raise AppError(
                code="PROVIDER_ONBOARDING_REQUIRED",
                message=(
                    "Contractor must reach VERIFIED provider onboarding "
                    "before creating an instruction."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        instruction = PaymentInstruction(
            project_id=auth.project_id,
            milestone_id=milestone.id,
            contractor_id=milestone.contractor_id,
            onboarding_id=onboarding.id,
            provider_id=adapter.capabilities.provider_id,
            idempotency_key=clean_key,
            payload_sha256=req_hash,
            amount=milestone.amount.quantize(Decimal("0.01")),
            currency_code="INR",
            execution_status="INSTRUCTION_CREATED",
            reconciliation_status="UNRECONCILED",
            is_sandbox=True,
            initiated_by=auth.user_id,
            version=1,
        )
        session.add(instruction)
        session.flush()

        outbox_job = PaymentExecutionOutboxJob(
            project_id=auth.project_id,
            instruction_id=instruction.id,
            job_type="SUBMIT_PAYMENT_INSTRUCTION",
            job_status="PENDING",
            simulation_directive=payload.simulation_directive,
            attempt_count=0,
            max_attempts=max_attempts,
            next_attempt_at=_utc_now(),
            correlation_id=request_id,
            is_sandbox=True,
        )
        session.add(outbox_job)
        session.flush()

        self._record_event(
            session,
            project_id=auth.project_id,
            instruction_id=instruction.id,
            event_type="INSTRUCTION_CREATED",
            previous_status=None,
            new_status="INSTRUCTION_CREATED",
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=instruction.provider_id,
            amount_snapshot=instruction.amount,
            currency_code="INR",
            metadata={
                "milestone_id": str(milestone.id),
                "outbox_job_id": str(outbox_job.id),
                "is_simulated": True,
            },
            request_id=request_id,
        )
        return instruction

    def process_outbox_once(
        self,
        session_factory: sessionmaker[Session],
        *,
        worker_id: str,
        max_jobs: int = 10,
        now: datetime | None = None,
    ) -> int:
        """Claim due outbox jobs, release DB TX before calling provider, then persist outcome."""
        adapter = self._require_sandbox_mode()
        ref_now = now or _utc_now()
        claimed: list[dict[str, Any]] = []

        # TX 1: claim due jobs atomically via FOR UPDATE SKIP LOCKED
        with session_factory() as claim_session:
            jobs = list(
                claim_session.scalars(
                    select(PaymentExecutionOutboxJob)
                    .where(
                        PaymentExecutionOutboxJob.job_status.in_(("PENDING", "RETRY_SCHEDULED")),
                        PaymentExecutionOutboxJob.next_attempt_at <= ref_now,
                    )
                    .order_by(PaymentExecutionOutboxJob.next_attempt_at.asc())
                    .limit(max_jobs)
                    .with_for_update(skip_locked=True)
                ).all()
            )
            for job in jobs:
                inst = claim_session.get(PaymentInstruction, job.instruction_id)
                onb = (
                    claim_session.get(ContractorProviderOnboarding, inst.onboarding_id)
                    if inst
                    else None
                )
                if inst is None or onb is None:
                    job.job_status = "DEAD_LETTER"
                    job.last_error = "Missing instruction or onboarding row."
                    continue
                job.job_status = "PROCESSING"
                job.attempt_count += 1
                job.locked_at = ref_now
                job.locked_by = worker_id
                claimed.append(
                    {
                        "job_id": job.id,
                        "project_id": job.project_id,
                        "instruction_id": inst.id,
                        "milestone_id": inst.milestone_id,
                        "contractor_id": inst.contractor_id,
                        "external_onboarding_ref": onb.external_onboarding_ref,
                        "amount": inst.amount,
                        "idempotency_key": inst.idempotency_key,
                        "correlation_id": job.correlation_id or str(job.id),
                        "simulation_directive": job.simulation_directive,
                        "attempt_count": job.attempt_count,
                        "max_attempts": job.max_attempts,
                    }
                )
            claim_session.commit()

        # NO DB transaction is held during provider invocation!
        processed = 0
        for item in claimed:
            outcome: dict[str, Any]
            try:
                resp = adapter.create_payment_instruction(
                    ProviderInstructionRequest(
                        instruction_id=item["instruction_id"],
                        milestone_id=item["milestone_id"],
                        project_id=item["project_id"],
                        contractor_id=item["contractor_id"],
                        external_onboarding_ref=item["external_onboarding_ref"],
                        amount=item["amount"],
                        currency_code="INR",
                        idempotency_key=item["idempotency_key"],
                        correlation_id=item["correlation_id"],
                        simulation_directive=item["simulation_directive"],
                    )
                )
                outcome = {"kind": "RESPONSE", "resp": resp}
            except ProviderTimeoutError as exc:
                outcome = {"kind": "TIMEOUT", "error": str(exc)}
            except ProviderRejectedError as exc:
                outcome = {"kind": "REJECTED", "code": exc.code, "error": str(exc)}
            except (ProviderUnavailableError, PaymentProviderError) as exc:
                outcome = {"kind": "RETRYABLE", "code": exc.code, "error": str(exc)}

            # TX 2: persist outcome atomically under execution lock
            with session_factory() as upd_session:
                self._lock_execution(upd_session, project_id=item["project_id"])
                upd_job = upd_session.get(PaymentExecutionOutboxJob, item["job_id"])
                inst = upd_session.get(PaymentInstruction, item["instruction_id"])
                if upd_job is None or inst is None:
                    upd_session.rollback()
                    continue
                job_id = upd_job.id
                prev_status = inst.execution_status
                upd_job.locked_at = None
                upd_job.locked_by = None

                if outcome["kind"] == "RESPONSE":
                    resp = outcome["resp"]
                    inst.provider_instruction_ref = resp.provider_instruction_ref
                    inst.provider_status_raw = resp.provider_status_raw
                    current_rank = _STATUS_RANK.get(inst.execution_status, 0)
                    target_rank = _STATUS_RANK.get(resp.canonical_status, 0)
                    if target_rank >= current_rank:
                        inst.execution_status = resp.canonical_status
                    inst.failure_reason = resp.failure_reason
                    inst.version += 1
                    upd_job.job_status = "SUCCEEDED"
                    upd_job.last_error = None
                    upd_job.completed_at = _utc_now()
                    self._record_event(
                        upd_session,
                        project_id=inst.project_id,
                        instruction_id=inst.id,
                        event_type="PROVIDER_RESPONSE_RECORDED",
                        previous_status=prev_status,
                        new_status=inst.execution_status,
                        provider_id=inst.provider_id,
                        provider_ref=inst.provider_instruction_ref,
                        amount_snapshot=inst.amount,
                        currency_code="INR",
                        metadata={
                            "provider_status_raw": resp.provider_status_raw,
                            "is_settlement_final": resp.is_settlement_final,
                            "outbox_job_id": str(job_id),
                            "is_simulated": True,
                        },
                        request_id=item["correlation_id"],
                    )
                elif outcome["kind"] == "TIMEOUT":
                    # Uncertain outcome -> NEVER blindly resubmit!
                    inst.execution_status = "RECONCILIATION_REQUIRED"
                    inst.reconciliation_status = "RECONCILIATION_REQUIRED"
                    inst.provider_status_raw = "TIMEOUT_UNCERTAIN"
                    inst.failure_reason = outcome["error"]
                    inst.version += 1
                    upd_job.job_status = "DEAD_LETTER"
                    upd_job.last_error = outcome["error"]
                    self._record_event(
                        upd_session,
                        project_id=inst.project_id,
                        instruction_id=inst.id,
                        event_type="PROVIDER_TIMEOUT_UNCERTAIN",
                        previous_status=prev_status,
                        new_status="RECONCILIATION_REQUIRED",
                        provider_id=inst.provider_id,
                        amount_snapshot=inst.amount,
                        currency_code="INR",
                        notes=outcome["error"],
                        metadata={"outbox_job_id": str(job_id), "is_simulated": True},
                        request_id=item["correlation_id"],
                    )
                elif outcome["kind"] == "REJECTED":
                    inst.execution_status = "FAILED"
                    inst.provider_status_raw = outcome["code"]
                    inst.failure_reason = outcome["error"]
                    inst.version += 1
                    upd_job.job_status = "SUCCEEDED"
                    upd_job.last_error = outcome["error"]
                    upd_job.completed_at = _utc_now()
                    self._record_event(
                        upd_session,
                        project_id=inst.project_id,
                        instruction_id=inst.id,
                        event_type="PROVIDER_REJECTED",
                        previous_status=prev_status,
                        new_status="FAILED",
                        provider_id=inst.provider_id,
                        amount_snapshot=inst.amount,
                        currency_code="INR",
                        notes=outcome["error"],
                        metadata={"provider_code": outcome["code"], "is_simulated": True},
                        request_id=item["correlation_id"],
                    )
                else:
                    upd_job.last_error = outcome["error"]
                    if upd_job.attempt_count >= upd_job.max_attempts:
                        upd_job.job_status = "DEAD_LETTER"
                        inst.execution_status = "RECONCILIATION_REQUIRED"
                        inst.reconciliation_status = "RECONCILIATION_REQUIRED"
                        inst.provider_status_raw = outcome["code"]
                        inst.failure_reason = outcome["error"]
                        inst.version += 1
                        self._record_event(
                            upd_session,
                            project_id=inst.project_id,
                            instruction_id=inst.id,
                            event_type="OUTBOX_JOB_DEAD_LETTERED",
                            previous_status=prev_status,
                            new_status="RECONCILIATION_REQUIRED",
                            provider_id=inst.provider_id,
                            notes=outcome["error"],
                            metadata={
                                "outbox_job_id": str(job_id),
                                "attempt_count": upd_job.attempt_count,
                                "is_simulated": True,
                            },
                            request_id=item["correlation_id"],
                        )
                    else:
                        backoff_s = 5 * (2 ** max(0, upd_job.attempt_count - 1))
                        upd_job.job_status = "RETRY_SCHEDULED"
                        upd_job.next_attempt_at = _utc_now() + timedelta(seconds=backoff_s)
                upd_session.commit()
            processed += 1
        return processed

    def list_instructions(
        self, session: Session, *, auth: ProjectAuthContext
    ) -> list[PaymentInstruction]:
        self._require_sandbox_mode()
        self._require_role(
            auth, frozenset({RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER})
        )
        return list(
            session.scalars(
                select(PaymentInstruction)
                .where(PaymentInstruction.project_id == auth.project_id)
                .order_by(PaymentInstruction.created_at.desc())
            ).all()
        )

    def list_outbox_jobs(
        self, session: Session, *, auth: ProjectAuthContext
    ) -> list[PaymentExecutionOutboxJob]:
        self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        return list(
            session.scalars(
                select(PaymentExecutionOutboxJob)
                .where(PaymentExecutionOutboxJob.project_id == auth.project_id)
                .order_by(PaymentExecutionOutboxJob.created_at.desc())
            ).all()
        )

    def list_execution_events(
        self, session: Session, *, auth: ProjectAuthContext
    ) -> list[PaymentExecutionEvent]:
        self._require_sandbox_mode()
        self._require_role(
            auth, frozenset({RoleCode.PROJECT_ADMINISTRATOR, RoleCode.FINANCE_APPROVER})
        )
        return list(
            session.scalars(
                select(PaymentExecutionEvent)
                .where(PaymentExecutionEvent.project_id == auth.project_id)
                .order_by(PaymentExecutionEvent.occurred_at.desc())
            ).all()
        )

    def request_reversal(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        instruction_id: uuid.UUID,
        payload: SandboxInstructionReversalRequest,
        idempotency_key: str,
        request_id: str,
    ) -> PaymentInstruction:
        adapter = self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        self._lock_execution(session, project_id=auth.project_id)

        instruction = session.scalar(
            select(PaymentInstruction).where(
                PaymentInstruction.id == instruction_id,
                PaymentInstruction.project_id == auth.project_id,
            )
        )
        if instruction is None or not instruction.provider_instruction_ref:
            raise AppError(
                code="INSTRUCTION_NOT_FOUND",
                message="Submitted sandbox instruction not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if instruction.execution_status not in (
            "PROVIDER_CONFIRMED_SUCCESS",
            "PROCESSING",
            "SUBMITTED_TO_PROVIDER",
        ):
            raise AppError(
                code="INVALID_REVERSAL_STATE",
                message=f"Cannot request reversal from state '{instruction.execution_status}'.",
                status_code=status.HTTP_409_CONFLICT,
            )

        prev = instruction.execution_status
        resp = adapter.request_reversal(
            provider_instruction_ref=instruction.provider_instruction_ref,
            reason=payload.reason,
            idempotency_key=idempotency_key,
        )
        instruction.execution_status = resp.canonical_status
        instruction.provider_status_raw = resp.provider_status_raw
        instruction.reconciliation_status = "RECONCILIATION_REQUIRED"
        instruction.version += 1
        session.flush()

        self._record_event(
            session,
            project_id=auth.project_id,
            instruction_id=instruction.id,
            event_type="INSTRUCTION_REVERSED",
            previous_status=prev,
            new_status=instruction.execution_status,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=instruction.provider_id,
            provider_ref=instruction.provider_instruction_ref,
            amount_snapshot=instruction.amount,
            currency_code="INR",
            notes=payload.reason,
            metadata={"is_simulated": True},
            request_id=request_id,
        )
        return instruction

    # ------------------------------------------------------------------
    # 3. Durable Webhook Intake (202 Accepted) + Async Worker Processor
    # ------------------------------------------------------------------
    def ingest_webhook(
        self,
        session: Session,
        *,
        provider_id: str,
        raw_body: bytes,
        headers: dict[str, str],
        request_id: str,
        now: datetime | None = None,
        max_attempts: int = 3,
    ) -> PaymentWebhookReceipt:
        """Verify HMAC + replay window, persist receipt durably as RECEIVED, return fast."""
        _ = request_id
        adapter = self._require_sandbox_mode()
        if provider_id != adapter.capabilities.provider_id:
            raise AppError(
                code="UNKNOWN_PROVIDER",
                message=f"Unsupported webhook provider '{provider_id}'.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        body_hash = hashlib.sha256(raw_body).hexdigest()
        lowered_hdrs = {k.lower(): v for k, v in headers.items()}
        fallback_evt_id = (
            lowered_hdrs.get("x-infrapulse-sandbox-event-id", "").strip()
            or f"unverified-{body_hash[:24]}"
        )

        try:
            event = adapter.verify_webhook(raw_body=raw_body, headers=headers, now=now)
        except WebhookTimestampError as exc:
            self._record_rejected_webhook(
                session,
                provider_id=provider_id,
                event_id=fallback_evt_id,
                body_hash=body_hash,
                status_code="REJECTED_EXPIRED_TIMESTAMP",
                error_message=str(exc),
            )
            raise AppError(
                code=exc.code,
                message=str(exc),
                status_code=status.HTTP_401_UNAUTHORIZED,
            ) from exc
        except WebhookSignatureError as exc:
            self._record_rejected_webhook(
                session,
                provider_id=provider_id,
                event_id=fallback_evt_id,
                body_hash=body_hash,
                status_code="REJECTED_INVALID_SIGNATURE",
                error_message=str(exc),
            )
            raise AppError(
                code=exc.code,
                message=str(exc),
                status_code=status.HTTP_401_UNAUTHORIZED,
            ) from exc

        existing = session.scalar(
            select(PaymentWebhookReceipt).where(
                PaymentWebhookReceipt.provider_id == provider_id,
                PaymentWebhookReceipt.provider_event_id == event.provider_event_id,
            )
        )
        if existing is not None:
            return existing

        try:
            raw_obj = json.loads(raw_body.decode("utf-8"))
        except Exception:
            raw_obj = {}
        redacted = _redact_webhook_dict(raw_obj if isinstance(raw_obj, dict) else {})

        receipt = PaymentWebhookReceipt(
            provider_id=provider_id,
            provider_event_id=event.provider_event_id,
            event_type=event.event_type,
            body_sha256=body_hash,
            signature_verified=True,
            event_timestamp=event.event_timestamp,
            processing_status="RECEIVED",
            redacted_payload_json=redacted,
            retry_count=0,
            max_attempts=max_attempts,
            next_retry_at=now or _utc_now(),
            received_at=_utc_now(),
        )
        try:
            with session.begin_nested():
                session.add(receipt)
                session.flush()
        except IntegrityError:
            dup = session.scalar(
                select(PaymentWebhookReceipt).where(
                    PaymentWebhookReceipt.provider_id == provider_id,
                    PaymentWebhookReceipt.provider_event_id == event.provider_event_id,
                )
            )
            assert dup is not None
            return dup
        return receipt

    def process_pending_webhooks(
        self,
        session: Session,
        *,
        worker_id: str,
        max_receipts: int = 20,
        now: datetime | None = None,
        request_id: str = "webhook-worker",
    ) -> list[PaymentWebhookReceipt]:
        """Claim & process verified webhooks idempotently using SKIP LOCKED + DEAD_LETTER."""
        ref_now = now or _utc_now()
        receipts = list(
            session.scalars(
                select(PaymentWebhookReceipt)
                .where(
                    PaymentWebhookReceipt.signature_verified.is_(True),
                    PaymentWebhookReceipt.processing_status.in_(("RECEIVED", "FAILED_RETRYABLE")),
                    or_(
                        PaymentWebhookReceipt.next_retry_at.is_(None),
                        PaymentWebhookReceipt.next_retry_at <= ref_now,
                    ),
                )
                .order_by(PaymentWebhookReceipt.received_at.asc())
                .limit(max_receipts)
                .with_for_update(skip_locked=True)
            ).all()
        )
        for receipt in receipts:
            receipt.locked_at = ref_now
            receipt.locked_by = worker_id
            self._apply_single_webhook(session, receipt=receipt, now=ref_now, request_id=request_id)
            receipt.locked_at = None
            receipt.locked_by = None
        session.flush()
        return receipts

    def _apply_single_webhook(
        self,
        session: Session,
        *,
        receipt: PaymentWebhookReceipt,
        now: datetime,
        request_id: str,
    ) -> None:
        target_status = _WEBHOOK_EVENT_TO_STATUS.get(receipt.event_type)
        if target_status is None:
            receipt.processing_status = "UNRECOGNIZED_EVENT"
            receipt.processed_at = now
            return

        payload = receipt.redacted_payload_json or {}
        prov_ref = str(payload.get("provider_instruction_ref") or "").strip()
        if not prov_ref:
            receipt.processing_status = "UNRECOGNIZED_EVENT"
            receipt.error_message = "Missing provider_instruction_ref."
            receipt.processed_at = now
            return

        instruction = session.scalar(
            select(PaymentInstruction).where(
                PaymentInstruction.provider_id == receipt.provider_id,
                PaymentInstruction.provider_instruction_ref == prov_ref,
            )
        )
        if instruction is None:
            receipt.retry_count += 1
            receipt.error_message = "Referenced instruction not yet found."
            if receipt.retry_count >= receipt.max_attempts:
                receipt.processing_status = "DEAD_LETTER"
                receipt.next_retry_at = None
            else:
                backoff_s = 10 * (2 ** max(0, receipt.retry_count - 1))
                receipt.processing_status = "FAILED_RETRYABLE"
                receipt.next_retry_at = now + timedelta(seconds=backoff_s)
            return

        self._lock_execution(session, project_id=instruction.project_id)
        receipt.instruction_id = instruction.id

        current_rank = _STATUS_RANK.get(instruction.execution_status, 0)
        target_rank = _STATUS_RANK.get(target_status, 0)
        if target_rank < current_rank:
            receipt.processing_status = "IGNORED_OUT_OF_ORDER"
            receipt.processed_at = now
            return
        if instruction.execution_status == target_status:
            receipt.processing_status = "IGNORED_DUPLICATE"
            receipt.processed_at = now
            return

        prev = instruction.execution_status
        instruction.execution_status = target_status
        instruction.provider_status_raw = str(
            payload.get("provider_status_raw") or receipt.event_type
        )
        if payload.get("failure_reason"):
            instruction.failure_reason = str(payload["failure_reason"])
        # NOTE: A webhook NEVER marks reconciliation_status = 'MATCHED'!
        # Provider-reported success stays UNRECONCILED until explicit reconciliation confirms it.
        instruction.version += 1
        receipt.processing_status = "PROCESSED"
        receipt.error_message = None
        receipt.next_retry_at = None
        receipt.processed_at = now

        self._record_event(
            session,
            project_id=instruction.project_id,
            instruction_id=instruction.id,
            event_type="WEBHOOK_APPLIED",
            previous_status=prev,
            new_status=target_status,
            provider_id=receipt.provider_id,
            provider_ref=prov_ref,
            amount_snapshot=instruction.amount,
            currency_code="INR",
            metadata={
                "provider_event_id": receipt.provider_event_id,
                "event_type": receipt.event_type,
                "reconciliation_status_preserved": instruction.reconciliation_status,
                "is_simulated": True,
            },
            request_id=request_id,
        )

    def list_webhook_receipts(
        self, session: Session, *, auth: ProjectAuthContext
    ) -> list[PaymentWebhookReceipt]:
        self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        project_inst_ids = select(PaymentInstruction.id).where(
            PaymentInstruction.project_id == auth.project_id
        )
        return list(
            session.scalars(
                select(PaymentWebhookReceipt)
                .where(PaymentWebhookReceipt.instruction_id.in_(project_inst_ids))
                .order_by(PaymentWebhookReceipt.received_at.desc())
            ).all()
        )

    def retry_dead_letter_webhook(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        receipt_id: uuid.UUID,
    ) -> PaymentWebhookReceipt:
        self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        project_inst_ids = select(PaymentInstruction.id).where(
            PaymentInstruction.project_id == auth.project_id
        )
        receipt = session.scalar(
            select(PaymentWebhookReceipt).where(
                PaymentWebhookReceipt.id == receipt_id,
                PaymentWebhookReceipt.instruction_id.in_(project_inst_ids),
            )
        )
        if receipt is None:
            raise AppError(
                code="WEBHOOK_RECEIPT_NOT_FOUND",
                message="Webhook receipt not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if receipt.processing_status != "DEAD_LETTER":
            raise AppError(
                code="INVALID_RECEIPT_STATUS",
                message="Only DEAD_LETTER receipts can be manually requeued.",
                status_code=status.HTTP_409_CONFLICT,
            )
        receipt.processing_status = "FAILED_RETRYABLE"
        receipt.next_retry_at = _utc_now()
        receipt.max_attempts = receipt.retry_count + 1
        session.flush()
        return receipt

    def _record_rejected_webhook(
        self,
        session: Session,
        *,
        provider_id: str,
        event_id: str,
        body_hash: str,
        status_code: str,
        error_message: str,
    ) -> PaymentWebhookReceipt:
        existing = session.scalar(
            select(PaymentWebhookReceipt).where(
                PaymentWebhookReceipt.provider_id == provider_id,
                PaymentWebhookReceipt.provider_event_id == event_id,
            )
        )
        if existing is not None:
            return existing
        row = PaymentWebhookReceipt(
            provider_id=provider_id,
            provider_event_id=event_id,
            event_type="UNVERIFIED",
            body_sha256=body_hash,
            signature_verified=False,
            processing_status=status_code,
            redacted_payload_json={},
            error_message=error_message[:500],
            retry_count=0,
            max_attempts=1,
            received_at=_utc_now(),
        )
        session.add(row)
        session.flush()
        return row

    # ------------------------------------------------------------------
    # 4. Reconciliation Engine (Distinct from webhook success!)
    # ------------------------------------------------------------------
    def run_reconciliation(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: SandboxReconciliationRunRequest,
        request_id: str,
    ) -> list[PaymentReconciliationRecord]:
        adapter = self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        self._lock_execution(session, project_id=auth.project_id)

        existing_batch = list(
            session.scalars(
                select(PaymentReconciliationRecord)
                .where(
                    PaymentReconciliationRecord.project_id == auth.project_id,
                    PaymentReconciliationRecord.report_batch_id == payload.report_batch_id,
                )
                .order_by(PaymentReconciliationRecord.matched_at.asc())
            ).all()
        )
        if existing_batch:
            return existing_batch

        override_items = [
            ProviderReconciliationItem(
                provider_transaction_ref=item.provider_transaction_ref,
                provider_instruction_ref=item.provider_instruction_ref,
                internal_instruction_id=item.internal_instruction_id,
                amount=item.amount.quantize(Decimal("0.01")),
                currency_code=item.currency_code,
                provider_status=item.provider_status,
                is_settlement_confirmed=item.is_settlement_confirmed,
                is_simulated=True,
            )
            for item in payload.provider_records
        ]
        provider_items = adapter.fetch_reconciliation_records(
            report_batch_id=payload.report_batch_id,
            items_override=override_items if payload.provider_records else None,
        )

        instructions = list(
            session.scalars(
                select(PaymentInstruction).where(
                    PaymentInstruction.project_id == auth.project_id,
                    PaymentInstruction.provider_id == adapter.capabilities.provider_id,
                )
            ).all()
        )
        by_ref = {i.provider_instruction_ref: i for i in instructions if i.provider_instruction_ref}
        by_id = {i.id: i for i in instructions}

        seen_txn_refs: set[str] = set()
        matched_instruction_ids: set[uuid.UUID] = set()
        instruction_outcomes: dict[uuid.UUID, set[str]] = {}
        created: list[PaymentReconciliationRecord] = []
        now = _utc_now()

        for item in provider_items:
            inst = (
                by_id.get(item.internal_instruction_id) if item.internal_instruction_id else None
            ) or (
                by_ref.get(item.provider_instruction_ref) if item.provider_instruction_ref else None
            )

            rec_status: str
            reason: str | None = None
            if item.provider_transaction_ref in seen_txn_refs:
                rec_status = "DUPLICATE_PROVIDER_RECORD"
                reason = "Duplicate provider transaction reference in reconciliation batch."
            else:
                seen_txn_refs.add(item.provider_transaction_ref)
                if inst is None:
                    rec_status = "UNKNOWN_REFERENCE"
                    reason = "Provider transaction does not match any project payment instruction."
                elif item.currency_code != inst.currency_code:
                    rec_status = "CURRENCY_MISMATCH"
                    reason = (
                        f"Expected {inst.currency_code}, provider reported {item.currency_code}."
                    )
                elif item.amount.quantize(Decimal("0.01")) != inst.amount.quantize(Decimal("0.01")):
                    rec_status = "AMOUNT_MISMATCH"
                    reason = f"Expected {inst.amount:.2f}, provider reported {item.amount:.2f}."
                elif item.provider_status.upper() in (
                    "SANDBOX_FAILED",
                    "FAILED",
                    "SANDBOX_REVERSED",
                    "REVERSED",
                ):
                    rec_status = "FAILED_OR_REVERSED"
                    reason = f"Provider reported non-success status '{item.provider_status}'."
                elif item.provider_status.upper() in (
                    "SANDBOX_PROCESSING",
                    "PROCESSING",
                    "PENDING",
                    "SANDBOX_ACCEPTED",
                ):
                    rec_status = "PENDING_PROVIDER"
                    reason = f"Provider transaction still pending ('{item.provider_status}')."
                elif (
                    item.is_settlement_confirmed
                    and inst.execution_status != "PROVIDER_CONFIRMED_SUCCESS"
                ):
                    rec_status = "SETTLEMENT_UNREFLECTED"
                    reason = (
                        "Provider confirmed settlement not yet reflected "
                        "in internal execution state."
                    )
                else:
                    rec_status = "MATCHED"

            if inst is not None:
                matched_instruction_ids.add(inst.id)
                instruction_outcomes.setdefault(inst.id, set()).add(rec_status)

            row = PaymentReconciliationRecord(
                project_id=auth.project_id,
                report_batch_id=payload.report_batch_id,
                provider_id=adapter.capabilities.provider_id,
                provider_transaction_ref=item.provider_transaction_ref,
                instruction_id=inst.id if inst else None,
                milestone_id=inst.milestone_id if inst else None,
                expected_amount=inst.amount if inst else None,
                provider_amount=item.amount.quantize(Decimal("0.01")),
                currency_code=item.currency_code,
                provider_status=item.provider_status,
                reconciliation_status=rec_status,
                exception_reason=reason,
                matched_at=now,
                is_sandbox=True,
            )
            session.add(row)
            created.append(row)

        for inst in instructions:
            if inst.id not in matched_instruction_ids and inst.execution_status in (
                "SUBMITTED_TO_PROVIDER",
                "PROCESSING",
                "PROVIDER_CONFIRMED_SUCCESS",
                "RECONCILIATION_REQUIRED",
            ):
                missing_row = PaymentReconciliationRecord(
                    project_id=auth.project_id,
                    report_batch_id=payload.report_batch_id,
                    provider_id=adapter.capabilities.provider_id,
                    provider_transaction_ref=None,
                    instruction_id=inst.id,
                    milestone_id=inst.milestone_id,
                    expected_amount=inst.amount,
                    provider_amount=None,
                    currency_code=inst.currency_code,
                    provider_status=None,
                    reconciliation_status="MISSING_PROVIDER_RECORD",
                    exception_reason=(
                        "Internal instruction missing from provider reconciliation report."
                    ),
                    matched_at=now,
                    is_sandbox=True,
                )
                session.add(missing_row)
                created.append(missing_row)
                instruction_outcomes.setdefault(inst.id, set()).add("MISSING_PROVIDER_RECORD")

        # Update distinct reconciliation state on each covered instruction:
        # MATCHED ONLY if every record for that instruction in this batch was MATCHED.
        for inst in instructions:
            outcomes = instruction_outcomes.get(inst.id)
            if not outcomes:
                continue
            inst.last_reconciliation_batch_id = payload.report_batch_id
            if outcomes == {"MATCHED"} and inst.execution_status == "PROVIDER_CONFIRMED_SUCCESS":
                inst.reconciliation_status = "MATCHED"
                inst.reconciled_at = now
            else:
                inst.reconciliation_status = "EXCEPTION"
                inst.reconciled_at = None

        session.flush()
        counts = dict(Counter(r.reconciliation_status for r in created))
        self._record_event(
            session,
            project_id=auth.project_id,
            event_type="RECONCILIATION_BATCH_EXECUTED",
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=adapter.capabilities.provider_id,
            metadata={
                "report_batch_id": payload.report_batch_id,
                "counts": counts,
                "is_simulated": True,
            },
            request_id=request_id,
        )
        return created

    def resolve_reconciliation_exception(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        record_id: uuid.UUID,
        payload: SandboxExceptionResolveRequest,
        request_id: str,
    ) -> PaymentReconciliationRecord:
        self._require_sandbox_mode()
        self._require_role(auth, frozenset({RoleCode.FINANCE_APPROVER}))
        row = session.scalar(
            select(PaymentReconciliationRecord).where(
                PaymentReconciliationRecord.id == record_id,
                PaymentReconciliationRecord.project_id == auth.project_id,
            )
        )
        if row is None:
            raise AppError(
                code="RECONCILIATION_RECORD_NOT_FOUND",
                message="Reconciliation record not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        row.reviewed_by = auth.user_id
        row.reviewed_at = _utc_now()
        row.resolution_notes = payload.resolution_notes
        session.flush()
        self._record_event(
            session,
            project_id=auth.project_id,
            instruction_id=row.instruction_id,
            event_type="RECONCILIATION_EXCEPTION_REVIEWED",
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            provider_id=row.provider_id,
            provider_ref=row.provider_transaction_ref,
            notes=payload.resolution_notes,
            metadata={"reconciliation_status": row.reconciliation_status, "is_simulated": True},
            request_id=request_id,
        )
        return row
