"""Payment Phase 1 Increment 2 schema, constraint, trigger, and migration tests (PM-M1..PM-M9)."""
from __future__ import annotations

import os
import subprocess
import sys
import uuid
from collections.abc import Generator
from decimal import Decimal

import pytest
from dotenv import dotenv_values
from sqlalchemy import URL, Connection, create_engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.audit_sanitizer import sanitize_audit_details_for_read, validate_audit_details
from app.core.permissions import RoleCode
from app.db.base import utc_now
from app.db.session import resolve_database_url
from app.models.payment_authorization_event import (
    PaymentAuthorizationEvent,
    PaymentAuthorizationEventImmutableError,
)
from app.models.payment_milestone import PaymentMilestone
from app.models.payment_milestone_work_package import PaymentMilestoneWorkPackage
from app.models.role import Role
from tests.payment_test_helpers import (
    make_test_settings,
    seed_contractor,
    seed_project,
    seed_user,
    seed_work_package,
    seed_work_zone,
)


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


def _run_alembic_on_mig_db(*args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["ALEMBIC_DB_NAME"] = "infrapulse_migration_test"
    env.pop("ALEMBIC_DATABASE_URL", None)
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "backend/alembic.ini", *args],
        env=env,
        capture_output=True,
        text=True,
    )


def test_pm_m1_migration_b_round_trip_and_pm_m2_safe_downgrade_refusal() -> None:
    """PM-M1 & PM-M2 strictly against isolated infrapulse_migration_test."""
    dotenv_vals = dotenv_values(".env")
    env_map = {k: str(v) for k, v in dotenv_vals.items() if v is not None}
    env_map.update(os.environ)
    mig_url = URL.create(
        "postgresql+psycopg",
        username=env_map["MIGRATOR_DB_USER"].strip(),
        password=env_map["MIGRATOR_DB_PASSWORD"],
        host="localhost",
        port=int(env_map.get("ALEMBIC_DB_PORT", "5432")),
        database="infrapulse_migration_test",
    )
    mig_engine = create_engine(mig_url)
    try:
        with mig_engine.begin() as conn:
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            assert conn.execute(text("SELECT current_database()")).scalar_one() == (
                "infrapulse_migration_test"
            )
            srid_cnt = conn.execute(
                text("SELECT COUNT(*) FROM public.spatial_ref_sys")
            ).scalar_one()
            assert srid_cnt == 8500

        # PM-M1: upgrade head -> downgrade 8f3c1e7a2b94 -> upgrade head -> check
        assert _run_alembic_on_mig_db("upgrade", "head").returncode == 0
        assert _run_alembic_on_mig_db("downgrade", "8f3c1e7a2b94").returncode == 0

        # PM-M2: refuse downgrading Migration A while a FINANCE_APPROVER membership exists
        uid, pid, upr_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        try:
            with mig_engine.begin() as conn:
                conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
                fa_rid = conn.execute(
                    text("SELECT id FROM public.roles WHERE code = 'FINANCE_APPROVER'")
                ).scalar_one()
                conn.execute(
                    text(
                        "INSERT INTO public.users (id, email, display_name, password_hash, "
                        "is_active, token_version) "
                        "VALUES (:id, :email, 'Mig Temp', 'placeholder', true, 1)"
                    ),
                    {"id": uid, "email": f"pm-m2-{uid.hex[:8]}@example.invalid"},
                )
                conn.execute(
                    text(
                        "INSERT INTO public.projects (id, name, status, zone_mode, created_by) "
                        "VALUES (:id, :name, 'ACTIVE', 'DYNAMIC', :uid)"
                    ),
                    {"id": pid, "name": f"PM-M2 {pid.hex[:8]}", "uid": uid},
                )
                conn.execute(
                    text(
                        "INSERT INTO public.user_project_roles "
                        "(id, user_id, project_id, role_id, is_active) "
                        "VALUES (:id, :uid, :pid, :rid, true)"
                    ),
                    {"id": upr_id, "uid": uid, "pid": pid, "rid": fa_rid},
                )
            refused = _run_alembic_on_mig_db("downgrade", "2d9ef637df79")
            assert refused.returncode != 0
            assert "Cannot downgrade migration '8f3c1e7a2b94'" in (
                refused.stdout + "\n" + refused.stderr
            )
        finally:
            with mig_engine.begin() as conn:
                conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
                conn.execute(
                    text("DELETE FROM public.user_project_roles WHERE id = :id"), {"id": upr_id}
                )
                conn.execute(text("DELETE FROM public.projects WHERE id = :id"), {"id": pid})
                conn.execute(text("DELETE FROM public.users WHERE id = :id"), {"id": uid})

        assert _run_alembic_on_mig_db("upgrade", "head").returncode == 0
        chk = _run_alembic_on_mig_db("check")
        assert chk.returncode == 0, chk.stdout + "\n" + chk.stderr
    finally:
        mig_engine.dispose()


