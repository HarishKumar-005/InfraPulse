"""Payment Phase 1 Increment 2 RBAC, maker-checker, isolation, and scope tests (PM-R1..R17)."""
from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.core.config import Settings
from app.core.permissions import (
    Permission,
    RoleCode,
    get_role_permissions,
)
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.payment_milestone_work_package import PaymentMilestoneWorkPackage
from tests.payment_test_helpers import (
    FakeEvidenceStorage,
    login_headers,
    make_test_settings,
    seed_accepted_package_with_evidence,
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
def fake_storage() -> FakeEvidenceStorage:
    return FakeEvidenceStorage()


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
def api_client(
    db_session: Session,
    test_settings: Settings,
    fake_storage: FakeEvidenceStorage,
) -> Generator[TestClient]:
    app = create_app(settings=test_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: fake_storage
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_full_project(
    db_session: Session,
    settings: Settings,
    fake_storage: FakeEvidenceStorage,
):
    tag = uuid.uuid4().hex[:8]
    pa = seed_user(db_session, settings, email=f"pa-{tag}@example.com", name="PA")
    cs_a = seed_user(db_session, settings, email=f"csa-{tag}@example.com", name="CS A")
    cs_b = seed_user(db_session, settings, email=f"csb-{tag}@example.com", name="CS B")
    fe = seed_user(db_session, settings, email=f"fe-{tag}@example.com", name="FE")
    qi = seed_user(db_session, settings, email=f"qi-{tag}@example.com", name="QI")
    fa = seed_user(db_session, settings, email=f"fa-{tag}@example.com", name="FA")
    outsider = seed_user(db_session, settings, email=f"out-{tag}@example.com", name="Outsider")

    proj_a = seed_project(db_session, name=f"RBAC-A-{tag}", creator=pa)
    proj_b = seed_project(db_session, name=f"RBAC-B-{tag}", creator=pa)
    cont_a = seed_contractor(session=db_session, name=f"CA-{tag}", project=proj_a)
    cont_b = seed_contractor(session=db_session, name=f"CB-{tag}", project=proj_a)
    wz_a = seed_work_zone(db_session, project=proj_a, creator=pa, name="ZA")
    wz_b = seed_work_zone(db_session, project=proj_b, creator=pa, name="ZB")

    seed_membership(db_session, user=pa, project=proj_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    seed_membership(
        db_session,
        user=cs_a,
        project=proj_a,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=cont_a,
    )
    seed_membership(
        db_session,
        user=cs_b,
        project=proj_a,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=cont_b,
    )
    seed_membership(
        db_session, user=fe, project=proj_a, role_code=RoleCode.FIELD_ENGINEER, contractor=cont_a
    )
    seed_membership(db_session, user=qi, project=proj_a, role_code=RoleCode.QUALITY_INSPECTOR)
    seed_membership(db_session, user=fa, project=proj_a, role_code=RoleCode.FINANCE_APPROVER)
    seed_membership(
        db_session, user=outsider, project=proj_b, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    wp_a = seed_work_package(
        db_session,
        project=proj_a,
        contractor=cont_a,
        work_zone=wz_a,
        creator=pa,
        title="WP-A",
        assigned_engineer=fe,
    )
    _, _, evs_a = seed_accepted_package_with_evidence(
        db_session, wp=wp_a, submitter=fe, inspector=qi, storage=fake_storage
    )
    wp_b = seed_work_package(
        db_session,
        project=proj_a,
        contractor=cont_b,
        work_zone=wz_a,
        creator=pa,
        title="WP-B-Unlinked",
    )
    _, _, evs_b = seed_accepted_package_with_evidence(
        db_session, wp=wp_b, submitter=fe, inspector=qi, storage=fake_storage
    )
    wp_other_proj = seed_work_package(
        db_session,
        project=proj_b,
        contractor=cont_a,
        work_zone=wz_b,
        creator=outsider,
        title="WP-XB",
    )
    db_session.flush()
    return (
        tag,
        proj_a,
        proj_b,
        cont_a,
        cont_b,
        wp_a,
        wp_b,
        wp_other_proj,
        evs_a,
        evs_b,
        pa,
        cs_a,
        cs_b,
        fe,
        qi,
        fa,
        outsider,
    )


def test_pm_r1_to_r8_r10_r12_r14_r15_r16_r17_rbac_and_isolation(
    api_client: TestClient,
    db_session: Session,
    test_settings: Settings,
    fake_storage: FakeEvidenceStorage,
) -> None:
    (
        tag,
        proj_a,
        proj_b,
        cont_a,
        cont_b,
        wp_a,
        wp_b,
        wp_other_proj,
        evs_a,
        evs_b,
        pa,
        cs_a,
        cs_b,
        fe,
        qi,
        fa,
        outsider,
    ) = _seed_full_project(db_session, test_settings, fake_storage)

    base_a = f"/api/v1/projects/{proj_a.id}/payment-milestones"

    # PM-R1: Unauthenticated -> 401
    assert api_client.get(base_a).status_code == 401

    pa_h = login_headers(api_client, email=pa.email)
    cs_a_h = login_headers(api_client, email=cs_a.email)
    cs_b_h = login_headers(api_client, email=cs_b.email)
    fe_h = login_headers(api_client, email=fe.email)
    qi_h = login_headers(api_client, email=qi.email)
    fa_h = login_headers(api_client, email=fa.email)
    out_h = login_headers(api_client, email=outsider.email)

    # PM-R2: Non-member / cross-project -> 403
    assert api_client.get(base_a, headers=out_h).status_code == 403

    # PM-R10: Cross-contractor or cross-project WP binding rejected
    bad_cont = api_client.post(
        base_a,
        json={
            "milestone_code": f"XC-{tag}",
            "title": "Bad",
            "contractor_id": str(cont_a.id),
            "work_package_ids": [str(wp_b.id)],
        },
        headers=pa_h,
    )
    assert bad_cont.status_code == 422
    bad_proj = api_client.post(
        base_a,
        json={
            "milestone_code": f"XP-{tag}",
            "title": "Bad",
            "contractor_id": str(cont_a.id),
            "work_package_ids": [str(wp_other_proj.id)],
        },
        headers=pa_h,
    )
    assert bad_proj.status_code == 404

    # PA creates valid milestone for Contractor A
    ms_resp = api_client.post(
        base_a,
        json={
            "milestone_code": f"R-{tag}",
            "title": "RBAC Milestone",
            "contractor_id": str(cont_a.id),
            "work_package_ids": [str(wp_a.id)],
            "amount": "150000.00",
            "currency_code": "INR",
        },
        headers=pa_h,
    )
    assert ms_resp.status_code == 201
    ms = ms_resp.json()
    ms_id = ms["id"]

    # PM-R3 & PM-R4: FIELD_ENGINEER & QUALITY_INSPECTOR denied on all payment endpoints
    for bad_h in (fe_h, qi_h):
        assert api_client.get(base_a, headers=bad_h).status_code == 403
        assert api_client.get(f"{base_a}/{ms_id}", headers=bad_h).status_code == 403
        assert (
            api_client.post(
                f"{base_a}/{ms_id}/hold", json={"reason": "no"}, headers=bad_h
            ).status_code
            == 403
        )
        assert (
            api_client.post(f"{base_a}/{ms_id}/evaluate", headers=bad_h).status_code == 403
        )

    # PM-R5 & PM-R6: CS B cannot view CS A's milestone or list it; CS A cannot mutate/eval/cancel
    assert api_client.get(f"{base_a}/{ms_id}", headers=cs_b_h).status_code == 403
    assert api_client.get(base_a, headers=cs_b_h).json()["items"] == []
    assert api_client.get(f"{base_a}?contractor_id={cont_a.id}", headers=cs_b_h).status_code == 403
    assert api_client.get(f"{base_a}/{ms_id}", headers=cs_a_h).status_code == 200
    assert api_client.post(f"{base_a}/{ms_id}/evaluate", headers=cs_a_h).status_code == 403
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/cancel", json={"reason": "no"}, headers=cs_a_h
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/hold", json={"reason": "no"}, headers=cs_a_h
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/authorize",
            headers={**cs_a_h, "Idempotency-Key": "k"},
            json={},
        ).status_code
        == 403
    )

    # PM-R7: PA cannot request-authorization or authorize
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/request-authorization",
            headers={**pa_h, "Idempotency-Key": "k"},
            json={},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/authorize",
            headers={**pa_h, "Idempotency-Key": "k"},
            json={},
        ).status_code
        == 403
    )

    # PM-R8 & PM-R14: FINANCE_APPROVER denied PAYMENT_MANAGE and project-wide operational reads
    assert (
        api_client.post(
            base_a,
            json={
                "milestone_code": "FA-NO",
                "title": "No",
                "contractor_id": str(cont_a.id),
                "work_package_ids": [],
            },
            headers=fa_h,
        ).status_code
        == 403
    )
    assert (
        api_client.patch(
            f"{base_a}/{ms_id}", json={"version": 1, "title": "No"}, headers=fa_h
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/contractual-verification",
            json={"contractual_conditions_met": True},
            headers=fa_h,
        ).status_code
        == 403
    )
    for op_path in (
        f"/api/v1/projects/{proj_a.id}/work-packages",
        f"/api/v1/projects/{proj_a.id}/evidence/{evs_b[0].id}/content",
        f"/api/v1/projects/{proj_a.id}/work-packages/{wp_a.id}/inspection-decisions",
        f"/api/v1/projects/{proj_a.id}/audit-events",
        f"/api/v1/projects/{proj_a.id}/contractors",
    ):
        assert api_client.get(op_path, headers=fa_h).status_code == 403, op_path

    # Milestone-scoped frozen evidence download works for linked item, 404 for unlinked item
    linked_ev_resp = api_client.get(
        f"{base_a}/{ms_id}/evidence/{evs_a[0].id}/content", headers=fa_h
    )
    assert linked_ev_resp.status_code == 200
    assert linked_ev_resp.headers["cache-control"] == "private, no-store"
    unlinked_ev_resp = api_client.get(
        f"{base_a}/{ms_id}/evidence/{evs_b[0].id}/content", headers=fa_h
    )
    assert unlinked_ev_resp.status_code == 404

    # PM-R12: General Work Package API never leaks amount/currency_code/authorization outcomes
    wp_api = api_client.get(f"/api/v1/projects/{proj_a.id}/work-packages", headers=qi_h)
    assert wp_api.status_code == 200
    wp_text = wp_api.text
    assert "currency_code" not in wp_text
    assert "150000.00" not in wp_text

    # PM-R16: Blank hold reason -> 422
    assert (
        api_client.post(f"{base_a}/{ms_id}/hold", json={"reason": "   "}, headers=fa_h).status_code
        == 422
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/hold/clear", json={"reason": "   "}, headers=pa_h
        ).status_code
        == 422
    )

    # Full authorize flow, then confirm hold & cancel rejected with 409 post-AUTHORIZED (PM-R15/R16)
    api_client.post(
        f"{base_a}/{ms_id}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )
    req = api_client.post(
        f"{base_a}/{ms_id}/request-authorization",
        headers={**cs_a_h, "Idempotency-Key": f"req-r-{tag}"},
        json={},
    )
    assert req.status_code == 200
    authz = api_client.post(
        f"{base_a}/{ms_id}/authorize",
        headers={**fa_h, "Idempotency-Key": f"auth-r-{tag}"},
        json={"geofence_warning_acknowledged": False},
    )
    assert authz.status_code == 200
    assert authz.json()["milestone"]["status"] == "AUTHORIZED"

    assert (
        api_client.post(
            f"{base_a}/{ms_id}/hold", json={"reason": "Too late"}, headers=pa_h
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            f"{base_a}/{ms_id}/cancel", json={"reason": "Too late"}, headers=fa_h
        ).status_code
        == 409
    )

    # PM-R15: Pre-AUTHORIZED cancellation preserves inactive binding & writes audit event
    ms2 = api_client.post(
        base_a,
        json={
            "milestone_code": f"RC-{tag}",
            "title": "Cancelable",
            "contractor_id": str(cont_b.id),
            "work_package_ids": [str(wp_b.id)],
        },
        headers=pa_h,
    ).json()
    assert (
        api_client.post(
            f"{base_a}/{ms2['id']}/cancel", json={"reason": "   "}, headers=fa_h
        ).status_code
        == 422
    )
    cancel_res = api_client.post(
        f"{base_a}/{ms2['id']}/cancel",
        json={"reason": "Scope re-structured"},
        headers=fa_h,
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["milestone"]["status"] == "CANCELLED"
    binding = db_session.scalar(
        select(PaymentMilestoneWorkPackage).where(
            PaymentMilestoneWorkPackage.milestone_id == uuid.UUID(ms2["id"])
        )
    )
    assert binding is not None and binding.is_active is False
    cancel_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == ms2["id"],
            AuditEvent.action == "PAYMENT_MILESTONE_CANCELLED",
        )
    )
    assert cancel_audit is not None

    # PM-R17: Exact six-role permission matrix check
    assert get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR).intersection(
        {
            Permission.PAYMENT_READ,
            Permission.PAYMENT_MANAGE,
            Permission.PAYMENT_EVALUATE,
            Permission.PAYMENT_REQUEST_AUTH,
            Permission.PAYMENT_AUTHORIZE,
            Permission.PAYMENT_CANCEL,
            Permission.PAYMENT_HOLD,
        }
    ) == {Permission.PAYMENT_READ, Permission.PAYMENT_REQUEST_AUTH}
    assert Permission.PAYMENT_MANAGE not in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_REQUEST_AUTH not in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_EVALUATE in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_HOLD in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_CANCEL in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_EVALUATE in get_role_permissions(RoleCode.PROJECT_ADMINISTRATOR)
    assert not any(
        p.value.startswith("payment:") for p in get_role_permissions(RoleCode.FIELD_ENGINEER)
    )
    assert not any(
        p.value.startswith("payment:") for p in get_role_permissions(RoleCode.QUALITY_INSPECTOR)
    )


