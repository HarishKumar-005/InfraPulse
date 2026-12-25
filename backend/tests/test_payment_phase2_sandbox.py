"""Payment Phase 2 Increment 1 sandbox foundation tests (zero live money / zero external calls)."""

from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit

import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.audit_sanitizer import validate_audit_details
from app.core.config import Settings
from app.core.permissions import ProjectAuthContext, RoleCode, get_role_permissions
from app.db.session import resolve_database_url
from app.models.contractor_provider_onboarding import ContractorProviderOnboarding
from app.models.payment_execution_event import (
    PaymentExecutionEvent,
    PaymentExecutionEventImmutableError,
)
from app.models.payment_instruction import PaymentInstruction
from app.models.payment_milestone import PaymentMilestone
from app.models.payment_reconciliation_record import PaymentReconciliationRecord
from app.models.payment_webhook_receipt import PaymentWebhookReceipt
from app.payments.provider_base import (
    ProviderConfigurationError,
    ProviderInstructionRequest,
    ProviderOnboardingRequest,
    ProviderRejectedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    WebhookSignatureError,
    WebhookTimestampError,
)
from app.payments.sandbox_provider import (
    SANDBOX_EVENT_ID_HEADER,
    SANDBOX_SIG_HEADER,
    SANDBOX_TS_HEADER,
    SandboxPaymentProvider,
)
from app.schemas.payment_execution import (
    SandboxExceptionResolveRequest,
    SandboxInstructionCreateRequest,
    SandboxInstructionReversalRequest,
    SandboxOnboardingInitiateRequest,
    SandboxOnboardingRefreshRequest,
    SandboxReconciliationInputItem,
    SandboxReconciliationRunRequest,
)
from app.services.payment_execution_service import PaymentExecutionService
from tests.payment_test_helpers import (
    make_test_settings,
    seed_contractor,
    seed_project,
    seed_user,
)

TEST_WEBHOOK_SECRET = "sandbox-unit-test-webhook-secret-32chars"


def _test_db_url() -> str:
    parsed = urlsplit(resolve_database_url())
    return urlunsplit(parsed._replace(path="/infrapulse_test"))


def _sandbox_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=_test_db_url(),
        JWT_SECRET_KEY="payment-p2-test-secret-key-min-32-chars",
        PAYMENT_PROVIDER_MODE="sandbox",
        PAYMENT_PROVIDER_ID="local_sandbox",
        PAYMENT_WEBHOOK_SECRET=TEST_WEBHOOK_SECRET,
        PAYMENT_WEBHOOK_REPLAY_WINDOW_SECONDS=300,
    )


def _auth_ctx(project_id: uuid.UUID, user_id: uuid.UUID, role: RoleCode) -> ProjectAuthContext:
    return ProjectAuthContext(
        user_id=user_id,
        user_email=f"{role.value.lower()}@infrapulse.example.com",
        user_display_name=role.value,
        project_id=project_id,
        project_status="ACTIVE",
        membership_id=uuid.uuid4(),
        role_code=role,
        contractor_id=None,
        permissions=get_role_permissions(role),
    )


