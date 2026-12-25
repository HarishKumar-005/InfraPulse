"""Payment Phase 2 pre-provider hardening tests: outbox, async webhooks, concurrency, RBAC."""

from __future__ import annotations

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import sessionmaker

from app.api.v1.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.payment_execution_outbox import PaymentExecutionOutboxJob
from app.models.payment_instruction import PaymentInstruction
from app.models.payment_milestone import PaymentMilestone
from app.payments.provider_base import ProviderInstructionRequest, ProviderUnavailableError
from app.payments.sandbox_provider import (
    SANDBOX_EVENT_ID_HEADER,
    SANDBOX_SIG_HEADER,
    SANDBOX_TS_HEADER,
    SandboxPaymentProvider,
)
from app.services.payment_execution_service import PaymentExecutionService
from tests.db_cleanup import (
    assert_isolated_test_database,
    build_test_admin_url,
    delete_test_audit_events,
    delete_test_payment_records,
    load_test_env_map,
    resolve_test_db_name,
)
from tests.payment_test_helpers import (
    grant_platform_admin,
    login_headers,
    seed_contractor,
    seed_membership,
    seed_project,
    seed_user,
)

TEST_SECRET = "hardening-test-webhook-secret-32-chars"


def _test_db_url() -> str:
    parsed = urlsplit(resolve_database_url())
    return urlunsplit(parsed._replace(path="/infrapulse_test"))


def _sandbox_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=_test_db_url(),
        JWT_SECRET_KEY="hardening-test-jwt-secret-key-min-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=200,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=200,
        PAYMENT_PROVIDER_MODE="sandbox",
        PAYMENT_PROVIDER_ID="local_sandbox",
        PAYMENT_WEBHOOK_SECRET=TEST_SECRET,
        PAYMENT_WEBHOOK_REPLAY_WINDOW_SECONDS=300,
    )


def _cleanup_p2_project(
    *, proj_ids: list[uuid.UUID], user_ids: list[uuid.UUID], contractor_ids: list[uuid.UUID]
) -> None:
    cfg = load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    test_db = resolve_test_db_name(cfg)
    admin_eng = create_engine(build_test_admin_url(cfg), future=True)
    try:
        with admin_eng.begin() as conn:
            assert_isolated_test_database(conn, expected_test_db=test_db, dev_db=dev_db)
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            conn.execute(
                text(
                    "ALTER TABLE public.payment_execution_events "
                    "DISABLE TRIGGER trg_payment_exec_events_immutable"
                )
            )
            p_list = [str(p) for p in proj_ids]
            conn.execute(
                text(
                    "DELETE FROM payment_webhook_receipts "
                    "WHERE instruction_id IN ("
                    "SELECT id FROM payment_instructions WHERE project_id::text = ANY(:p))"
                    " OR provider_event_id LIKE 'hrd-%'"
                ),
                {"p": p_list},
            )
            conn.execute(
                text("DELETE FROM payment_execution_outbox WHERE project_id::text = ANY(:p)"),
                {"p": p_list},
            )
            conn.execute(
                text("DELETE FROM payment_reconciliation_records WHERE project_id::text = ANY(:p)"),
                {"p": p_list},
            )
            conn.execute(
                text("DELETE FROM payment_execution_events WHERE project_id::text = ANY(:p)"),
                {"p": p_list},
            )
            conn.execute(
                text("DELETE FROM payment_instructions WHERE project_id::text = ANY(:p)"),
                {"p": p_list},
            )
            conn.execute(
                text(
                    "DELETE FROM contractor_provider_onboardings WHERE project_id::text = ANY(:p)"
                ),
                {"p": p_list},
            )
            conn.execute(
                text(
                    "ALTER TABLE public.payment_execution_events "
                    "ENABLE ALWAYS TRIGGER trg_payment_exec_events_immutable"
                )
            )
        for pid in proj_ids:
            delete_test_payment_records(project_id=pid)
            delete_test_audit_events(project_id=pid)
        delete_test_audit_events(user_ids=user_ids)
        with admin_eng.begin() as conn:
            assert_isolated_test_database(conn, expected_test_db=test_db, dev_db=dev_db)
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            conn.execute(
                text("DELETE FROM project_contractors WHERE project_id::text = ANY(:p)"),
                {"p": [str(p) for p in proj_ids]},
            )
            conn.execute(
                text("DELETE FROM user_project_roles WHERE project_id::text = ANY(:p)"),
                {"p": [str(p) for p in proj_ids]},
            )
            conn.execute(
                text("DELETE FROM auth_refresh_sessions WHERE user_id::text = ANY(:u)"),
                {"u": [str(u) for u in user_ids]},
            )
            conn.execute(
                text("DELETE FROM user_platform_roles WHERE user_id::text = ANY(:u)"),
                {"u": [str(u) for u in user_ids]},
            )
            conn.execute(
                text("DELETE FROM projects WHERE id::text = ANY(:p)"),
                {"p": [str(p) for p in proj_ids]},
            )
            conn.execute(
                text("DELETE FROM contractors WHERE id::text = ANY(:c)"),
                {"c": [str(c) for c in contractor_ids]},
            )
            conn.execute(
                text("DELETE FROM users WHERE id::text = ANY(:u)"),
                {"u": [str(u) for u in user_ids]},
            )
    finally:
        admin_eng.dispose()


