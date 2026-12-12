"""Tests for the development-only, idempotent ``python -m app.cli seed-demo`` workflow."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app import cli
from app.api.v1.dependencies import get_app_settings, get_db_session
from app.core.config import Settings
from app.core.security import hash_password, verify_password
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.platform_role import PlatformRole
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.task_dependency import TaskDependency
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.services.activity_compatibility_service import canonicalize_activity_pair
from app.services.demo_seed_service import (
    DEMO_CONTRACTOR_ALPHA,
    DEMO_CONTRACTOR_BETA,
    DEMO_PLATFORM_ADMIN_EMAIL,
    DEMO_PROJECT_NAME,
    DemoSeedConfigError,
    DemoSeedConflictError,
    DemoSeedSecurityError,
    DemoSeedService,
)


def _make_dev_seed_settings(
    *,
    app_env: str = "development",
    demo_enabled: bool = True,
    admin_pw: str | None = "AdminDemoPass#2026!",
    supervisor_pw: str | None = "SuperDemoPass#2026!",
    engineer_pw: str | None = "EnginDemoPass#2026!",
    inspector_pw: str | None = "InspecDemoPass#2026!",
    platform_admin_pw: str | None = "123456789012345",
) -> Settings:
    return Settings(
        APP_ENV=app_env,  # type: ignore[arg-type]
        APP_LOG_LEVEL="WARNING",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="demo-seed-test-jwt-secret-key-at-least-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        DEMO_SEED_ENABLED=demo_enabled,
        DEMO_ADMIN_PASSWORD=admin_pw,
        DEMO_SUPERVISOR_PASSWORD=supervisor_pw,
        DEMO_ENGINEER_PASSWORD=engineer_pw,
        DEMO_INSPECTOR_PASSWORD=inspector_pw,
        DEMO_PLATFORM_ADMIN_PASSWORD=platform_admin_pw,
    )


@pytest.fixture()
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()
    engine.dispose()


@pytest.fixture()
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


class _SavepointSessionProxy:
    """Wrap an existing rolled-back test Session so CLI commit/rollback stays isolated."""

    def __init__(self, inner: Session) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)

    def commit(self) -> None:
        self._inner.flush()

    def rollback(self) -> None:
        return None


def _patch_cli_session(monkeypatch: pytest.MonkeyPatch, db_session: Session) -> None:
    @contextmanager
    def _ctx() -> Generator[_SavepointSessionProxy]:
        yield _SavepointSessionProxy(db_session)

    monkeypatch.setattr(cli, "get_session_factory", lambda: _ctx)


def test_seed_demo_initial_execution_and_idempotent_rerun(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _make_dev_seed_settings()
    _patch_cli_session(monkeypatch, db_session)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    # Initial run provisions full environment
    rc1 = cli.main(["seed-demo"])
    assert rc1 == 0
    out1 = capsys.readouterr().out
    assert "APPLIED" in out1
    assert "admin@infrapulse.example.com" in out1
    assert "supervisor@infrapulse.example.com" in out1
    assert "engineer@infrapulse.example.com" in out1
    assert "inspector@infrapulse.example.com" in out1
    assert DEMO_PLATFORM_ADMIN_EMAIL in out1
    # Secrets must never appear in CLI output
    for secret in (
        settings.DEMO_ADMIN_PASSWORD,
        settings.DEMO_SUPERVISOR_PASSWORD,
        settings.DEMO_ENGINEER_PASSWORD,
        settings.DEMO_INSPECTOR_PASSWORD,
        settings.DEMO_PLATFORM_ADMIN_PASSWORD,
    ):
        assert secret is not None and secret not in out1

    assert db_session.scalar(select(func.count(User.id))) == 5
    assert db_session.scalar(select(func.count(Project.id))) == 1
    assert db_session.scalar(select(func.count(Contractor.id))) == 2
    assert db_session.scalar(select(func.count(ProjectContractor.id))) == 2
    assert db_session.scalar(select(func.count(UserProjectRole.id))) == 4
    assert db_session.scalar(select(func.count(UserPlatformRole.id))) == 1
    assert db_session.scalar(select(func.count(ActivityCompatibility.id))) == 6
    assert db_session.scalar(select(func.count(WorkZone.id))) == 2
    assert db_session.scalar(select(func.count(WorkPackage.id))) == 3
    assert db_session.scalar(select(func.count(Reservation.id))) == 3
    assert db_session.scalar(select(func.count(TaskDependency.id))) == 1
    audit_count_after_first = db_session.scalar(select(func.count(AuditEvent.id)))
    assert audit_count_after_first is not None and audit_count_after_first > 0

    # Verify strict RBAC pairing & contractor bindings
    memberships = list(db_session.scalars(select(UserProjectRole)))
    by_email = {
        m.user.email: (m.role.code, m.contractor.name if m.contractor else None, m.is_active)
        for m in memberships
    }
    assert by_email == {
        "admin@infrapulse.example.com": ("PROJECT_ADMINISTRATOR", None, True),
        "inspector@infrapulse.example.com": ("QUALITY_INSPECTOR", None, True),
        "supervisor@infrapulse.example.com": ("CONTRACTOR_SUPERVISOR", DEMO_CONTRACTOR_ALPHA, True),
        "engineer@infrapulse.example.com": ("FIELD_ENGINEER", DEMO_CONTRACTOR_ALPHA, True),
    }

    # Verify realistic work-package engineer assignment & readiness/blocked states
    wps = {wp.title: wp for wp in db_session.scalars(select(WorkPackage))}
    eng_user = db_session.scalar(
        select(User).where(User.email == "engineer@infrapulse.example.com")
    )
    assert eng_user is not None
    assert wps["Trench Excavation — North Corridor"].status == "READY_TO_START"
    assert wps["Trench Excavation — North Corridor"].assigned_engineer_id == eng_user.id
    assert wps["Surface Reinstatement — East Junction"].status == "READY_TO_START"
    assert wps["Surface Reinstatement — East Junction"].assigned_engineer_id == eng_user.id
    assert wps["Fiber Conduit Installation — North Corridor"].status == "BLOCKED"

    # Repeated execution reuses all records without duplicates or extra audits
    rc2 = cli.main(["seed-demo"])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "user=REUSED | membership=REUSED" in out2
    assert "user=REUSED | role_assignment=REUSED" in out2
    assert "created=0, reused=6" in out2
    assert db_session.scalar(select(func.count(User.id))) == 5
    assert db_session.scalar(select(func.count(UserPlatformRole.id))) == 1
    assert db_session.scalar(select(func.count(Project.id))) == 1
    assert db_session.scalar(select(func.count(WorkPackage.id))) == 3
    assert db_session.scalar(select(func.count(AuditEvent.id))) == audit_count_after_first


def test_seed_demo_preserves_manually_modified_existing_records(db_session: Session) -> None:
    settings = _make_dev_seed_settings()
    custom_pw = "CustomManualPass#999!"
    custom_hash = hash_password(custom_pw, settings)
    existing_admin = User(
        email="admin@infrapulse.example.com",
        password_hash=custom_hash,
        display_name="Custom Admin Name",
        is_active=True,
    )
    db_session.add(existing_admin)
    db_session.flush()

    summary1 = DemoSeedService().seed_demo(db_session, settings=settings, dry_run=False)
    admin_summary = next(a for a in summary1.accounts if a.email == "admin@infrapulse.example.com")
    assert admin_summary.user_outcome == "REUSED"
    assert admin_summary.membership_outcome == "CREATED"

    # Existing password and display_name must remain untouched
    reloaded_admin = db_session.scalar(
        select(User).where(User.email == "admin@infrapulse.example.com")
    )
    assert reloaded_admin is not None
    assert reloaded_admin.display_name == "Custom Admin Name"
    assert verify_password(custom_pw, reloaded_admin.password_hash, settings)

    # Manually edit project description and advance a work package; rerun preserves both
    proj = db_session.scalar(select(Project).where(Project.name == DEMO_PROJECT_NAME))
    assert proj is not None
    proj.description = "Edited by local engineer"
    wp_trench = db_session.scalar(
        select(WorkPackage).where(WorkPackage.title == "Trench Excavation — North Corridor")
    )
    assert wp_trench is not None
    wp_trench.status = "IN_PROGRESS"
    db_session.flush()

    summary2 = DemoSeedService().seed_demo(db_session, settings=settings, dry_run=False)
    assert summary2.project.outcome == "REUSED"
    db_session.expire_all()
    proj_after = db_session.scalar(select(Project).where(Project.id == proj.id))
    wp_after = db_session.scalar(select(WorkPackage).where(WorkPackage.id == wp_trench.id))
    assert proj_after is not None and proj_after.description == "Edited by local engineer"
    assert wp_after is not None and wp_after.status == "IN_PROGRESS"


@pytest.mark.parametrize("bad_env", ["production", "staging", "test"])
def test_seed_demo_rejects_non_development_environments(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    bad_env: str,
) -> None:
    settings = _make_dev_seed_settings(app_env=bad_env, demo_enabled=True)
    with pytest.raises(DemoSeedSecurityError, match="APP_ENV='development'"):
        DemoSeedService().seed_demo(db_session, settings=settings)

    _patch_cli_session(monkeypatch, db_session)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    rc = cli.main(["seed-demo"])
    assert rc == 1
    assert "Error:" in capsys.readouterr().err
    assert db_session.scalar(select(func.count(User.id))) == 0


def test_seed_demo_rejects_missing_toggle_or_missing_weak_passwords(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    disabled_settings = _make_dev_seed_settings(demo_enabled=False)
    with pytest.raises(DemoSeedSecurityError, match="DEMO_SEED_ENABLED=true"):
        DemoSeedService().seed_demo(db_session, settings=disabled_settings)

    missing_pw_settings = _make_dev_seed_settings(engineer_pw=None)
    with pytest.raises(DemoSeedConfigError, match="DEMO_ENGINEER_PASSWORD"):
        DemoSeedService().seed_demo(db_session, settings=missing_pw_settings)

    weak_pw_settings = _make_dev_seed_settings(inspector_pw="short")
    with pytest.raises(DemoSeedConfigError, match="DEMO_INSPECTOR_PASSWORD"):
        DemoSeedService().seed_demo(db_session, settings=weak_pw_settings)

    _patch_cli_session(monkeypatch, db_session)
    monkeypatch.setattr(cli, "get_settings", lambda: missing_pw_settings)
    assert cli.main(["seed-demo"]) == 1
    assert "short" not in capsys.readouterr().err
    assert db_session.scalar(select(func.count(User.id))) == 0


def test_seed_demo_dry_run_makes_zero_database_changes(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _make_dev_seed_settings()
    _patch_cli_session(monkeypatch, db_session)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    rc = cli.main(["seed-demo", "--dry-run"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "DRY-RUN PREVIEW" in out
    assert "admin@infrapulse.example.com" in out
    assert settings.DEMO_ADMIN_PASSWORD not in out  # type: ignore[operator]

    # Nothing persisted — not even users, projects, zones, packages, or audit events
    assert db_session.scalar(select(func.count(User.id))) == 0
    assert db_session.scalar(select(func.count(Project.id))) == 0
    assert db_session.scalar(select(func.count(Contractor.id))) == 0
    assert db_session.scalar(select(func.count(WorkZone.id))) == 0
    assert db_session.scalar(select(func.count(WorkPackage.id))) == 0
    assert db_session.scalar(select(func.count(AuditEvent.id))) == 0


def test_seed_demo_conflict_and_atomic_rollback(db_session: Session) -> None:
    settings = _make_dev_seed_settings()

    # 1. Inactive pre-existing user triggers DemoSeedConflictError without partial writes
    inactive_user = User(
        email="supervisor@infrapulse.example.com",
        password_hash=hash_password("InactiveSeedPass#123!", settings),
        display_name="Inactive User",
        is_active=False,
    )
    db_session.add(inactive_user)
    db_session.flush()
    with pytest.raises(DemoSeedConflictError, match="inactive"):
        DemoSeedService().seed_demo(db_session, settings=settings)
    # Admin created before hitting supervisor must be rolled back atomically
    assert (
        db_session.scalar(select(User).where(User.email == "admin@infrapulse.example.com"))
        is None
    )
    db_session.rollback()

    # 2. Conflicting active role assignment on project fails safely
    summary = DemoSeedService().seed_demo(db_session, settings=settings)
    db_session.flush()
    project = db_session.get(Project, summary.project.id)
    assert project is not None

    # Change existing compatibility rule and verify conflict detection rejects silent overwrite
    act_cut = db_session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_CUTTING"))
    act_rest = db_session.scalar(
        select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION")
    )
    assert act_cut is not None and act_rest is not None
    ca, cb = canonicalize_activity_pair(act_cut.id, act_rest.id)
    rule = db_session.scalar(
        select(ActivityCompatibility).where(
            ActivityCompatibility.project_id == project.id,
            ActivityCompatibility.activity_a_id == ca,
            ActivityCompatibility.activity_b_id == cb,
        )
    )
    assert rule is not None
    rule.rule = "COMPATIBLE"
    db_session.flush()
    with pytest.raises(DemoSeedConflictError, match="conflicting"):
        DemoSeedService().seed_demo(db_session, settings=settings)
    rule.rule = "INCOMPATIBLE"
    db_session.flush()

    # Bind supervisor to a DIFFERENT contractor -> conflict
    beta = db_session.scalar(select(Contractor).where(Contractor.name == DEMO_CONTRACTOR_BETA))
    sup_role = db_session.scalar(select(Role).where(Role.code == "CONTRACTOR_SUPERVISOR"))
    sup_user = db_session.scalar(
        select(User).where(User.email == "supervisor@infrapulse.example.com")
    )
    assert beta is not None and sup_role is not None and sup_user is not None
    sup_mem = db_session.scalar(
        select(UserProjectRole).where(
            UserProjectRole.project_id == project.id,
            UserProjectRole.user_id == sup_user.id,
            UserProjectRole.role_id == sup_role.id,
        )
    )
    assert sup_mem is not None
    sup_mem.contractor_id = beta.id
    db_session.flush()
    with pytest.raises(DemoSeedConflictError, match="different contractor_id"):
        DemoSeedService().seed_demo(db_session, settings=settings)
    db_session.rollback()


def test_seed_demo_rollback_on_simulated_mid_run_error(db_session: Session) -> None:
    settings = _make_dev_seed_settings()

    class _BoomDeps:
        def get_edge(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Simulated mid-seed failure")

    svc = DemoSeedService(dep_repo=_BoomDeps())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="Simulated mid-seed failure"):
        svc.seed_demo(db_session, settings=settings)

    assert db_session.scalar(select(func.count(User.id))) == 0
    assert db_session.scalar(select(func.count(Project.id))) == 0
    assert db_session.scalar(select(func.count(Contractor.id))) == 0
    assert db_session.scalar(select(func.count(WorkZone.id))) == 0
    assert db_session.scalar(select(func.count(WorkPackage.id))) == 0
    assert db_session.scalar(select(func.count(AuditEvent.id))) == 0


def test_seed_demo_accounts_work_with_real_login_and_rbac(db_session: Session) -> None:
    settings = _make_dev_seed_settings()
    summary = DemoSeedService().seed_demo(db_session, settings=settings)

    app = create_app(settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_app_settings] = lambda: settings

    with TestClient(app) as client:
        tokens: dict[str, str] = {}
        creds = {
            "admin@infrapulse.example.com": settings.DEMO_ADMIN_PASSWORD,
            "supervisor@infrapulse.example.com": settings.DEMO_SUPERVISOR_PASSWORD,
            "engineer@infrapulse.example.com": settings.DEMO_ENGINEER_PASSWORD,
            "inspector@infrapulse.example.com": settings.DEMO_INSPECTOR_PASSWORD,
        }
        for email, pw in creds.items():
            assert pw is not None
            resp = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
            assert resp.status_code == 200, resp.text
            tokens[email] = resp.json()["access_token"]

        pid = str(summary.project.id)
        # Admin and Inspector can read project audit trail; Supervisor & Engineer receive 403
        for allowed in ("admin@infrapulse.example.com", "inspector@infrapulse.example.com"):
            r_aud = client.get(
                f"/api/v1/projects/{pid}/audit-events",
                headers={"Authorization": f"Bearer {tokens[allowed]}"},
            )
            assert r_aud.status_code == 200
            assert r_aud.json()["total"] > 0

        for denied in ("supervisor@infrapulse.example.com", "engineer@infrapulse.example.com"):
            r_aud_denied = client.get(
                f"/api/v1/projects/{pid}/audit-events",
                headers={"Authorization": f"Bearer {tokens[denied]}"},
            )
            assert r_aud_denied.status_code == 403

        # Field Engineer sees only assigned Alpha packages and can start WP2 (ROAD_RESTORATION)
        fe_headers = {"Authorization": f"Bearer {tokens['engineer@infrapulse.example.com']}"}
        r_wps = client.get(f"/api/v1/projects/{pid}/work-packages", headers=fe_headers)
        assert r_wps.status_code == 200
        assert r_wps.json()["total"] == 2
        wp2_id = str(summary.work_packages[1].id)

        r_start = client.post(
            f"/api/v1/projects/{pid}/work-packages/{wp2_id}/start",
            headers=fe_headers,
        )
        assert r_start.status_code == 200
        assert r_start.json()["status"] == "IN_PROGRESS"

        # Non-engineer roles cannot execute Start Work
        for role_email in ("admin@infrapulse.example.com", "inspector@infrapulse.example.com"):
            r_bad_start = client.post(
                f"/api/v1/projects/{pid}/work-packages/{wp2_id}/start",
                headers={"Authorization": f"Bearer {tokens[role_email]}"},
            )
            assert r_bad_start.status_code == 403
        assert uuid.UUID(wp2_id)


def test_seed_demo_platform_admin_idempotent_preservation_and_safeguards(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = _make_dev_seed_settings()
    _patch_cli_session(monkeypatch, db_session)
    monkeypatch.setattr(cli, "get_settings", lambda: settings)

    # Pre-existing installation Platform Administrator must remain untouched;
    # the one-time bootstrap lock must also stay intact.
    platform_role = db_session.scalar(
        select(PlatformRole).where(PlatformRole.code == "PLATFORM_ADMINISTRATOR")
    )
    assert platform_role is not None
    existing_admin_pw = "ExistingRealAdmin#2026!"
    real_admin = User(
        email="existing-real-admin@example.com",
        password_hash=hash_password(existing_admin_pw, settings),
        display_name="Real Installation Admin",
        is_active=True,
    )
    db_session.add(real_admin)
    db_session.flush()
    db_session.add(
        UserPlatformRole(
            user_id=real_admin.id,
            platform_role_id=platform_role.id,
            is_active=True,
        )
    )
    db_session.flush()

    # One-time bootstrap remains locked because an active PLATFORM_ADMINISTRATOR exists.
    assert (
        cli.main(["bootstrap-platform-admin", "--email", DEMO_PLATFORM_ADMIN_EMAIL])
        == 1
    )
    assert "locked" in capsys.readouterr().err.lower()

    # Dry-run makes zero writes.
    assert cli.main(["seed-demo-platform-admin", "--dry-run"]) == 0
    dry_out = capsys.readouterr().out
    assert "DRY-RUN PREVIEW" in dry_out
    assert DEMO_PLATFORM_ADMIN_EMAIL in dry_out
    assert "123456789012345" not in dry_out
    assert (
        db_session.scalar(select(User).where(User.email == DEMO_PLATFORM_ADMIN_EMAIL)) is None
    )

    # First applied run creates demo user + active PLATFORM_ADMINISTRATOR role assignment.
    assert cli.main(["seed-demo-platform-admin"]) == 0
    applied_out = capsys.readouterr().out
    assert "user=CREATED | role_assignment=CREATED" in applied_out
    assert "123456789012345" not in applied_out

    demo_user = db_session.scalar(
        select(User).where(User.email == DEMO_PLATFORM_ADMIN_EMAIL)
    )
    assert demo_user is not None
    assert demo_user.is_active is True
    assert demo_user.password_hash != "123456789012345"
    assert demo_user.password_hash.startswith("$argon2id$")
    assert verify_password("123456789012345", demo_user.password_hash, settings)

    active_assignments = list(
        db_session.scalars(
            select(UserPlatformRole).where(UserPlatformRole.is_active.is_(True))
        )
    )
    assert {row.user_id for row in active_assignments} == {real_admin.id, demo_user.id}

    # Existing real administrator remains untouched.
    reloaded_real = db_session.get(User, real_admin.id)
    assert reloaded_real is not None
    assert reloaded_real.is_active is True
    assert verify_password(existing_admin_pw, reloaded_real.password_hash, settings)

    # Idempotent rerun leaves user, password, role assignment, and audit count unchanged.
    audit_count_before = db_session.scalar(select(func.count(AuditEvent.id)))
    assert cli.main(["seed-demo-platform-admin"]) == 0
    rerun_out = capsys.readouterr().out
    assert "user=REUSED | role_assignment=REUSED" in rerun_out
    assert db_session.scalar(select(func.count(User.id))) == 2
    assert db_session.scalar(select(func.count(UserPlatformRole.id))) == 2
    assert db_session.scalar(select(func.count(AuditEvent.id))) == audit_count_before

    # Existing active user without active role gets only the missing role
    # assignment without resetting its password.
    demo_assignment = db_session.scalar(
        select(UserPlatformRole).where(
            UserPlatformRole.user_id == demo_user.id,
            UserPlatformRole.is_active.is_(True),
        )
    )
    assert demo_assignment is not None
    demo_assignment.is_active = False
    custom_demo_pw = "CustomChangedPass#2026!"
    demo_user.password_hash = hash_password(custom_demo_pw, settings)
    db_session.flush()

    backfill_summary = DemoSeedService().seed_demo_platform_admin(
        db_session, settings=settings
    )
    assert backfill_summary.account.user_outcome == "REUSED"
    assert backfill_summary.account.role_outcome == "CREATED"
    assert verify_password(custom_demo_pw, demo_user.password_hash, settings)

    # Non-development environments, disabled flag, and missing/weak password fail closed.
    for bad_env in ("production", "staging", "test"):
        bad_settings = _make_dev_seed_settings(app_env=bad_env, demo_enabled=True)
        with pytest.raises(DemoSeedSecurityError, match="APP_ENV='development'"):
            DemoSeedService().seed_demo_platform_admin(db_session, settings=bad_settings)

    with pytest.raises(DemoSeedSecurityError, match="DEMO_SEED_ENABLED=true"):
        DemoSeedService().seed_demo_platform_admin(
            db_session, settings=_make_dev_seed_settings(demo_enabled=False)
        )

    with pytest.raises(DemoSeedConfigError, match="DEMO_PLATFORM_ADMIN_PASSWORD"):
        DemoSeedService().seed_demo_platform_admin(
            db_session, settings=_make_dev_seed_settings(platform_admin_pw=None)
        )

    # Inactive demo user raises explicit conflict instead of silent reactivation.
    demo_user.is_active = False
    db_session.flush()
    with pytest.raises(DemoSeedConflictError, match="inactive"):
        DemoSeedService().seed_demo_platform_admin(db_session, settings=settings)


def test_seed_demo_platform_admin_login_rbac_and_logout_lifecycle(db_session: Session) -> None:
    settings = _make_dev_seed_settings(platform_admin_pw="123456789012345")
    summary = DemoSeedService().seed_demo(db_session, settings=settings)
    assert summary.platform_admin is not None

    app = create_app(settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    app.dependency_overrides[get_app_settings] = lambda: settings

    with TestClient(app) as client:
        # 1. Dedicated PLATFORM_ADMINISTRATOR demo user logs in cleanly via /auth/login.
        pa_login = client.post(
            "/api/v1/auth/login",
            json={"email": DEMO_PLATFORM_ADMIN_EMAIL, "password": "123456789012345"},
        )
        assert pa_login.status_code == 200, pa_login.text
        pa_body = pa_login.json()
        assert pa_body["user"]["email"] == DEMO_PLATFORM_ADMIN_EMAIL
        assert pa_body["user"]["is_platform_admin"] is True
        assert pa_body["user"]["platform_roles"] == ["PLATFORM_ADMINISTRATOR"]
        pa_headers = {"Authorization": f"Bearer {pa_body['access_token']}"}

        # 2. Platform administration APIs are accessible to PLATFORM_ADMINISTRATOR.
        r_proj = client.get("/api/v1/platform-admin/projects", headers=pa_headers)
        assert r_proj.status_code == 200
        assert r_proj.json()["total"] == 1
        r_admins = client.get("/api/v1/platform-admin/platform-admins", headers=pa_headers)
        assert r_admins.status_code == 200
        assert r_admins.json()["active_count"] == 1

        # 3. Existing 4 project-role demo users remain project-scoped and are denied
        # platform-admin APIs.
        for email, pw in (
            ("admin@infrapulse.example.com", settings.DEMO_ADMIN_PASSWORD),
            ("supervisor@infrapulse.example.com", settings.DEMO_SUPERVISOR_PASSWORD),
            ("engineer@infrapulse.example.com", settings.DEMO_ENGINEER_PASSWORD),
            ("inspector@infrapulse.example.com", settings.DEMO_INSPECTOR_PASSWORD),
        ):
            assert pw is not None
            r_login = client.post("/api/v1/auth/login", json={"email": email, "password": pw})
            assert r_login.status_code == 200
            body = r_login.json()
            assert body["user"]["is_platform_admin"] is False
            assert body["user"]["platform_roles"] == []
            headers = {"Authorization": f"Bearer {body['access_token']}"}
            assert client.get("/api/v1/platform-admin/projects", headers=headers).status_code == 403
            assert (
                client.get("/api/v1/platform-admin/platform-admins", headers=headers).status_code
                == 403
            )

        # 4. Logout invalidates token and subsequent login succeeds cleanly.
        assert client.post("/api/v1/auth/logout", headers=pa_headers).status_code == 200
        assert client.get("/api/v1/platform-admin/projects", headers=pa_headers).status_code == 401
        pa_relogin = client.post(
            "/api/v1/auth/login",
            json={"email": DEMO_PLATFORM_ADMIN_EMAIL, "password": "123456789012345"},
        )
        assert pa_relogin.status_code == 200
        pa_relogin_headers = {"Authorization": f"Bearer {pa_relogin.json()['access_token']}"}
        assert (
            client.get("/api/v1/platform-admin/projects", headers=pa_relogin_headers).status_code
            == 200
        )

        # 5. Access depends on active DB role assignment, not hardcoded email.
        assignment = db_session.scalar(
            select(UserPlatformRole).where(
                UserPlatformRole.user_id == summary.platform_admin.user_id,
                UserPlatformRole.is_active.is_(True),
            )
        )
        assert assignment is not None
        assignment.is_active = False
        db_session.flush()
        assert (
            client.get("/api/v1/platform-admin/projects", headers=pa_relogin_headers).status_code
            == 403
        )