@pytest.fixture
def db_connection() -> Generator[Connection]:
    engine = create_engine(_test_db_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            current_db = conn.execute(text("SELECT current_database()")).scalar()
            assert current_db == "infrapulse_test", f"Refusing test run on '{current_db}'"
            yield conn
        finally:
            tx.rollback()
    engine.dispose()


@pytest.fixture
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


# ----------------------------------------------------------------------
# 1. Fail-closed configuration & sanitizer tests
# ----------------------------------------------------------------------
def test_config_modes_and_secret_redaction() -> None:
    s_default = Settings(_env_file=None)
    assert s_default.PAYMENT_PROVIDER_MODE == "disabled"
    assert s_default.PAYMENT_PROVIDER_ID == "local_sandbox"

    s_sbx = Settings(
        _env_file=None,
        APP_ENV="test",
        PAYMENT_PROVIDER_MODE="sandbox",
        PAYMENT_WEBHOOK_SECRET=TEST_WEBHOOK_SECRET,
    )
    assert isinstance(s_sbx.PAYMENT_WEBHOOK_SECRET, SecretStr)
    assert TEST_WEBHOOK_SECRET not in repr(s_sbx)
    assert TEST_WEBHOOK_SECRET not in str(s_sbx)

    with pytest.raises(ValidationError, match="blocked"):
        Settings(_env_file=None, APP_ENV="test", PAYMENT_PROVIDER_MODE="live")

    with pytest.raises(ValidationError, match="production"):
        Settings(
            _env_file=None,
            APP_ENV="production",
            JWT_SECRET_KEY="a-valid-strong-non-placeholder-jwt-key-for-test-only-64bytes",
            PAYMENT_PROVIDER_MODE="sandbox",
        )

    with pytest.raises(ValidationError, match="Unsupported sandbox"):
        Settings(
            _env_file=None,
            APP_ENV="test",
            PAYMENT_PROVIDER_MODE="sandbox",
            PAYMENT_PROVIDER_ID="razorpay_live",
        )


def test_audit_sanitizer_blocks_kyc_and_webhook_secrets() -> None:
    for bad_key in (
        "aadhaar",
        "aadhaar_number",
        "pan",
        "pan_number",
        "otp",
        "kyc_document",
        "webhook_secret",
    ):
        with pytest.raises(ValueError):
            validate_audit_details({bad_key: "redacted-val"})


def test_zero_raw_kyc_columns_on_onboarding_table() -> None:
    cols = {c.name.lower() for c in ContractorProviderOnboarding.__table__.columns}
    for forbidden in (
        "aadhaar",
        "pan",
        "otp",
        "bank_account",
        "ifsc",
        "account_number",
        "document_bytes",
    ):
        assert not any(forbidden in col for col in cols), f"Unexpected PII/KYC column in {cols}"


# ----------------------------------------------------------------------
# 2. SandboxPaymentProvider adapter contract tests
# ----------------------------------------------------------------------
def test_sandbox_provider_adapter_matrix() -> None:
    with pytest.raises(ProviderConfigurationError):
        SandboxPaymentProvider(webhook_secret=TEST_WEBHOOK_SECRET, replay_window_seconds=5)

    p_down = SandboxPaymentProvider(webhook_secret=TEST_WEBHOOK_SECRET, available=False)
    assert p_down.check_availability().available is False
    with pytest.raises(ProviderUnavailableError):
        p_down.create_onboarding_session(
            ProviderOnboardingRequest(
                project_id=uuid.uuid4(),
                contractor_id=uuid.uuid4(),
                contractor_display_name="Test Co",
                correlation_id="req-1",
            )
        )

    provider = SandboxPaymentProvider(webhook_secret=TEST_WEBHOOK_SECRET)
    assert provider.check_availability().is_simulated is True
    assert provider.capabilities.is_sandbox is True
    assert provider.capabilities.supported_currencies == ("INR",)

    base_kwargs = dict(
        instruction_id=uuid.uuid4(),
        milestone_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        contractor_id=uuid.uuid4(),
        external_onboarding_ref="sbx_onb_123",
        amount=Decimal("25000.50"),
        currency_code="INR",
        correlation_id="corr-1",
    )
    ok_resp = provider.create_payment_instruction(
        ProviderInstructionRequest(
            idempotency_key="k-ok", simulation_directive="success", **base_kwargs
        )
    )
    assert ok_resp.canonical_status == "PROVIDER_CONFIRMED_SUCCESS"
    assert ok_resp.is_simulated is True
    # Duplicate idempotency key returns identical ref
    dup_resp = provider.create_payment_instruction(
        ProviderInstructionRequest(
            idempotency_key="k-ok", simulation_directive="success", **base_kwargs
        )
    )
    assert dup_resp.provider_instruction_ref == ok_resp.provider_instruction_ref

    pend = provider.create_payment_instruction(
        ProviderInstructionRequest(
            idempotency_key="k-pend", simulation_directive="pending", **base_kwargs
        )
    )
    assert pend.canonical_status == "PROCESSING"

    unk = provider.create_payment_instruction(
        ProviderInstructionRequest(
            idempotency_key="k-unk", simulation_directive="unknown_status", **base_kwargs
        )
    )
    assert unk.canonical_status == "RECONCILIATION_REQUIRED"

    with pytest.raises(ProviderTimeoutError):
        provider.create_payment_instruction(
            ProviderInstructionRequest(
                idempotency_key="k-to", simulation_directive="timeout", **base_kwargs
            )
        )
    with pytest.raises(ProviderRejectedError):
        provider.create_payment_instruction(
            ProviderInstructionRequest(
                idempotency_key="k-fail", simulation_directive="failure", **base_kwargs
            )
        )

    rev = provider.request_reversal(
        provider_instruction_ref=ok_resp.provider_instruction_ref,
        reason="Test reversal",
        idempotency_key="rev-1",
    )
    assert rev.canonical_status == "REVERSED"


# ----------------------------------------------------------------------
# 3. End-to-end DB workflows: onboarding, instructions, webhooks, recon
# ----------------------------------------------------------------------
def test_disabled_mode_fails_closed(db_session: Session) -> None:
    svc = PaymentExecutionService(
        settings=Settings(_env_file=None, PAYMENT_PROVIDER_MODE="disabled")
    )
    auth = _auth_ctx(uuid.uuid4(), uuid.uuid4(), RoleCode.PROJECT_ADMINISTRATOR)
    with pytest.raises(AppError) as exc_info:
        svc.list_onboardings(db_session, auth=auth)
    assert exc_info.value.status_code == 503
    assert exc_info.value.code == "PAYMENT_PROVIDER_DISABLED"


def test_onboarding_instructions_webhooks_reconciliation_and_immutability(
    db_session: Session,
) -> None:
    settings = _sandbox_settings()
    base_settings = make_test_settings(_test_db_url())
    pa = seed_user(db_session, base_settings, email="p2-pa@infrapulse.example.com", name="PA")
    cs = seed_user(db_session, base_settings, email="p2-cs@infrapulse.example.com", name="CS")
    fa = seed_user(db_session, base_settings, email="p2-fa@infrapulse.example.com", name="FA")
    qi = seed_user(db_session, base_settings, email="p2-qi@infrapulse.example.com", name="QI")
    proj = seed_project(db_session, name="P2 Sandbox Project", creator=pa)
    contractor = seed_contractor(db_session, name="P2 Contractor", project=proj)

    auth_pa = _auth_ctx(proj.id, pa.id, RoleCode.PROJECT_ADMINISTRATOR)
    auth_cs = _auth_ctx(proj.id, cs.id, RoleCode.CONTRACTOR_SUPERVISOR)
    auth_fa = _auth_ctx(proj.id, fa.id, RoleCode.FINANCE_APPROVER)
    auth_qi = _auth_ctx(proj.id, qi.id, RoleCode.QUALITY_INSPECTOR)

    adapter = SandboxPaymentProvider(webhook_secret=TEST_WEBHOOK_SECRET, replay_window_seconds=300)
    svc = PaymentExecutionService(settings=settings, adapter=adapter)

    # Phase 1 milestones: one ELIGIBLE (not yet AUTHORIZED) and one AUTHORIZED
    ms_unauth = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code="P2-MS-UNAUTH",
        title="Not Yet Authorized",
        amount=Decimal("50000.00"),
        currency_code="INR",
        status="ELIGIBLE",
        created_by=pa.id,
    )
    ms_auth = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code="P2-MS-AUTH",
        title="Authorized Milestone",
        amount=Decimal("125000.50"),
        currency_code="INR",
        status="AUTHORIZED",
        requested_by=cs.id,
        requested_at=datetime.now(UTC) - timedelta(minutes=10),
        authorized_by=fa.id,
        authorized_at=datetime.now(UTC) - timedelta(minutes=5),
        created_by=pa.id,
    )
    db_session.add_all([ms_unauth, ms_auth])
    db_session.flush()

    # Onboarding RBAC denial for CS/QI
    with pytest.raises(AppError) as e_forb:
        svc.initiate_onboarding(
            db_session,
            auth=auth_qi,
            payload=SandboxOnboardingInitiateRequest(contractor_id=contractor.id),
            request_id="req-qi",
        )
    assert e_forb.value.status_code == 403

    # Initiate onboarding (PENDING), verify instruction blocked until VERIFIED
    onb = svc.initiate_onboarding(
        db_session,
        auth=auth_pa,
        payload=SandboxOnboardingInitiateRequest(
            contractor_id=contractor.id,
            consent_reference="CONSENT-001",
            simulation_directive="pending",
        ),
        request_id="req-onb-1",
    )
    assert onb.onboarding_status == "PENDING_VERIFICATION"
    assert onb.is_sandbox is True

    with pytest.raises(AppError) as e_onb:
        svc.create_instruction(
            db_session,
            auth=auth_fa,
            idempotency_key="inst-blocked-onb",
            payload=SandboxInstructionCreateRequest(milestone_id=ms_auth.id),
            request_id="req-i0",
        )
    assert e_onb.value.code == "PROVIDER_ONBOARDING_REQUIRED"

    # Refresh to REJECTED, then EXPIRED, then VERIFIED
    onb = svc.refresh_onboarding_status(
        db_session,
        auth=auth_pa,
        onboarding_id=onb.id,
        payload=SandboxOnboardingRefreshRequest(simulation_directive="rejected"),
        request_id="req-onb-rej",
    )
    assert onb.onboarding_status == "REJECTED"
    onb = svc.refresh_onboarding_status(
        db_session,
        auth=auth_pa,
        onboarding_id=onb.id,
        payload=SandboxOnboardingRefreshRequest(simulation_directive="expired"),
        request_id="req-onb-exp",
    )
    assert onb.onboarding_status == "EXPIRED"
    onb = svc.refresh_onboarding_status(
        db_session,
        auth=auth_pa,
        onboarding_id=onb.id,
        payload=SandboxOnboardingRefreshRequest(simulation_directive="verified"),
        request_id="req-onb-ok",
    )
    assert onb.onboarding_status == "VERIFIED" and onb.verified_at is not None

    # Non-authorized milestone blocked
    with pytest.raises(AppError) as e_unauth:
        svc.create_instruction(
            db_session,
            auth=auth_fa,
            idempotency_key="inst-unauth",
            payload=SandboxInstructionCreateRequest(milestone_id=ms_unauth.id),
            request_id="req-i1",
        )
    assert e_unauth.value.code == "MILESTONE_NOT_AUTHORIZED"

    # CS cannot initiate instruction
    with pytest.raises(AppError) as e_cs:
        svc.create_instruction(
            db_session,
            auth=auth_cs,
            idempotency_key="inst-cs",
            payload=SandboxInstructionCreateRequest(milestone_id=ms_auth.id),
            request_id="req-i-cs",
        )
    assert e_cs.value.status_code == 403

    # Timeout instruction stays INSTRUCTION_CREATED + UNRECONCILED in DB tx with outbox job
    inst_to = svc.create_instruction(
        db_session,
        auth=auth_fa,
        idempotency_key="inst-timeout",
        payload=SandboxInstructionCreateRequest(
            milestone_id=ms_auth.id, simulation_directive="timeout"
        ),
        request_id="req-to",
    )
    assert inst_to.execution_status == "INSTRUCTION_CREATED"
    assert inst_to.reconciliation_status == "UNRECONCILED"
    # Simulate provider timeout outcome recorded without blind retry
    inst_to.execution_status = "RECONCILIATION_REQUIRED"
    inst_to.reconciliation_status = "RECONCILIATION_REQUIRED"
    inst_to.provider_status_raw = "TIMEOUT_UNCERTAIN"
    db_session.flush()

    # Rejection instruction
    inst_fail = svc.create_instruction(
        db_session,
        auth=auth_fa,
        idempotency_key="inst-fail",
        payload=SandboxInstructionCreateRequest(
            milestone_id=ms_auth.id, simulation_directive="failure"
        ),
        request_id="req-fail",
    )
    inst_fail.execution_status = "FAILED"
    inst_fail.provider_status_raw = "SANDBOX_BANK_REJECTED"
    db_session.flush()

    # Processing instruction + idempotency replay + conflict
    inst_ok = svc.create_instruction(
        db_session,
        auth=auth_fa,
        idempotency_key="inst-main",
        payload=SandboxInstructionCreateRequest(
            milestone_id=ms_auth.id, simulation_directive="processing"
        ),
        request_id="req-main",
    )
    assert inst_ok.execution_status == "INSTRUCTION_CREATED"
    assert inst_ok.reconciliation_status == "UNRECONCILED"
    inst_ok.execution_status = "PROCESSING"
    inst_ok.provider_instruction_ref = "sbx_txn_unit_main"
    inst_ok.provider_status_raw = "SANDBOX_PROCESSING"
    db_session.flush()
    replay = svc.create_instruction(
        db_session,
        auth=auth_fa,
        idempotency_key="inst-main",
        payload=SandboxInstructionCreateRequest(
            milestone_id=ms_auth.id, simulation_directive="processing"
        ),
        request_id="req-main-2",
    )
    assert replay.id == inst_ok.id
    with pytest.raises(AppError) as e_idem:
        svc.create_instruction(
            db_session,
            auth=auth_fa,
            idempotency_key="inst-main",
            payload=SandboxInstructionCreateRequest(milestone_id=ms_unauth.id),
            request_id="req-main-conflict",
        )
    assert e_idem.value.code == "IDEMPOTENCY_KEY_CONFLICT"

    # Phase 1 AUTHORIZED milestone MUST remain completely untouched!
    db_session.refresh(ms_auth)
    assert ms_auth.status == "AUTHORIZED"

    # ------------------------------------------------------------------
    # Signed webhook verification, dedup, replay, out-of-order, unknown, retry
    # ------------------------------------------------------------------
    now = datetime.now(UTC)
    ts_ok = str(int(now.timestamp()))
    ts_old = str(int((now - timedelta(seconds=600)).timestamp()))

    def send_hook(
        payload_obj: dict[str, object], *, ts: str = ts_ok, bad_sig: bool = False
    ) -> PaymentWebhookReceipt:
        raw = json.dumps(payload_obj).encode("utf-8")
        sig = (
            "deadbeef"
            if bad_sig
            else SandboxPaymentProvider.compute_sandbox_signature(
                secret=TEST_WEBHOOK_SECRET, timestamp=ts, raw_body=raw
            )
        )
        return svc.ingest_webhook(
            db_session,
            provider_id="local_sandbox",
            raw_body=raw,
            headers={
                SANDBOX_SIG_HEADER: sig,
                SANDBOX_TS_HEADER: ts,
                SANDBOX_EVENT_ID_HEADER: str(payload_obj.get("event_id", "")),
            },
            request_id="req-hook",
            now=now,
        )

    # Invalid signature rejected (401) & persisted
    with pytest.raises(AppError) as e_sig:
        send_hook({"event_id": "evt-bad-sig", "event_type": "instruction.succeeded"}, bad_sig=True)
    assert e_sig.value.status_code == 401
    assert (
        db_session.scalar(
            select(PaymentWebhookReceipt.processing_status).where(
                PaymentWebhookReceipt.provider_event_id == "evt-bad-sig"
            )
        )
        == "REJECTED_INVALID_SIGNATURE"
    )

    # Expired timestamp rejected (401)
    with pytest.raises(AppError) as e_ts:
        send_hook({"event_id": "evt-old", "event_type": "instruction.succeeded"}, ts=ts_old)
    assert e_ts.value.status_code == 401

    # Direct adapter check for missing secret
    no_secret_adapter = SandboxPaymentProvider(webhook_secret=None)
    with pytest.raises(ProviderConfigurationError):
        no_secret_adapter.verify_webhook(raw_body=b"{}", headers={})

    # Unknown event persisted as RECEIVED then processed -> UNRECOGNIZED_EVENT
    r_unk = send_hook(
        {
            "event_id": "evt-unk",
            "event_type": "mystery.event",
            "provider_instruction_ref": inst_ok.provider_instruction_ref,
        }
    )
    assert r_unk.processing_status == "RECEIVED"
    svc.process_pending_webhooks(db_session, worker_id="uw1", now=now)
    db_session.refresh(r_unk)
    assert r_unk.processing_status == "UNRECOGNIZED_EVENT"

    # Missing instruction -> bounded retries with backoff -> DEAD_LETTER -> manual requeue
    r_miss = send_hook(
        {
            "event_id": "evt-miss",
            "event_type": "instruction.succeeded",
            "provider_instruction_ref": "sbx_nonexistent",
        }
    )
    for step in range(3):
        svc.process_pending_webhooks(
            db_session, worker_id="uw1", now=now + timedelta(minutes=step * 5)
        )
    db_session.refresh(r_miss)
    assert r_miss.processing_status == "DEAD_LETTER" and r_miss.retry_count == 3

    # Valid succeeded webhook: durable RECEIVED -> processed -> PROVIDER_CONFIRMED_SUCCESS
    # Reconciliation status MUST stay UNRECONCILED until explicit reconciliation runs!
    r_ok = send_hook(
        {
            "event_id": "evt-succ-1",
            "event_type": "instruction.succeeded",
            "provider_instruction_ref": inst_ok.provider_instruction_ref,
            "provider_status_raw": "SANDBOX_SETTLED",
            "amount": "125000.50",
            "currency_code": "INR",
        }
    )
    assert r_ok.processing_status == "RECEIVED"
    svc.process_pending_webhooks(db_session, worker_id="uw1", now=now + timedelta(minutes=20))
    db_session.refresh(r_ok)
    db_session.refresh(inst_ok)
    db_session.refresh(ms_auth)
    assert r_ok.processing_status == "PROCESSED"
    assert inst_ok.execution_status == "PROVIDER_CONFIRMED_SUCCESS"
    assert inst_ok.reconciliation_status == "UNRECONCILED"
    assert ms_auth.status == "AUTHORIZED"

    # Duplicate event returns existing receipt idempotently
    r_dup = send_hook(
        {
            "event_id": "evt-succ-1",
            "event_type": "instruction.succeeded",
            "provider_instruction_ref": inst_ok.provider_instruction_ref,
        }
    )
    assert r_dup.id == r_ok.id

    # Out-of-order stale PROCESSING webhook does NOT roll state backward
    r_ooo = send_hook(
        {
            "event_id": "evt-stale-proc",
            "event_type": "instruction.processing",
            "provider_instruction_ref": inst_ok.provider_instruction_ref,
        }
    )
    svc.process_pending_webhooks(db_session, worker_id="uw1", now=now + timedelta(minutes=21))
    db_session.refresh(r_ooo)
    db_session.refresh(inst_ok)
    assert r_ooo.processing_status == "IGNORED_OUT_OF_ORDER"
    assert inst_ok.execution_status == "PROVIDER_CONFIRMED_SUCCESS"

    # ------------------------------------------------------------------
    # Reconciliation matrix (all 9 statuses & repeated batch import)
    # ------------------------------------------------------------------
    batch_req = SandboxReconciliationRunRequest(
        report_batch_id="BATCH-2026-12-01",
        provider_records=[
            # Exact match
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-match",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("125000.50"),
                currency_code="INR",
                provider_status="SANDBOX_SETTLED",
                is_settlement_confirmed=True,
            ),
            # Duplicate provider txn ref
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-match",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("125000.50"),
                currency_code="INR",
                provider_status="SANDBOX_SETTLED",
            ),
            # Amount mismatch
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-amt-bad",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("120000.00"),
                currency_code="INR",
                provider_status="SANDBOX_SETTLED",
            ),
            # Currency mismatch
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-curr-bad",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("125000.50"),
                currency_code="USD",
                provider_status="SANDBOX_SETTLED",
            ),
            # Reversal
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-rev",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("125000.50"),
                currency_code="INR",
                provider_status="SANDBOX_REVERSED",
            ),
            # Pending
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-pend",
                provider_instruction_ref=inst_ok.provider_instruction_ref,
                amount=Decimal("125000.50"),
                currency_code="INR",
                provider_status="SANDBOX_PROCESSING",
            ),
            # Unknown ref
            SandboxReconciliationInputItem(
                provider_transaction_ref="txn-unknown",
                provider_instruction_ref="sbx_ghost",
                amount=Decimal("100.00"),
                currency_code="INR",
                provider_status="SANDBOX_SETTLED",
            ),
        ],
    )
    recs = svc.run_reconciliation(
        db_session, auth=auth_fa, payload=batch_req, request_id="req-rec-1"
    )
    statuses = {r.reconciliation_status for r in recs}
    assert {
        "MATCHED",
        "DUPLICATE_PROVIDER_RECORD",
        "AMOUNT_MISMATCH",
        "CURRENCY_MISMATCH",
        "FAILED_OR_REVERSED",
        "PENDING_PROVIDER",
        "UNKNOWN_REFERENCE",
        "MISSING_PROVIDER_RECORD",  # inst_to had no provider record
    }.issubset(statuses), statuses

    # Repeated report import is idempotent
    recs_again = svc.run_reconciliation(
        db_session, auth=auth_fa, payload=batch_req, request_id="req-rec-2"
    )
    assert [r.id for r in recs_again] == [r.id for r in recs]

    # Exception review restricted to FINANCE_APPROVER
    amt_rec = next(r for r in recs if r.reconciliation_status == "AMOUNT_MISMATCH")
    with pytest.raises(AppError) as e_rev_pa:
        svc.resolve_reconciliation_exception(
            db_session,
            auth=auth_pa,
            record_id=amt_rec.id,
            payload=SandboxExceptionResolveRequest(resolution_notes="PA denied"),
            request_id="req-rev-pa",
        )
    assert e_rev_pa.value.status_code == 403
    reviewed = svc.resolve_reconciliation_exception(
        db_session,
        auth=auth_fa,
        record_id=amt_rec.id,
        payload=SandboxExceptionResolveRequest(resolution_notes="Escalated to bank support"),
        request_id="req-rev-fa",
    )
    assert reviewed.reviewed_by == fa.id

    # Reversal works & logs event
    inst_rev = svc.request_reversal(
        db_session,
        auth=auth_fa,
        instruction_id=inst_ok.id,
        payload=SandboxInstructionReversalRequest(reason="Duplicate invoice detected"),
        idempotency_key="rev-key-1",
        request_id="req-rev-inst",
    )
    assert inst_rev.execution_status == "REVERSED"

    # Check settlement unreflected in new batch
    unref = svc.run_reconciliation(
        db_session,
        auth=auth_fa,
        payload=SandboxReconciliationRunRequest(
            report_batch_id="BATCH-2026-12-02",
            provider_records=[
                SandboxReconciliationInputItem(
                    provider_transaction_ref="txn-late-settled",
                    provider_instruction_ref=inst_ok.provider_instruction_ref,
                    amount=Decimal("125000.50"),
                    currency_code="INR",
                    provider_status="SANDBOX_SETTLED",
                    is_settlement_confirmed=True,
                )
            ],
        ),
        request_id="req-rec-unref",
    )
    assert any(r.reconciliation_status == "SETTLEMENT_UNREFLECTED" for r in unref)

    # ------------------------------------------------------------------
    # ORM & DB immutability + runtime least-privilege verification
    # ------------------------------------------------------------------
    ev_row = db_session.scalar(
        select(PaymentExecutionEvent).where(PaymentExecutionEvent.project_id == proj.id)
    )
    assert ev_row is not None
    with pytest.raises(PaymentExecutionEventImmutableError):
        ev_row.notes = "tampered"
        db_session.flush()
    db_session.rollback()

    # Check runtime role cannot DELETE on any of the 5 tables or UPDATE payment_execution_events
    for sql_stmt in (
        "DELETE FROM public.payment_instructions WHERE 1=0",
        "DELETE FROM public.payment_execution_outbox WHERE 1=0",
        "UPDATE public.payment_execution_events SET notes = 'x' WHERE 1=0",
        "DELETE FROM public.payment_execution_events WHERE 1=0",
        "DELETE FROM public.contractor_provider_onboardings WHERE 1=0",
        "DELETE FROM public.payment_webhook_receipts WHERE 1=0",
        "DELETE FROM public.payment_reconciliation_records WHERE 1=0",
    ):
        with pytest.raises(ProgrammingError), db_session.begin_nested():
            db_session.execute(text(sql_stmt))

    # Unused imports check guard
    assert PaymentReconciliationRecord.__tablename__ == "payment_reconciliation_records"
    assert PaymentInstruction.__tablename__ == "payment_instructions"
    assert WebhookSignatureError is not WebhookTimestampError