def test_durable_outbox_async_webhook_concurrency_and_rbac() -> None:
    """Real multi-session test against infrapulse_test verifying SKIP LOCKED & strict RBAC."""
    settings = _sandbox_settings()
    engine = create_engine(_test_db_url(), pool_pre_ping=True, future=True)
    sf = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    tag = uuid.uuid4().hex[:8]
    dom = "infrapulse.example.com"
    proj_ids: list[uuid.UUID] = []
    user_ids: list[uuid.UUID] = []
    contractor_ids: list[uuid.UUID] = []

    try:
        with sf() as s:
            plat = seed_user(s, settings, email=f"h-plat-{tag}@{dom}", name="Plat")
            grant_platform_admin(s, plat)
            pa = seed_user(s, settings, email=f"h-pa-{tag}@{dom}", name="PA")
            cs = seed_user(s, settings, email=f"h-cs-{tag}@{dom}", name="CS")
            fe = seed_user(s, settings, email=f"h-fe-{tag}@{dom}", name="FE")
            qi = seed_user(s, settings, email=f"h-qi-{tag}@{dom}", name="QI")
            fa = seed_user(s, settings, email=f"h-fa-{tag}@{dom}", name="FA")
            fa_other = seed_user(s, settings, email=f"h-fao-{tag}@{dom}", name="FA Other")
            proj1 = seed_project(s, name=f"Hardening P1 {tag}", creator=pa)
            proj2 = seed_project(s, name=f"Hardening P2 {tag}", creator=pa)
            c1 = seed_contractor(s, name=f"Hardening C1 {tag}", project=proj1)
            seed_membership(s, user=pa, project=proj1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            seed_membership(
                s, user=cs, project=proj1, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=c1
            )
            seed_membership(
                s, user=fe, project=proj1, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
            )
            seed_membership(s, user=qi, project=proj1, role_code=RoleCode.QUALITY_INSPECTOR)
            seed_membership(s, user=fa, project=proj1, role_code=RoleCode.FINANCE_APPROVER)
            seed_membership(s, user=fa_other, project=proj2, role_code=RoleCode.FINANCE_APPROVER)

            ms = PaymentMilestone(
                project_id=proj1.id,
                contractor_id=c1.id,
                milestone_code=f"HRD-{tag}",
                title="Hardening Milestone",
                amount=Decimal("75000.00"),
                currency_code="INR",
                status="AUTHORIZED",
                requested_by=cs.id,
                requested_at=datetime.now(UTC) - timedelta(minutes=10),
                authorized_by=fa.id,
                authorized_at=datetime.now(UTC) - timedelta(minutes=5),
                created_by=pa.id,
            )
            s.add(ms)
            s.flush()
            proj_ids.extend([proj1.id, proj2.id])
            user_ids.extend([plat.id, pa.id, cs.id, fe.id, qi.id, fa.id, fa_other.id])
            contractor_ids.append(c1.id)
            p1_id, p2_id, c1_id, ms_id = proj1.id, proj2.id, c1.id, ms.id
            emails = {
                "plat": plat.email,
                "pa": pa.email,
                "cs": cs.email,
                "fe": fe.email,
                "qi": qi.email,
                "fa": fa.email,
                "fa_other": fa_other.email,
            }
            s.commit()

        app = create_app(settings=settings)

        def _override_db():
            with sf() as req_s:
                yield req_s

        app.dependency_overrides[get_db_session] = _override_db
        app.dependency_overrides[get_app_settings] = lambda: settings

        with TestClient(app) as client:
            hdrs = {k: login_headers(client, email=v) for k, v in emails.items()}

            # 1. Endpoint-by-endpoint negative RBAC & cross-project checks
            for bad_role in ("plat", "cs", "fe", "qi", "fa_other"):
                assert client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/onboardings",
                    headers=hdrs[bad_role],
                ).status_code in (403, 404), bad_role
                assert client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/events",
                    headers=hdrs[bad_role],
                ).status_code in (403, 404), bad_role
                assert client.post(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/reconciliations",
                    headers=hdrs[bad_role],
                    json={"report_batch_id": "BAD-B", "provider_records": []},
                ).status_code in (403, 404), bad_role

            # PA cannot initiate instructions, list outbox, view webhooks, or run reconciliations
            assert (
                client.post(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/instructions",
                    headers={**hdrs["pa"], "Idempotency-Key": f"pa-bad-{tag}"},
                    json={"milestone_id": str(ms_id)},
                ).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/outbox",
                    headers=hdrs["pa"],
                ).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/webhooks",
                    headers=hdrs["pa"],
                ).status_code
                == 403
            )
            assert (
                client.post(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/reconciliations",
                    headers=hdrs["pa"],
                    json={"report_batch_id": "PA-BAD", "provider_records": []},
                ).status_code
                == 403
            )

            # PA initiates onboarding; FA CANNOT initiate or refresh onboarding!
            assert (
                client.post(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/onboardings",
                    headers=hdrs["fa"],
                    json={"contractor_id": str(c1_id), "simulation_directive": "verified"},
                ).status_code
                == 403
            )
            r_onb = client.post(
                f"/api/v1/projects/{p1_id}/payment-sandbox/onboardings",
                headers=hdrs["pa"],
                json={"contractor_id": str(c1_id), "simulation_directive": "verified"},
            )
            assert r_onb.status_code == 201, r_onb.text
            onb_id = r_onb.json()["id"]
            assert (
                client.post(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/onboardings/{onb_id}/refresh",
                    headers=hdrs["fa"],
                    json={"simulation_directive": "verified"},
                ).status_code
                == 403
            )

            # 2. FA creates instruction -> 202 Accepted (INSTRUCTION_CREATED + UNRECONCILED)
            r_inst = client.post(
                f"/api/v1/projects/{p1_id}/payment-sandbox/instructions",
                headers={**hdrs["fa"], "Idempotency-Key": f"hrd-ok-{tag}"},
                json={"milestone_id": str(ms_id), "simulation_directive": "processing"},
            )
            assert r_inst.status_code == 202, r_inst.text
            assert r_inst.json()["execution_status"] == "INSTRUCTION_CREATED"
            assert r_inst.json()["reconciliation_status"] == "UNRECONCILED"
            inst_id = uuid.UUID(r_inst.json()["id"])

            # Verify outbox job created PENDING
            with sf() as s:
                job = s.scalar(
                    select(PaymentExecutionOutboxJob).where(
                        PaymentExecutionOutboxJob.instruction_id == inst_id
                    )
                )
                assert job is not None and job.job_status == "PENDING"

            # 3. Concurrent outbox workers -> exactly 1 processes the job safely!
            shared_adapter = SandboxPaymentProvider(webhook_secret=TEST_SECRET)
            svc = PaymentExecutionService(settings=settings, adapter=shared_adapter)

            def _run_outbox(wid: str) -> int:
                return svc.process_outbox_once(sf, worker_id=wid, max_jobs=10)

            with ThreadPoolExecutor(max_workers=2) as pool:
                counts = list(pool.map(_run_outbox, ["w1", "w2"]))
            assert sum(counts) == 1, f"Expected exactly 1 worker claim, got {counts}"

            with sf() as s:
                inst = s.get(PaymentInstruction, inst_id)
                assert inst is not None
                assert inst.execution_status == "PROCESSING"
                assert inst.reconciliation_status == "UNRECONCILED"
                assert inst.provider_instruction_ref is not None
                prov_ref = inst.provider_instruction_ref

            # 4. Outbox unavailable retries with backoff -> DEAD_LETTER at max_attempts
            r_retry_inst = client.post(
                f"/api/v1/projects/{p1_id}/payment-sandbox/instructions",
                headers={**hdrs["fa"], "Idempotency-Key": f"hrd-dl-{tag}"},
                json={"milestone_id": str(ms_id), "simulation_directive": "unavailable"},
            )
            assert r_retry_inst.status_code == 202
            dl_inst_id = uuid.UUID(r_retry_inst.json()["id"])

            class _AlwaysDown(SandboxPaymentProvider):
                def create_payment_instruction(self, request: ProviderInstructionRequest):  # type: ignore[override]
                    raise ProviderUnavailableError("Simulated outage")

            down_svc = PaymentExecutionService(
                settings=settings, adapter=_AlwaysDown(webhook_secret=TEST_SECRET)
            )
            base_t = datetime.now(UTC) + timedelta(minutes=1)
            for attempt_idx in range(3):
                down_svc.process_outbox_once(
                    sf, worker_id="w-down", now=base_t + timedelta(minutes=attempt_idx * 5)
                )
            with sf() as s:
                dl_job = s.scalar(
                    select(PaymentExecutionOutboxJob).where(
                        PaymentExecutionOutboxJob.instruction_id == dl_inst_id
                    )
                )
                dl_inst = s.get(PaymentInstruction, dl_inst_id)
                assert dl_job is not None and dl_job.job_status == "DEAD_LETTER"
                assert dl_job.attempt_count == 3
                assert (
                    dl_inst is not None
                    and dl_inst.reconciliation_status == "RECONCILIATION_REQUIRED"
                )

            # 5. Fast 202 Accepted webhook persistence + concurrent async processing
            now = datetime.now(UTC)
            ts = str(int(now.timestamp()))
            hook_body = json.dumps(
                {
                    "event_id": f"hrd-evt-succ-{tag}",
                    "event_type": "instruction.succeeded",
                    "provider_instruction_ref": prov_ref,
                    "provider_status_raw": "SANDBOX_SETTLED",
                    "amount": "75000.00",
                    "currency_code": "INR",
                }
            ).encode("utf-8")
            sig = SandboxPaymentProvider.compute_sandbox_signature(
                secret=TEST_SECRET, timestamp=ts, raw_body=hook_body
            )
            r_hook = client.post(
                "/api/v1/payment-sandbox/webhooks/local_sandbox",
                content=hook_body,
                headers={
                    "Content-Type": "application/json",
                    SANDBOX_SIG_HEADER: sig,
                    SANDBOX_TS_HEADER: ts,
                    SANDBOX_EVENT_ID_HEADER: f"hrd-evt-succ-{tag}",
                },
            )
            assert r_hook.status_code == 202, r_hook.text
            assert r_hook.json()["processing_status"] == "RECEIVED"

            # Concurrent webhook workers -> single clean transition; STILL UNRECONCILED!
            def _run_hook(wid: str) -> int:
                with sf() as ws:
                    res = svc.process_pending_webhooks(ws, worker_id=wid, max_receipts=10)
                    ws.commit()
                    return len(res)

            with ThreadPoolExecutor(max_workers=2) as pool:
                w_counts = list(pool.map(_run_hook, ["hw1", "hw2"]))
            assert sum(w_counts) == 1, f"Expected 1 webhook claim, got {w_counts}"

            with sf() as s:
                inst = s.get(PaymentInstruction, inst_id)
                ms_row = s.get(PaymentMilestone, ms_id)
                assert inst is not None and ms_row is not None
                assert inst.execution_status == "PROVIDER_CONFIRMED_SUCCESS"
                assert inst.reconciliation_status == "UNRECONCILED"
                assert inst.reconciled_at is None
                assert ms_row.status == "AUTHORIZED"

            # 6. Reconciliation distinguishes MATCHED from webhook success!
            r_rec = client.post(
                f"/api/v1/projects/{p1_id}/payment-sandbox/reconciliations",
                headers=hdrs["fa"],
                json={
                    "report_batch_id": f"HRD-BATCH-{tag}",
                    "provider_records": [
                        {
                            "provider_transaction_ref": f"hrd-txn-{tag}",
                            "provider_instruction_ref": prov_ref,
                            "amount": "75000.00",
                            "currency_code": "INR",
                            "provider_status": "SANDBOX_SETTLED",
                            "is_settlement_confirmed": True,
                        }
                    ],
                },
            )
            assert r_rec.status_code == 200, r_rec.text
            with sf() as s:
                inst = s.get(PaymentInstruction, inst_id)
                assert inst is not None
                assert inst.reconciliation_status == "MATCHED"
                assert inst.reconciled_at is not None
                assert inst.last_reconciliation_batch_id == f"HRD-BATCH-{tag}"

            # 7. Cross-project check on P2 fails cleanly for FA on P1
            assert (
                client.get(
                    f"/api/v1/projects/{p2_id}/payment-sandbox/instructions",
                    headers=hdrs["fa"],
                ).status_code
                == 403
            )

            # 8. Outbox dead-letter & webhook endpoints visible to FA only
            assert (
                client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/events",
                    headers=hdrs["pa"],
                ).status_code
                == 200
            )
            assert (
                client.get(
                    f"/api/v1/projects/{p1_id}/payment-sandbox/webhooks",
                    headers=hdrs["fa"],
                ).status_code
                == 200
            )

        app.dependency_overrides.clear()
    finally:
        engine.dispose()
        if proj_ids:
            _cleanup_p2_project(proj_ids=proj_ids, user_ids=user_ids, contractor_ids=contractor_ids)
