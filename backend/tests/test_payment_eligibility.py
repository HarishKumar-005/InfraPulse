"""Payment Phase 1 Increment 2 eligibility engine, INR, hold, and geofence tests (PM-E1..E18)."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.evidence_submission import EvidenceSubmission
from app.models.payment_authorization_event import PaymentAuthorizationEvent
from app.models.payment_milestone import PaymentMilestone
from tests.payment_test_helpers import (
    login_headers,
    make_test_settings,
    seed_accepted_package_with_evidence,
    seed_ai_finding_satisfied,
    seed_contractor,
    seed_membership,
    seed_project,
    seed_user,
    seed_work_package,
    seed_work_zone,
)


@pytest.fixture(scope="module")
def test_settings() -> Settings:
    return make_test_settings(resolve_database_url())


@pytest.fixture
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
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


@pytest.fixture
def api_client(db_session: Session, test_settings: Settings) -> Generator[TestClient]:
    app = create_app(settings=test_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _setup_env(db_session: Session, settings: Settings, *, project_status: str = "ACTIVE"):
    tag = uuid.uuid4().hex[:8]
    pa = seed_user(db_session, settings, email=f"pa-{tag}@example.com", name="PA")
    cs = seed_user(db_session, settings, email=f"cs-{tag}@example.com", name="CS")
    fe = seed_user(db_session, settings, email=f"fe-{tag}@example.com", name="FE")
    qi = seed_user(db_session, settings, email=f"qi-{tag}@example.com", name="QI")
    fa = seed_user(db_session, settings, email=f"fa-{tag}@example.com", name="FA")
    proj = seed_project(db_session, name=f"Elig {tag}", creator=pa, status=project_status)
    contractor = seed_contractor(session=db_session, name=f"Contractor-{tag}", project=proj)
    wz = seed_work_zone(db_session, project=proj, creator=pa)

    seed_membership(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    seed_membership(
        db_session,
        user=cs,
        project=proj,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    seed_membership(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=contractor
    )
    seed_membership(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    seed_membership(db_session, user=fa, project=proj, role_code=RoleCode.FINANCE_APPROVER)
    db_session.flush()
    return tag, proj, contractor, wz, pa, cs, fe, qi, fa


def _create_milestone(
    client: TestClient,
    project_id: uuid.UUID,
    headers: dict[str, str],
    contractor_id: uuid.UUID,
    wp_ids: list[uuid.UUID],
    *,
    code: str,
    amount: str | None = "125000.50",
    currency_code: str | None = "INR",
    contract_reference: str | None = "PO-INR-001",
) -> dict:
    payload: dict = {
        "milestone_code": code,
        "title": f"Milestone {code}",
        "contractor_id": str(contractor_id),
        "work_package_ids": [str(w) for w in wp_ids],
        "contract_reference": contract_reference,
        "amount": amount,
        "currency_code": currency_code,
    }
    resp = client.post(
        f"/api/v1/projects/{project_id}/payment-milestones", json=payload, headers=headers
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_pm_e1_ai_exclusion_and_e2_eligible_transition(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    tag, proj, contractor, wz, pa, _cs, fe, qi, _fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)

    # PM-E1: WP still UNDER_INSPECTION with high-confidence AI finding -> HELD
    wp_ai = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-AI",
        status="UNDER_INSPECTION",
        assigned_engineer=fe,
    )
    _sub, _dec, evs = seed_accepted_package_with_evidence(
        db_session, wp=wp_ai, submitter=fe, inspector=qi, decision_outcome="REWORK_REQUIRED"
    )
    seed_ai_finding_satisfied(db_session, evidence=evs[0])
    ms_ai = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp_ai.id], code=f"E1-{tag}"
    )
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_ai['id']}/contractual-verification",
        json={"contractual_conditions_met": True, "notes": "Checked"},
        headers=pa_h,
    )
    ev_resp = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_ai['id']}/evaluate", headers=pa_h
    )
    assert ev_resp.status_code == 200
    assert ev_resp.json()["eligible"] is False
    assert ev_resp.json()["milestone"]["status"] == "HELD"
    assert "PENDING_HUMAN_ACCEPTANCE" in ev_resp.json()["hold_reason_codes"]

    # PM-E2: Accepted WP + complete snapshot + contractual verified + INR -> ELIGIBLE
    wp_ok = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-OK",
        status="ACCEPTED",
        assigned_engineer=fe,
    )
    seed_accepted_package_with_evidence(db_session, wp=wp_ok, submitter=fe, inspector=qi)
    ms_ok = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp_ok.id], code=f"E2-{tag}"
    )
    v_resp = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_ok['id']}/contractual-verification",
        json={"contractual_conditions_met": True, "notes": "BOQ verified"},
        headers=pa_h,
    )
    assert v_resp.status_code == 200
    assert v_resp.json()["status"] == "ELIGIBLE"
    assert v_resp.json()["currency_display"] == {"code": "INR", "symbol": "₹", "locale": "en-IN"}
    assert v_resp.json()["amount"] == "125000.50"


def test_pm_e3_e4_e5_e6_e7_e12_hold_conditions(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    tag, proj, contractor, wz, pa, _cs, fe, qi, _fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)

    # PM-E3: 1 of 2 mandatory WPs ACCEPTED, 1 IN_PROGRESS
    wp1 = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-1",
        status="ACCEPTED",
    )
    seed_accepted_package_with_evidence(db_session, wp=wp1, submitter=fe, inspector=qi)
    wp2 = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-2",
        status="IN_PROGRESS",
    )
    ms3 = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp1.id, wp2.id], code=f"E3-{tag}"
    )
    # PM-E7: contractual_conditions_met = false also present
    assert ms3["status"] == "HELD"
    assert "CONTRACTUAL_CONDITION_UNMET" in ms3["hold_reason_codes"]
    assert "PENDING_HUMAN_ACCEPTANCE" in ms3["hold_reason_codes"]

    # PM-E4: WP in REWORK_REQUIRED -> clearing rework + ACCEPTED unlocks ELIGIBLE
    wp_rw = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-RW",
        status="REWORK_REQUIRED",
    )
    sub_rw, dec_rw, _ = seed_accepted_package_with_evidence(
        db_session, wp=wp_rw, submitter=fe, inspector=qi, decision_outcome="REWORK_REQUIRED"
    )
    ms4 = _create_milestone(api_client, proj.id, pa_h, contractor.id, [wp_rw.id], code=f"E4-{tag}")
    assert "REWORK_REQUIRED" in ms4["hold_reason_codes"]
    wp_rw.status = "ACCEPTED"
    dec_rw.decision = "ACCEPTED"
    db_session.flush()
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms4['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    ev4 = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms4['id']}/evaluate", headers=pa_h
    )
    assert ev4.json()["eligible"] is True
    assert ev4.json()["milestone"]["status"] == "ELIGIBLE"

    # PM-E5: Accepted decision references incomplete frozen evidence snapshot
    wp_inc = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-INC",
        status="ACCEPTED",
    )
    seed_accepted_package_with_evidence(
        db_session, wp=wp_inc, submitter=fe, inspector=qi, omit_last_evidence=True
    )
    ms5 = _create_milestone(api_client, proj.id, pa_h, contractor.id, [wp_inc.id], code=f"E5-{tag}")
    assert "EVIDENCE_INCOMPLETE" in ms5["hold_reason_codes"]

    # PM-E6: Newer DRAFT cycle exists after prior ACCEPTED decision
    wp_stale = seed_work_package(
        db_session,
        project=proj,
        contractor=contractor,
        work_zone=wz,
        creator=pa,
        title="WP-STALE",
        status="ACCEPTED",
    )
    seed_accepted_package_with_evidence(db_session, wp=wp_stale, submitter=fe, inspector=qi)
    db_session.add(
        EvidenceSubmission(
            work_package_id=wp_stale.id,
            submitted_by=fe.id,
            submission_number=2,
            status="DRAFT",
        )
    )
    db_session.flush()
    ms6 = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp_stale.id], code=f"E6-{tag}"
    )
    assert "STALE_OR_NEWER_SUBMISSION" in ms6["hold_reason_codes"]

    # PM-E12: No linked WPs -> HELD (NO_LINKED_WORK_PACKAGES); is_mandatory=False -> 422
    ms12 = _create_milestone(api_client, proj.id, pa_h, contractor.id, [], code=f"E12-{tag}")
    assert "NO_LINKED_WORK_PACKAGES" in ms12["hold_reason_codes"]
    bad_link = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms12['id']}/work-packages",
        json={"work_package_id": str(wp1.id), "is_mandatory": False},
        headers=pa_h,
    )
    assert bad_link.status_code == 422


def test_pm_e8_e14_e15_e16_manual_compliance_holds(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    tag, proj, contractor, wz, pa, cs, fe, qi, fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)
    cs_h = login_headers(api_client, email=cs.email)
    fa_h = login_headers(api_client, email=fa.email)

    wp = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=pa, title="WP-HOLD"
    )
    seed_accepted_package_with_evidence(db_session, wp=wp, submitter=fe, inspector=qi)
    ms = _create_milestone(api_client, proj.id, pa_h, contractor.id, [wp.id], code=f"EH-{tag}")
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )

    # PM-E8 & PM-E14: Apply manual hold -> HELD + MANUAL_COMPLIANCE_HOLD + immutable event
    h_resp = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/hold",
        json={"reason": "Pending GST invoice check"},
        headers=pa_h,
    )
    assert h_resp.status_code == 200
    body = h_resp.json()
    assert body["status"] == "HELD"
    assert body["manual_hold_active"] is True
    assert body["manual_hold_reason"] == "Pending GST invoice check"
    assert body["manual_hold_by"] == str(pa.id)
    assert body["manual_hold_at"] is not None
    assert "MANUAL_COMPLIANCE_HOLD" in body["hold_reason_codes"]

    ev_apply = db_session.scalar(
        select(PaymentAuthorizationEvent).where(
            PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms["id"]),
            PaymentAuthorizationEvent.event_type == "PAYMENT_MANUAL_HOLD_APPLIED",
        )
    )
    assert ev_apply is not None
    assert ev_apply.previous_manual_hold_active is False
    assert ev_apply.new_manual_hold_active is True
    assert ev_apply.notes == "Pending GST invoice check"
    assert ev_apply.actor_user_id == pa.id

    # PM-E15: Clear manual hold resets 4 current-state fields, keeps event history, re-evaluates
    c_resp = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/hold/clear",
        json={"reason": "Invoice verified"},
        headers=fa_h,
    )
    assert c_resp.status_code == 200
    c_body = c_resp.json()
    assert c_body["manual_hold_active"] is False
    assert c_body["manual_hold_reason"] is None
    assert c_body["manual_hold_by"] is None
    assert c_body["manual_hold_at"] is None
    assert c_body["status"] == "ELIGIBLE"

    ev_clear = db_session.scalar(
        select(PaymentAuthorizationEvent).where(
            PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms["id"]),
            PaymentAuthorizationEvent.event_type == "PAYMENT_MANUAL_HOLD_CLEARED",
        )
    )
    assert ev_clear is not None
    assert ev_clear.previous_manual_hold_active is True
    assert ev_clear.new_manual_hold_active is False
    assert ev_clear.notes == "Invoice verified"
    assert ev_clear.actor_user_id == fa.id

    # Clear does NOT auto-promote to ELIGIBLE if another rule fails
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/contractual-verification",
        json={"contractual_conditions_met": False},
        headers=pa_h,
    )
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/hold",
        json={"reason": "Second hold"},
        headers=fa_h,
    )
    c2 = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/hold/clear",
        json={"reason": "Released second hold"},
        headers=pa_h,
    )
    assert c2.status_code == 200
    assert c2.json()["status"] == "HELD"
    assert "CONTRACTUAL_CONDITION_UNMET" in c2.json()["hold_reason_codes"]

    # PM-E16: Apply hold while AUTHORIZATION_REQUESTED -> authorize blocks & stays HELD
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    req_resp = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/request-authorization",
        headers={**cs_h, "Idempotency-Key": f"req-e16-{tag}"},
        json={"notes": "Ready for FA"},
    )
    assert req_resp.status_code == 200
    assert req_resp.json()["milestone"]["status"] == "AUTHORIZATION_REQUESTED"

    hold_late = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/hold",
        json={"reason": "Late compliance alert"},
        headers=fa_h,
    )
    assert hold_late.status_code == 200
    assert hold_late.json()["status"] == "HELD"
    assert "MANUAL_COMPLIANCE_HOLD" in hold_late.json()["hold_reason_codes"]

    auth_blocked = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-e16-{tag}"},
        json={"geofence_warning_acknowledged": False},
    )
    assert auth_blocked.status_code == 409
    assert auth_blocked.json()["error"]["code"] == "MILESTONE_NOT_REQUESTED"
    ms_row = db_session.get(PaymentMilestone, uuid.UUID(ms["id"]))
    assert ms_row is not None and ms_row.status == "HELD"

    # Also verify pre-authorization revalidation commits HELD and returns MILESTONE_PLACED_ON_HOLD
    # if a hold flag appears while status is still AUTHORIZATION_REQUESTED.
    ms_row.status = "AUTHORIZATION_REQUESTED"
    db_session.flush()
    auth_reval = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-e16-reval-{tag}"},
        json={"geofence_warning_acknowledged": False},
    )
    assert auth_reval.status_code == 409
    assert auth_reval.json()["error"]["code"] == "MILESTONE_PLACED_ON_HOLD"
    db_session.refresh(ms_row)
    assert ms_row.status == "HELD"
    assert "MANUAL_COMPLIANCE_HOLD" in ms_row.hold_reason_codes_json


def test_pm_e9_e18_geofence_advisory_and_acknowledgement(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    tag, proj, contractor, wz, pa, cs, fe, qi, fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)
    cs_h = login_headers(api_client, email=cs.email)
    fa_h = login_headers(api_client, email=fa.email)

    # PM-E9: OUTSIDE_ZONE stays ELIGIBLE, authorize blocked until acknowledged=True
    wp_warn = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=pa, title="WP-WARN"
    )
    seed_accepted_package_with_evidence(
        db_session, wp=wp_warn, submitter=fe, inspector=qi, geofence_status="OUTSIDE_ZONE"
    )
    ms_w = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp_warn.id], code=f"W-{tag}"
    )
    v = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_w['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    assert v.json()["status"] == "ELIGIBLE"
    r = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_w['id']}/request-authorization",
        headers={**cs_h, "Idempotency-Key": f"req-w-{tag}"},
        json={},
    )
    assert r.status_code == 200

    blocked = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_w['id']}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-w-noack-{tag}"},
        json={"geofence_warning_acknowledged": False},
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "GEOFENCE_WARNING_ACKNOWLEDGEMENT_REQUIRED"

    ok_w = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_w['id']}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-w-ack-{tag}"},
        json={"geofence_warning_acknowledged": True, "notes": "Reviewed field drift"},
    )
    assert ok_w.status_code == 200, ok_w.text
    m_w = ok_w.json()["milestone"]
    ev_w = ok_w.json()["event"]
    assert m_w["status"] == "AUTHORIZED"
    assert m_w["geofence_warning_acknowledged"] is True
    assert m_w["geofence_warning_acknowledged_by"] == str(fa.id)
    assert m_w["geofence_warning_acknowledged_at"] == ev_w["occurred_at"]
    assert ev_w["geofence_warning_acknowledged"] is True
    assert ev_w["geofence_warning_acknowledged_by"] == str(fa.id)
    assert ev_w["geofence_advisory_summary"]["has_geofence_advisory_warning"] is True

    # PM-E18: WITHIN_ZONE only -> ack stays false/null/null
    wp_clean = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=pa, title="WP-CLN"
    )
    seed_accepted_package_with_evidence(
        db_session, wp=wp_clean, submitter=fe, inspector=qi, geofence_status="WITHIN_ZONE"
    )
    ms_c = _create_milestone(
        api_client, proj.id, pa_h, contractor.id, [wp_clean.id], code=f"CL-{tag}"
    )
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_c['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_c['id']}/request-authorization",
        headers={**cs_h, "Idempotency-Key": f"req-c-{tag}"},
        json={},
    )
    ok_c = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_c['id']}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-c-{tag}"},
        json={"geofence_warning_acknowledged": False},
    )
    assert ok_c.status_code == 200
    assert ok_c.json()["milestone"]["geofence_warning_acknowledged"] is False
    assert ok_c.json()["milestone"]["geofence_warning_acknowledged_by"] is None
    assert ok_c.json()["milestone"]["geofence_warning_acknowledged_at"] is None
    assert ok_c.json()["event"]["geofence_warning_acknowledged"] is False
    assert (
        ok_c.json()["event"]["geofence_advisory_summary"]["has_geofence_advisory_warning"]
        is False
    )


def test_pm_e10_e17_nullable_terms_inr_validation_and_term_lock(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    tag, proj, contractor, wz, pa, cs, fe, qi, _fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)
    cs_h = login_headers(api_client, email=cs.email)

    wp = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=pa, title="WP-E10"
    )
    seed_accepted_package_with_evidence(db_session, wp=wp, submitter=fe, inspector=qi)

    # Reject non-INR, lowercase, float, negative via API (422)
    for bad_amt, bad_curr in [
        ("100.00", "USD"),
        ("100.00", "inr"),
        ("100.00", "ZZZ"),
        (100.5, "INR"),
        ("-5.00", "INR"),
        ("100.00", None),
    ]:
        bad_res = api_client.post(
            f"/api/v1/projects/{proj.id}/payment-milestones",
            json={
                "milestone_code": f"BAD-{uuid.uuid4().hex[:6]}",
                "title": "Bad",
                "contractor_id": str(contractor.id),
                "work_package_ids": [],
                "amount": bad_amt,
                "currency_code": bad_curr,
            },
            headers=pa_h,
        )
        assert bad_res.status_code == 422, bad_res.text

    # PM-E10: Nullable amount/currency/contract_reference triggers MISSING_CONTRACT_AMOUNT
    ms = _create_milestone(
        api_client,
        proj.id,
        pa_h,
        contractor.id,
        [wp.id],
        code=f"E10-{tag}",
        amount=None,
        currency_code=None,
        contract_reference=None,
    )
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    ev_missing = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/evaluate", headers=pa_h
    )
    assert ev_missing.json()["milestone"]["status"] == "HELD"
    assert ev_missing.json()["hold_reason_codes"] == ["MISSING_CONTRACT_AMOUNT"]

    # PM-E17: Supplying INR amount with contract_reference=None reaches ELIGIBLE
    upd = api_client.patch(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}",
        json={
            "version": ev_missing.json()["milestone"]["version"],
            "amount": "500000.00",
            "currency_code": "INR",
        },
        headers=pa_h,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "ELIGIBLE"
    assert upd.json()["contract_reference"] is None

    # Lock terms once AUTHORIZATION_REQUESTED -> PATCH returns 409
    req = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/request-authorization",
        headers={**cs_h, "Idempotency-Key": f"req-e10-{tag}"},
        json={},
    )
    assert req.status_code == 200
    locked_patch = api_client.patch(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}",
        json={
            "version": req.json()["milestone"]["version"],
            "amount": "600000.00",
            "currency_code": "INR",
        },
        headers=pa_h,
    )
    assert locked_patch.status_code == 409
    assert locked_patch.json()["error"]["code"] == "MILESTONE_TERMS_LOCKED"

    # Snapshot check
    ev_req = db_session.scalar(
        select(PaymentAuthorizationEvent).where(
            PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms["id"]),
            PaymentAuthorizationEvent.event_type == "AUTHORIZATION_REQUESTED",
        )
    )
    assert ev_req is not None
    assert ev_req.amount_snapshot == Decimal("500000.00")
    assert ev_req.currency_code_snapshot == "INR"
    assert ev_req.contract_reference_snapshot is None


def test_pm_e11_archived_project_and_pm_e13_stale_regression(
    api_client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    # PM-E11: Archived project rejects mutations with 409 PROJECT_ARCHIVED
    tag_a, proj_a, cont_a, _wz_a, pa_a, _cs_a, _fe_a, _qi_a, _fa_a = _setup_env(
        db_session, test_settings, project_status="ARCHIVED"
    )
    pa_a_h = login_headers(api_client, email=pa_a.email)
    arch_res = api_client.post(
        f"/api/v1/projects/{proj_a.id}/payment-milestones",
        json={
            "milestone_code": f"ARCH-{tag_a}",
            "title": "Blocked",
            "contractor_id": str(cont_a.id),
            "work_package_ids": [],
        },
        headers=pa_a_h,
    )
    assert arch_res.status_code == 409
    assert arch_res.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # PM-E13: WP regresses after ELIGIBLE -> GET shows eligibility_stale=True; request commits HELD
    tag, proj, contractor, wz, pa, cs, fe, qi, _fa = _setup_env(db_session, test_settings)
    pa_h = login_headers(api_client, email=pa.email)
    cs_h = login_headers(api_client, email=cs.email)
    wp = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=pa, title="WP-REG"
    )
    seed_accepted_package_with_evidence(db_session, wp=wp, submitter=fe, inspector=qi)
    ms = _create_milestone(api_client, proj.id, pa_h, contractor.id, [wp.id], code=f"E13-{tag}")
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    # Simulate WP regression back to REWORK_REQUIRED
    wp.status = "REWORK_REQUIRED"
    db_session.flush()
    detail = api_client.get(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}", headers=pa_h
    )
    assert detail.status_code == 200
    assert detail.json()["eligibility_stale"] is True

    reg_req = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms['id']}/request-authorization",
        headers={**cs_h, "Idempotency-Key": f"req-e13-{tag}"},
        json={},
    )
    assert reg_req.status_code == 409
    assert reg_req.json()["error"]["code"] == "MILESTONE_PLACED_ON_HOLD"
    ms_row = db_session.get(PaymentMilestone, uuid.UUID(ms["id"]))
    assert ms_row is not None and ms_row.status == "HELD"