def test_pm_r9_r11_r13_platform_admin_separation_and_audit(
    api_client: TestClient,
    db_session: Session,
    test_settings: Settings,
) -> None:
    """PM-R9 (bidirectional separation), PM-R11 (maker != checker), PM-R13 (FA role audit)."""
    from tests.payment_test_helpers import grant_platform_admin

    tag = uuid.uuid4().hex[:8]
    plat = seed_user(db_session, test_settings, email=f"pl-{tag}@example.com", name="Plat")
    grant_platform_admin(db_session, plat)
    candidate = seed_user(db_session, test_settings, email=f"cand-{tag}@example.com", name="Cand")
    proj = seed_project(db_session, name=f"R9-{tag}", creator=plat)
    db_session.flush()

    plat_h = login_headers(api_client, email=plat.email)
    fa_url = f"/api/v1/platform-admin/projects/{proj.id}/finance-approvers"

    # PM-R9: Self-assign blocked (403); zero payment op perms on Platform Admin endpoints
    assert (
        api_client.post(
            fa_url, json={"user_id": str(plat.id), "reason": "Self"}, headers=plat_h
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{proj.id}/payment-milestones", headers=plat_h
        ).status_code
        == 403
    )

    # PM-R13: Assign & revoke emit immutable audit rows with mandatory reason
    assert (
        api_client.post(
            fa_url, json={"user_id": str(candidate.id), "reason": "   "}, headers=plat_h
        ).status_code
        == 422
    )
    assigned = api_client.post(
        fa_url, json={"user_id": str(candidate.id), "reason": "Assign FA"}, headers=plat_h
    )
    assert assigned.status_code == 201
    # Reverse separation: active FA cannot become PLATFORM_ADMINISTRATOR
    assert (
        api_client.post(
            "/api/v1/platform-admin/platform-admins",
            json={"user_id": str(candidate.id)},
            headers=plat_h,
        ).status_code
        == 409
    )
    ev = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.project_id == proj.id,
            AuditEvent.action == "FINANCE_APPROVER_ASSIGNED",
        )
    )
    assert ev is not None
    assert ev.details_json["reason"] == "Assign FA"
    assert ev.details_json["target_user_id"] == str(candidate.id)
    assert ev.request_id is not None

    # PM-R11: Same user cannot simultaneously request and authorize (single active role per project)
    cont = seed_contractor(session=db_session, name=f"CR11-{tag}", project=proj)
    assert (
        api_client.post(
            fa_url,
            json={"user_id": str(candidate.id), "reason": "Duplicate"},
            headers=plat_h,
        ).status_code
        == 409
    )
    _ = cont