def test_pm_m3_role_check_constraint(db_session: Session) -> None:
    """PM-M3: roles CHECK accepts FINANCE_APPROVER and rejects arbitrary roles."""
    bad = Role(code="PAYOUT_BOSS", name="Invalid")
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(bad)
        db_session.flush()


@pytest.mark.parametrize(
    ("amount", "currency"),
    [
        (Decimal("0.00"), "INR"),
        (Decimal("-100.00"), "INR"),
        (Decimal("100.00"), None),
        (None, "INR"),
        (Decimal("100.00"), "inr"),
        (Decimal("100.00"), "USD"),
        (Decimal("100.00"), "EUR"),
        (Decimal("100.00"), "ZZZ"),
        (Decimal("100.00"), "XXX"),
        (Decimal("100.00"), "XTS"),
        (Decimal("100.00"), "TRL"),
        (Decimal("100.00"), "EEK"),
    ],
)
def test_pm_m4_inr_only_and_paired_amount_db_checks(
    db_session: Session,
    amount: Decimal | None,
    currency: str | None,
) -> None:
    """PM-M4: DB rejects invalid amounts, unpaired pairs, lowercase, and non-INR codes."""
    settings = make_test_settings(resolve_database_url())
    tag = uuid.uuid4().hex[:8]
    user = seed_user(db_session, settings, email=f"m4-{tag}@example.com", name="M4")
    proj = seed_project(db_session, name=f"M4 {tag}", creator=user)
    contractor = seed_contractor(session=db_session, name=f"C-{tag}", project=proj)

    bad_ms = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"MS-{tag}",
        title="Bad monetary terms",
        amount=amount,
        currency_code=currency,
        created_by=user.id,
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(bad_ms)
        db_session.flush()


def test_pm_m4_accepts_exact_inr_decimal_and_pm_m5_maker_checker(db_session: Session) -> None:
    """PM-M4 valid INR acceptance + PM-M5 DB CHECK authorized_by <> requested_by."""
    settings = make_test_settings(resolve_database_url())
    tag = uuid.uuid4().hex[:8]
    user = seed_user(db_session, settings, email=f"m5-{tag}@example.com", name="M5")
    proj = seed_project(db_session, name=f"M5 {tag}", creator=user)
    contractor = seed_contractor(session=db_session, name=f"C-{tag}", project=proj)

    ok_ms = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"MS-OK-{tag}",
        title="Valid INR Milestone",
        amount=Decimal("250000.75"),
        currency_code="INR",
        created_by=user.id,
    )
    db_session.add(ok_ms)
    db_session.flush()
    assert ok_ms.amount == Decimal("250000.75")
    assert ok_ms.currency_code == "INR"

    self_auth_ms = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"MS-SELF-{tag}",
        title="Self Auth Forbidden",
        amount=Decimal("1000.00"),
        currency_code="INR",
        requested_by=user.id,
        authorized_by=user.id,
        created_by=user.id,
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(self_auth_ms)
        db_session.flush()


def test_pm_m6_active_binding_uniqueness_and_on_delete_restrict(db_session: Session) -> None:
    """PM-M6: partial unique active WP index, re-bind after deactivate, and ON DELETE RESTRICT."""
    settings = make_test_settings(resolve_database_url())
    tag = uuid.uuid4().hex[:8]
    user = seed_user(db_session, settings, email=f"m6-{tag}@example.com", name="M6")
    proj = seed_project(db_session, name=f"M6 {tag}", creator=user)
    contractor = seed_contractor(session=db_session, name=f"C-{tag}", project=proj)
    wz = seed_work_zone(db_session, project=proj, creator=user)
    wp = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=user, title="WP-M6"
    )

    ms1 = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"M6-1-{tag}",
        title="First",
        created_by=user.id,
    )
    ms2 = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"M6-2-{tag}",
        title="Second",
        created_by=user.id,
    )
    db_session.add_all([ms1, ms2])
    db_session.flush()

    b1 = PaymentMilestoneWorkPackage(
        milestone_id=ms1.id,
        project_id=proj.id,
        contractor_id=contractor.id,
        work_package_id=wp.id,
        is_mandatory=True,
        is_active=True,
        created_by=user.id,
    )
    db_session.add(b1)
    db_session.flush()

    # Duplicate active binding rejected
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(
            PaymentMilestoneWorkPackage(
                milestone_id=ms2.id,
                project_id=proj.id,
                contractor_id=contractor.id,
                work_package_id=wp.id,
                is_mandatory=True,
                is_active=True,
                created_by=user.id,
            )
        )
        db_session.flush()

    # Deactivating first binding allows binding same WP to second milestone while retaining history
    b1.is_active = False
    db_session.flush()
    b2 = PaymentMilestoneWorkPackage(
        milestone_id=ms2.id,
        project_id=proj.id,
        contractor_id=contractor.id,
        work_package_id=wp.id,
        is_mandatory=True,
        is_active=True,
        created_by=user.id,
    )
    db_session.add(b2)
    db_session.flush()

    # Optional (is_mandatory=False) rejected by CHECK
    wp2 = seed_work_package(
        db_session, project=proj, contractor=contractor, work_zone=wz, creator=user, title="WP-M6B"
    )
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(
            PaymentMilestoneWorkPackage(
                milestone_id=ms2.id,
                project_id=proj.id,
                contractor_id=contractor.id,
                work_package_id=wp2.id,
                is_mandatory=False,
                is_active=True,
                created_by=user.id,
            )
        )
        db_session.flush()

    # Verify ON DELETE RESTRICT FK action metadata directly in pg_constraint
    fk_actions = db_session.execute(
        text(
            "SELECT conname, confdeltype FROM pg_constraint "
            "WHERE conrelid = 'public.payment_milestone_work_packages'::regclass "
            "AND contype = 'f'"
        )
    ).all()
    assert fk_actions
    assert all(deltype == "r" for _, deltype in fk_actions), fk_actions


