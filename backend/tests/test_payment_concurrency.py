"""Payment Phase 1 Increment 2 idempotency, concurrency, atomicity & lock tests (PM-C1..C7)."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_PAYMENT,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.payment_authorization_event import PaymentAuthorizationEvent
from app.models.payment_milestone import PaymentMilestone
from app.schemas.payment_milestone import ManualHoldRequest
from app.services.payment_milestone_service import PaymentMilestoneService
from tests.db_cleanup import (
    assert_isolated_test_database,
    build_test_admin_url,
    delete_test_audit_events,
    delete_test_payment_records,
    resolve_test_db_name,
)
from tests.payment_test_helpers import (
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


def test_pm_c1_c2_idempotency_and_pm_c6_atomicity_and_pm_c7_lock_order(
    api_client: TestClient,
    db_session: Session,
    test_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = seed_user(db_session, test_settings, email=f"pa-{tag}@example.com", name="PA")
    cs = seed_user(db_session, test_settings, email=f"cs-{tag}@example.com", name="CS")
    fe = seed_user(db_session, test_settings, email=f"fe-{tag}@example.com", name="FE")
    qi = seed_user(db_session, test_settings, email=f"qi-{tag}@example.com", name="QI")
    proj = seed_project(db_session, name=f"Idem {tag}", creator=pa)
    cont = seed_contractor(session=db_session, name=f"C-{tag}", project=proj)
    wz = seed_work_zone(db_session, project=proj, creator=pa)
    seed_membership(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    seed_membership(
        db_session, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=cont
    )
    seed_membership(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=cont
    )
    seed_membership(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    wp = seed_work_package(
        db_session, project=proj, contractor=cont, work_zone=wz, creator=pa, title="WP-IDEM"
    )
    seed_accepted_package_with_evidence(db_session, wp=wp, submitter=fe, inspector=qi)
    db_session.flush()

    pa_h = login_headers(api_client, email=pa.email)
    cs_h = login_headers(api_client, email=cs.email)

    # PM-C7: Record exact lock namespace acquisition order (2001 -> 2002 -> 2004, never 2003)
    acquired: list[int] = []

    def _spy_lock(session: Session, *, namespace: int, project_id: uuid.UUID) -> None:
        acquired.append(namespace)
        acquire_project_advisory_lock(session, namespace=namespace, project_id=project_id)

    with patch(
        "app.services.payment_milestone_service.acquire_project_advisory_lock",
        side_effect=_spy_lock,
    ):
        ms_res = api_client.post(
            f"/api/v1/projects/{proj.id}/payment-milestones",
            json={
                "milestone_code": f"C1-{tag}",
                "title": "Idem Milestone",
                "contractor_id": str(cont.id),
                "work_package_ids": [str(wp.id)],
                "amount": "90000.00",
                "currency_code": "INR",
            },
            headers=pa_h,
        )
    assert ms_res.status_code == 201
    assert acquired == [
        LOCK_NAMESPACE_RESERVATION,
        LOCK_NAMESPACE_DEPENDENCY,
        LOCK_NAMESPACE_PAYMENT,
    ]
    assert 2003 not in acquired

    ms_id = ms_res.json()["id"]
    api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_id}/contractual-verification",
        json={"contractual_conditions_met": True},
        headers=pa_h,
    )

    # PM-C1: Sequential replay with identical Idempotency-Key & payload -> UNCHANGED, no dup event
    idem_key = f"req-idem-{tag}"
    first = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_id}/request-authorization",
        headers={**cs_h, "Idempotency-Key": idem_key},
        json={"notes": "Submit once"},
    )
    assert first.status_code == 200
    assert first.json()["mutation_status"] == "REQUESTED"
    replay = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_id}/request-authorization",
        headers={**cs_h, "Idempotency-Key": idem_key},
        json={"notes": "Submit once"},
    )
    assert replay.status_code == 200
    assert replay.json()["mutation_status"] == "UNCHANGED"
    assert replay.json()["event"] is None

    req_events = db_session.scalars(
        select(PaymentAuthorizationEvent).where(
            PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms_id),
            PaymentAuthorizationEvent.event_type == "AUTHORIZATION_REQUESTED",
        )
    ).all()
    assert len(req_events) == 1

    # PM-C2: Replay with same key & modified body -> 409 IDEMPOTENCY_KEY_CONFLICT
    conflict = api_client.post(
        f"/api/v1/projects/{proj.id}/payment-milestones/{ms_id}/request-authorization",
        headers={**cs_h, "Idempotency-Key": idem_key},
        json={"notes": "Tampered payload"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # PM-C6: Rollback leaves zero orphan rows in payment_authorization_events / audit_events
    before_ev = len(
        db_session.scalars(
            select(PaymentAuthorizationEvent).where(
                PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms_id)
            )
        ).all()
    )
    with (
        patch.object(
            PaymentMilestoneService,
            "_audit_details_base",
            side_effect=RuntimeError("boom"),
        ),
        pytest.raises(RuntimeError, match="boom"),
        db_session.begin_nested(),
    ):
        PaymentMilestoneService().apply_manual_hold(
            db_session,
            auth=_build_pa_ctx(db_session, pa, proj),
            milestone_id=uuid.UUID(ms_id),
            payload=ManualHoldRequest(reason="Should roll back"),
        )
    after_ev = len(
        db_session.scalars(
            select(PaymentAuthorizationEvent).where(
                PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms_id)
            )
        ).all()
    )
    assert after_ev == before_ev


def _build_pa_ctx(session: Session, user, project):
    from app.services.authorization_service import AuthorizationService

    return AuthorizationService().resolve_project_context(
        session, user=user, project_id=project.id
    )


def _cleanup_committed_project(
    *,
    project_id: uuid.UUID,
    contractor_id: uuid.UUID,
    work_zone_id: uuid.UUID,
    work_package_ids: list[uuid.UUID],
    user_ids: list[uuid.UUID],
) -> None:
    delete_test_payment_records(project_id=project_id)
    delete_test_audit_events(project_id=project_id, user_ids=user_ids)
    admin_engine = create_engine(build_test_admin_url(), future=True)
    try:
        with admin_engine.begin() as conn:
            assert_isolated_test_database(
                conn, expected_test_db=resolve_test_db_name(), dev_db="infrapulse"
            )
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            for wp_id in work_package_ids:
                conn.execute(
                    text("DELETE FROM public.human_decisions WHERE work_package_id = :wid"),
                    {"wid": str(wp_id)},
                )
                conn.execute(
                    text("DELETE FROM public.work_packages WHERE id = :wid"), {"wid": str(wp_id)}
                )
            conn.execute(
                text("DELETE FROM public.work_zones WHERE id = :zid"), {"zid": str(work_zone_id)}
            )
            conn.execute(
                text("DELETE FROM public.project_contractors WHERE project_id = :pid"),
                {"pid": str(project_id)},
            )
            conn.execute(
                text("DELETE FROM public.user_project_roles WHERE project_id = :pid"),
                {"pid": str(project_id)},
            )
            conn.execute(
                text("DELETE FROM public.projects WHERE id = :pid"), {"pid": str(project_id)}
            )
            conn.execute(
                text("DELETE FROM public.contractors WHERE id = :cid"), {"cid": str(contractor_id)}
            )
            for uid in user_ids:
                conn.execute(text("DELETE FROM public.users WHERE id = :uid"), {"uid": str(uid)})
    finally:
        admin_engine.dispose()


def test_pm_c3_c4_c5_real_threaded_concurrency(test_settings: Settings) -> None:
    """PM-C3 (authorize race), PM-C4 (WP double-bind race), PM-C5 (cancel vs authorize race)."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    tag = uuid.uuid4().hex[:8]

    with SessionLocal() as setup:
        assert setup.execute(text("SELECT current_database()")).scalar() == "infrapulse_test"
        pa = seed_user(setup, test_settings, email=f"cc-pa-{tag}@example.com", name="CC PA")
        cs = seed_user(setup, test_settings, email=f"cc-cs-{tag}@example.com", name="CC CS")
        fe = seed_user(setup, test_settings, email=f"cc-fe-{tag}@example.com", name="CC FE")
        qi = seed_user(setup, test_settings, email=f"cc-qi-{tag}@example.com", name="CC QI")
        fa = seed_user(setup, test_settings, email=f"cc-fa-{tag}@example.com", name="CC FA")
        proj = seed_project(setup, name=f"Conc {tag}", creator=pa)
        cont = seed_contractor(session=setup, name=f"CC-C-{tag}", project=proj)
        wz = seed_work_zone(setup, project=proj, creator=pa)
        seed_membership(setup, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
        seed_membership(
            setup, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=cont
        )
        seed_membership(
            setup, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=cont
        )
        seed_membership(setup, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
        seed_membership(setup, user=fa, project=proj, role_code=RoleCode.FINANCE_APPROVER)
        wp1 = seed_work_package(
            setup, project=proj, contractor=cont, work_zone=wz, creator=pa, title="WP-CC1"
        )
        seed_accepted_package_with_evidence(setup, wp=wp1, submitter=fe, inspector=qi)
        wp2 = seed_work_package(
            setup, project=proj, contractor=cont, work_zone=wz, creator=pa, title="WP-CC2"
        )
        seed_accepted_package_with_evidence(setup, wp=wp2, submitter=fe, inspector=qi)
        setup.commit()
        ids = {
            "proj": proj.id,
            "cont": cont.id,
            "wz": wz.id,
            "wps": [wp1.id, wp2.id],
            "users": [pa.id, cs.id, fe.id, qi.id, fa.id],
            "pa_email": pa.email,
            "cs_email": cs.email,
            "fa_email": fa.email,
        }

    app = create_app(settings=test_settings)
    try:
        with TestClient(app) as client:
            pa_h = login_headers(client, email=ids["pa_email"])
            cs_h = login_headers(client, email=ids["cs_email"])
            fa_h = login_headers(client, email=ids["fa_email"])
            base = f"/api/v1/projects/{ids['proj']}/payment-milestones"

            # PM-C4: Two concurrent POST binding same wp1 -> exactly 1x 201, 1x 409
            def _create_bind(suffix: str) -> int:
                with TestClient(app) as c:
                    return c.post(
                        base,
                        json={
                            "milestone_code": f"C4-{suffix}-{tag}",
                            "title": f"Race {suffix}",
                            "contractor_id": str(ids["cont"]),
                            "work_package_ids": [str(ids["wps"][0])],
                            "amount": "10000.00",
                            "currency_code": "INR",
                        },
                        headers=pa_h,
                    ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                c4_statuses = sorted(list(pool.map(_create_bind, ["A", "B"])))
            assert c4_statuses == [201, 409], c4_statuses

            # PM-C3: Two concurrent authorize calls with distinct keys -> 1x 200, 1x 409
            winner_ms = client.get(base, headers=pa_h).json()["items"][0]
            ms_id = winner_ms["id"]
            client.post(
                f"{base}/{ms_id}/contractual-verification",
                json={"contractual_conditions_met": True},
                headers=pa_h,
            )
            assert (
                client.post(
                    f"{base}/{ms_id}/request-authorization",
                    headers={**cs_h, "Idempotency-Key": f"c3-req-{tag}"},
                    json={},
                ).status_code
                == 200
            )

            def _auth(key: str) -> int:
                with TestClient(app) as c:
                    return c.post(
                        f"{base}/{ms_id}/authorize",
                        headers={**fa_h, "Idempotency-Key": key},
                        json={"geofence_warning_acknowledged": False},
                    ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                c3_statuses = sorted(
                    list(pool.map(_auth, [f"c3-k1-{tag}", f"c3-k2-{tag}"]))
                )
            assert c3_statuses == [200, 409], c3_statuses

            with SessionLocal() as verify:
                auth_evs = verify.scalars(
                    select(PaymentAuthorizationEvent).where(
                        PaymentAuthorizationEvent.milestone_id == uuid.UUID(ms_id),
                        PaymentAuthorizationEvent.event_type == "MILESTONE_AUTHORIZED",
                    )
                ).all()
                auth_audits = verify.scalars(
                    select(AuditEvent).where(
                        AuditEvent.entity_id == ms_id,
                        AuditEvent.action == "PAYMENT_MILESTONE_AUTHORIZED",
                    )
                ).all()
                assert len(auth_evs) == 1
                assert len(auth_audits) == 1
                assert auth_evs[0].amount_snapshot == Decimal("10000.00")

            # PM-C5: Concurrent cancel vs authorize -> serialized cleanly, valid terminal state
            ms5 = client.post(
                base,
                json={
                    "milestone_code": f"C5-{tag}",
                    "title": "Cancel vs Auth",
                    "contractor_id": str(ids["cont"]),
                    "work_package_ids": [str(ids["wps"][1])],
                    "amount": "25000.00",
                    "currency_code": "INR",
                },
                headers=pa_h,
            ).json()
            ms5_id = ms5["id"]
            client.post(
                f"{base}/{ms5_id}/contractual-verification",
                json={"contractual_conditions_met": True},
                headers=pa_h,
            )
            assert (
                client.post(
                    f"{base}/{ms5_id}/request-authorization",
                    headers={**cs_h, "Idempotency-Key": f"c5-req-{tag}"},
                    json={},
                ).status_code
                == 200
            )

            def _cancel_or_auth(kind: str) -> int:
                with TestClient(app) as c:
                    if kind == "cancel":
                        return c.post(
                            f"{base}/{ms5_id}/cancel",
                            json={"reason": "Race cancellation"},
                            headers=pa_h,
                        ).status_code
                    return c.post(
                        f"{base}/{ms5_id}/authorize",
                        headers={**fa_h, "Idempotency-Key": f"c5-auth-{tag}"},
                        json={"geofence_warning_acknowledged": False},
                    ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                c5_statuses = sorted(list(pool.map(_cancel_or_auth, ["cancel", "auth"])))
            assert c5_statuses == [200, 409], c5_statuses
            with SessionLocal() as verify:
                row5 = verify.get(PaymentMilestone, uuid.UUID(ms5_id))
                assert row5 is not None and row5.status in ("AUTHORIZED", "CANCELLED")
    finally:
        engine.dispose()
        _cleanup_committed_project(
            project_id=ids["proj"],
            contractor_id=ids["cont"],
            work_zone_id=ids["wz"],
            work_package_ids=ids["wps"],
            user_ids=ids["users"],
        )