def test_pm_m7_runtime_grants_and_pm_m8_orm_immutability(db_session: Session) -> None:
    """PM-M7 (runtime role SQLSTATE 42501) + PM-M8 (ORM hooks & bulk execute guard)."""
    settings = make_test_settings(resolve_database_url())
    tag = uuid.uuid4().hex[:8]
    user = seed_user(db_session, settings, email=f"m7-{tag}@example.com", name="M7")
    proj = seed_project(db_session, name=f"M7 {tag}", creator=user)
    contractor = seed_contractor(session=db_session, name=f"C-{tag}", project=proj)

    ms = PaymentMilestone(
        project_id=proj.id,
        contractor_id=contractor.id,
        milestone_code=f"M7-{tag}",
        title="Ledger Test",
        created_by=user.id,
    )
    db_session.add(ms)
    db_session.flush()

    ev = PaymentAuthorizationEvent(
        milestone_id=ms.id,
        project_id=proj.id,
        event_type="MILESTONE_CREATED",
        previous_status=None,
        new_status="PENDING",
        actor_user_id=user.id,
        actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
        occurred_at=utc_now(),
    )
    db_session.add(ev)
    db_session.flush()

    # PM-M7: runtime DB role cannot UPDATE/DELETE/TRUNCATE events or DELETE/TRUNCATE milestones
    for stmt_sql in (
        "UPDATE public.payment_authorization_events SET notes = 'tamper' WHERE id = :id",
        "DELETE FROM public.payment_authorization_events WHERE id = :id",
        "TRUNCATE TABLE public.payment_authorization_events",
        "DELETE FROM public.payment_milestones WHERE id = :mid",
        "TRUNCATE TABLE public.payment_milestones",
        "DELETE FROM public.payment_milestone_work_packages",
    ):
        with pytest.raises(ProgrammingError) as exc_info, db_session.begin_nested():
            db_session.execute(text(stmt_sql), {"id": ev.id, "mid": ms.id})
        orig = exc_info.value.orig
        assert getattr(orig, "sqlstate", None) == "42501"

    # PM-M8: SQLAlchemy ORM before_update, before_delete, and bulk execute guards
    db_session.commit()  # Release savepoint into outer rolled-back transaction.
    ev_id = ev.id
    with pytest.raises(PaymentAuthorizationEventImmutableError), db_session.begin_nested():
        db_session.execute(
            PaymentAuthorizationEvent.__table__.update()
            .where(PaymentAuthorizationEvent.id == ev_id)
            .values(notes="bulk")
        )
    with pytest.raises(PaymentAuthorizationEventImmutableError), db_session.begin_nested():
        db_session.execute(
            PaymentAuthorizationEvent.__table__.delete().where(
                PaymentAuthorizationEvent.id == ev_id
            )
        )
    with pytest.raises(PaymentAuthorizationEventImmutableError):
        ev.notes = "mutated"
        db_session.flush()
    db_session.rollback()

    ev_reload = db_session.get(PaymentAuthorizationEvent, ev_id)
    assert ev_reload is not None
    with pytest.raises(PaymentAuthorizationEventImmutableError):
        db_session.delete(ev_reload)
        db_session.flush()
    db_session.rollback()


def test_pm_m9_audit_sanitizer_rejects_payment_secrets() -> None:
    """PM-M9: audit_sanitizer blocks sensitive banking/payment fields on write and read."""
    for key in ("account_number", "iban", "ifsc", "card_number", "cvv", "upi_id"):
        with pytest.raises(ValueError, match=key):
            validate_audit_details({key: "SENSITIVE-VALUE"})
        assert key not in sanitize_audit_details_for_read({key: "SENSITIVE-VALUE", "safe": "ok"})
