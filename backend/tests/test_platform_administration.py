"""Tests for Task 1.4: Platform Administration, invitations, SMTP, rate limits, and audit."""
from __future__ import annotations

import hashlib
import smtplib
import uuid
from collections.abc import Generator
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import PlatformRoleCode, RoleCode
from app.core.security import hash_password, normalize_email
from app.db.base import utc_now
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.project_invitation import ProjectInvitation
from app.models.role import Role
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole
from app.services.platform_admin_service import PlatformAdminService

TEST_PASSWORD = "PlatformAdmin!12345"


@pytest.fixture(scope="module")
def task14_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="task14-platform-admin-test-secret-key-32",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=50,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=50,
    )


@pytest.fixture
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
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
    task14_settings: Settings,
) -> Generator[TestClient]:
    app = create_app(task14_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client


def _seed_user(session: Session, settings: Settings, *, email: str, name: str) -> User:
    u = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=True,
    )
    session.add(u)
    session.flush()
    return u


def _login(client: TestClient, *, email: str, password: str = TEST_PASSWORD) -> dict[str, object]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return res.json()  # type: ignore[no-any-return]


# ---------------------------------------------------------------------------
# Slice 1: Global Platform Role, Zero-Admin CLI Bootstrap, Grant/Revoke Guards
# ---------------------------------------------------------------------------


def test_platform_admin_bootstrap_lock_rbac_and_last_admin_protection(
    api_client: TestClient,
    db_session: Session,
    task14_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    svc = PlatformAdminService()

    # 1. CLI bootstrap creates user & grants PLATFORM_ADMINISTRATOR when 0 active admins exist
    admin1, created = svc.bootstrap_platform_admin_cli(
        db_session,
        email=f"plat-1-{tag}@example.com",
        display_name="Platform Admin 1",
        password=TEST_PASSWORD,
        settings=task14_settings,
    )
    assert created is True

    # Verify bootstrap audit event recorded cleanly (project_id is None, CLI_OPERATOR)
    boot_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "PLATFORM_ADMIN_BOOTSTRAPPED",
            AuditEvent.actor_user_id == admin1.id,
        )
    )
    assert boot_audit is not None
    assert boot_audit.project_id is None
    assert boot_audit.actor_role_code == "CLI_OPERATOR"

    # 2. Second CLI bootstrap attempt MUST fail once an active Platform Admin exists
    with pytest.raises(ValueError, match="bootstrap is locked"):
        svc.bootstrap_platform_admin_cli(
            db_session,
            email=f"plat-2-{tag}@example.com",
            display_name="Platform Admin 2",
            password=TEST_PASSWORD,
            settings=task14_settings,
        )

    # 3. Seed second ordinary user + a Project Administrator user
    admin2 = _seed_user(
        db_session, task14_settings, email=f"plat-2-{tag}@example.com", name="Candidate Admin 2"
    )
    proj_admin_user = _seed_user(
        db_session, task14_settings, email=f"pa-{tag}@example.com", name="Ordinary Project Admin"
    )
    proj = Project(
        name=f"Proj Scope Check {tag}",
        description="Scope check",
        status="ACTIVE",
        created_by=proj_admin_user.id,
    )
    db_session.add(proj)
    db_session.flush()
    pa_role = db_session.scalar(
        select(Role).where(Role.code == RoleCode.PROJECT_ADMINISTRATOR.value)
    )
    assert pa_role is not None
    db_session.add(
        UserProjectRole(
            user_id=proj_admin_user.id,
            project_id=proj.id,
            role_id=pa_role.id,
            is_active=True,
        )
    )
    db_session.commit()

    # 4. Login exposes server-resolved platform_roles cleanly; ordinary PA stays non-platform
    login_plat = _login(api_client, email=admin1.email)
    assert login_plat["user"]["is_platform_admin"] is True  # type: ignore[index]
    assert login_plat["user"]["platform_roles"] == [  # type: ignore[index]
        PlatformRoleCode.PLATFORM_ADMINISTRATOR.value
    ]
    plat_headers = {"Authorization": f"Bearer {login_plat['access_token']}"}

    login_pa = _login(api_client, email=proj_admin_user.email)
    assert login_pa["user"]["is_platform_admin"] is False  # type: ignore[index]
    assert login_pa["user"]["platform_roles"] == []  # type: ignore[index]
    pa_headers = {"Authorization": f"Bearer {login_pa['access_token']}"}

    # Unauthenticated and ordinary PROJECT_ADMINISTRATOR are denied on platform endpoints
    assert api_client.get("/api/v1/platform-admin/platform-admins").status_code == 401
    assert (
        api_client.get("/api/v1/platform-admin/platform-admins", headers=pa_headers).status_code
        == 403
    )
    assert (
        api_client.post(
            "/api/v1/platform-admin/platform-admins",
            headers=pa_headers,
            json={"email": proj_admin_user.email},
        ).status_code
        == 403
    )

    # 5. Cannot revoke the LAST active Platform Administrator
    last_del = api_client.delete(
        f"/api/v1/platform-admin/platform-admins/{admin1.id}",
        headers=plat_headers,
    )
    assert last_del.status_code == 409
    assert last_del.json()["error"]["code"] == "LAST_PLATFORM_ADMIN_REQUIRED"

    # 6. Platform Admin grants admin2, then revoking admin1 succeeds and invalidates tokens
    grant_res = api_client.post(
        "/api/v1/platform-admin/platform-admins",
        headers=plat_headers,
        json={"user_id": str(admin2.id)},
    )
    assert grant_res.status_code == 200
    assert grant_res.json()["mutation_status"] == "ASSIGNED"
    assert grant_res.json()["active_platform_admin_count"] == 2

    tok2 = _login(api_client, email=admin2.email)["access_token"]
    admin2_headers = {"Authorization": f"Bearer {tok2}"}
    revoke_res = api_client.delete(
        f"/api/v1/platform-admin/platform-admins/{admin1.id}",
        headers=admin2_headers,
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["mutation_status"] == "DEACTIVATED"
    assert revoke_res.json()["active_platform_admin_count"] == 1

    # admin1's previous JWT and newly re-issued access lose platform privileges cleanly
    assert (
        api_client.get("/api/v1/platform-admin/platform-admins", headers=plat_headers).status_code
        == 401
    )
    login_admin1_again = _login(api_client, email=admin1.email)
    assert login_admin1_again["user"]["is_platform_admin"] is False  # type: ignore[index]
    assert (
        api_client.get(
            "/api/v1/platform-admin/platform-admins",
            headers={"Authorization": f"Bearer {login_admin1_again['access_token']}"},
        ).status_code
        == 403
    )


# ---------------------------------------------------------------------------
# Slice 2: Project Creation, Atomicity, RBAC Isolation, Archival & Audit
# ---------------------------------------------------------------------------


def test_platform_project_creation_atomicity_isolation_archival_and_audit(
    api_client: TestClient,
    db_session: Session,
    task14_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    svc = PlatformAdminService()
    plat_admin, _ = svc.bootstrap_platform_admin_cli(
        db_session,
        email=f"plat-proj-{tag}@example.com",
        display_name="Plat Admin",
        password=TEST_PASSWORD,
        settings=task14_settings,
    )
    pa_candidate = _seed_user(
        db_session, task14_settings, email=f"pa-cand-{tag}@example.com", name="PA Cand"
    )
    pa_extra = _seed_user(
        db_session, task14_settings, email=f"pa-extra-{tag}@example.com", name="PA Extra"
    )
    cs_user = _seed_user(
        db_session, task14_settings, email=f"cs-{tag}@example.com", name="CS User"
    )
    fe_user = _seed_user(
        db_session, task14_settings, email=f"fe-{tag}@example.com", name="FE User"
    )
    qi_user = _seed_user(
        db_session, task14_settings, email=f"qi-{tag}@example.com", name="QI User"
    )
    inactive_user = _seed_user(
        db_session, task14_settings, email=f"inact-{tag}@example.com", name="Inactive"
    )
    inactive_user.is_active = False

    # Existing separate project where pa_candidate is PA, cs/fe/qi hold project roles
    existing_proj = Project(
        name=f"Existing Isolated {tag}",
        description="Existing",
        status="ACTIVE",
        created_by=pa_candidate.id,
    )
    contractor = Contractor(name=f"Plat Test Contractor {tag}", status="ACTIVE")
    db_session.add_all([existing_proj, contractor])
    db_session.flush()
    db_session.add(
        ProjectContractor(
            project_id=existing_proj.id,
            contractor_id=contractor.id,
            is_active=True,
            added_by_user_id=pa_candidate.id,
        )
    )
    roles = {r.code: r.id for r in db_session.scalars(select(Role))}
    for u, rc, c_id in [
        (pa_candidate, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs_user, RoleCode.CONTRACTOR_SUPERVISOR, contractor.id),
        (fe_user, RoleCode.FIELD_ENGINEER, contractor.id),
        (qi_user, RoleCode.QUALITY_INSPECTOR, None),
    ]:
        db_session.add(
            UserProjectRole(
                user_id=u.id,
                project_id=existing_proj.id,
                role_id=roles[rc.value],
                contractor_id=c_id,
                is_active=True,
            )
        )
    db_session.commit()

    plat_t = _login(api_client, email=plat_admin.email)["access_token"]
    pa_t = _login(api_client, email=pa_candidate.email)["access_token"]
    cs_t = _login(api_client, email=cs_user.email)["access_token"]
    fe_t = _login(api_client, email=fe_user.email)["access_token"]
    qi_t = _login(api_client, email=qi_user.email)["access_token"]
    plat_headers = {"Authorization": f"Bearer {plat_t}"}
    pa_headers = {"Authorization": f"Bearer {pa_t}"}
    cs_headers = {"Authorization": f"Bearer {cs_t}"}
    fe_headers = {"Authorization": f"Bearer {fe_t}"}
    qi_headers = {"Authorization": f"Bearer {qi_t}"}

    # All 4 project roles are denied on global listing & creation
    for h in (pa_headers, cs_headers, fe_headers, qi_headers):
        assert api_client.get("/api/v1/platform-admin/projects", headers=h).status_code == 403
        assert (
            api_client.post(
                "/api/v1/platform-admin/projects",
                headers=h,
                json={"name": f"Denied {tag}", "initial_admin_user_id": str(pa_candidate.id)},
            ).status_code
            == 403
        )
        assert api_client.get("/api/v1/platform-admin/audit-events", headers=h).status_code == 403

    # Atomic rollback check: invalid or inactive initial admin does NOT leave an orphan project
    orphan_name = f"Atomic Orphan Check {tag}"
    bad_admin = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={"name": orphan_name, "initial_admin_user_id": str(uuid.uuid4())},
    )
    assert bad_admin.status_code == 404
    assert db_session.scalar(select(Project).where(Project.name == orphan_name)) is None

    inact_admin = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={"name": orphan_name, "initial_admin_user_id": str(inactive_user.id)},
    )
    assert inact_admin.status_code == 409
    assert db_session.scalar(select(Project).where(Project.name == orphan_name)) is None

    # Create project cleanly with initial PROJECT_ADMINISTRATOR assignment
    proj_name = f"Chennai Corridor Phase {tag}"
    create_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": proj_name,
            "description": "Production corridor",
            "initial_admin_user_id": str(pa_candidate.id),
        },
    )
    assert create_res.status_code == 201
    created_body = create_res.json()
    assert created_body["assignment_mode"] == "DIRECT_MEMBERSHIP"
    new_proj_id = created_body["project"]["project"]["id"]
    assert created_body["project"]["project"]["active_admin_count"] == 1
    assert created_body["project"]["project_admins"][0]["user_email"] == pa_candidate.email

    # Duplicate project name (case-insensitive) fails 409
    dup_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={"name": proj_name.lower(), "initial_admin_user_id": str(pa_candidate.id)},
    )
    assert dup_res.status_code == 409
    assert dup_res.json()["error"]["code"] == "PROJECT_NAME_EXISTS"

    # Platform Admin WITHOUT project membership cannot access project-scoped operational endpoints
    assert (
        api_client.get(
            f"/api/v1/projects/{new_proj_id}/work-zones", headers=plat_headers
        ).status_code
        == 403
    )
    # Assigned PA DOES have normal /projects & project-scoped access
    pa_proj_list = api_client.get("/api/v1/projects", headers=pa_headers).json()
    assert new_proj_id in {item["id"] for item in pa_proj_list["items"]}
    # CS/FE/QI from existing_proj do NOT have access to new_proj_id
    for h in (cs_headers, fe_headers, qi_headers):
        assert api_client.get(f"/api/v1/projects/{new_proj_id}", headers=h).status_code == 403

    # Assign additional PA
    add_pa_res = api_client.post(
        f"/api/v1/platform-admin/projects/{new_proj_id}/admins",
        headers=plat_headers,
        json={"email": pa_extra.email},
    )
    assert add_pa_res.status_code == 200
    assert add_pa_res.json()["project"]["active_admin_count"] == 2

    # Verify archive succeeds cleanly on new empty project
    arch_res = api_client.post(
        f"/api/v1/platform-admin/projects/{new_proj_id}/archive",
        headers=plat_headers,
    )
    assert arch_res.status_code == 200
    assert arch_res.json()["project"]["status"] == "ARCHIVED"

    # System audit trail returns both PLATFORM_ONLY and project events
    plat_audit = api_client.get(
        "/api/v1/platform-admin/audit-events?scope=PLATFORM_ONLY",
        headers=plat_headers,
    )
    assert plat_audit.status_code == 200
    assert "PLATFORM_ADMIN_BOOTSTRAPPED" in {
        item["action"] for item in plat_audit.json()["items"]
    }
    proj_audit = api_client.get(
        f"/api/v1/platform-admin/audit-events?scope=PROJECT&project_id={new_proj_id}",
        headers=plat_headers,
    )
    assert proj_audit.status_code == 200
    assert {item["action"] for item in proj_audit.json()["items"]} >= {
        "PROJECT_CREATED",
        "PROJECT_ADMIN_BOOTSTRAPPED",
        "PROJECT_MEMBERSHIP_ASSIGNED",
        "PLATFORM_PROJECT_ARCHIVED",
    }


def _auth_headers(client: TestClient, *, email: str) -> dict[str, str]:
    token = _login(client, email=email)["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_project_invitation_smtp_delivery_fallback_and_revocation(
    api_client: TestClient,
    db_session: Session,
    task14_settings: Settings,
) -> None:
    """Verify SMTP SENT/FAILED/NOT_CONFIGURED accuracy, #token= fragment links, and revocation."""
    tag = uuid.uuid4().hex[:8]
    plat_admin, _ = PlatformAdminService().bootstrap_platform_admin_cli(
        db_session,
        email=f"plat.inv.{tag}@example.com",
        display_name="Plat Inv",
        password=TEST_PASSWORD,
        settings=task14_settings,
    )
    plat_headers = _auth_headers(api_client, email=plat_admin.email)

    # 1) SMTP disabled -> create_project(send_invitation=True) -> NOT_CONFIGURED + #token= link
    invited_email = f"fallback.pa.{tag}@example.com"
    create_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": f"Invitation Fallback Corridor {tag}",
            "description": "SMTP fallback validation",
            "initial_admin_email": invited_email,
            "send_invitation": True,
        },
    )
    assert create_res.status_code == 201, create_res.text
    created = create_res.json()
    assert created["assignment_mode"] == "INVITATION_ISSUED"
    assert created["invitation_delivery_status"] == "NOT_CONFIGURED"
    fallback_url = created["one_time_invitation_url"]
    assert isinstance(fallback_url, str)
    assert "#token=" in fallback_url
    assert "?token=" not in fallback_url
    raw_token = fallback_url.split("#token=", 1)[1]
    assert len(raw_token) >= 24

    project_id = uuid.UUID(created["project"]["project"]["id"])
    inv_row = db_session.scalar(
        select(ProjectInvitation).where(ProjectInvitation.project_id == project_id)
    )
    assert inv_row is not None
    expected_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    assert inv_row.token_hash == expected_hash
    assert inv_row.token_hash != raw_token

    # Raw token and hash never leak into audit_events details_json
    audits = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.project_id == project_id))
    )
    for ev in audits:
        serialized = str(ev.details_json)
        assert raw_token not in serialized
        assert expected_hash not in serialized

    # Duplicate active pending invitation on same email is blocked cleanly (409)
    dup_inv = api_client.post(
        f"/api/v1/platform-admin/projects/{project_id}/invitations",
        headers=plat_headers,
        json={"email": invited_email},
    )
    assert dup_inv.status_code == 409
    assert dup_inv.json()["error"]["code"] == "INVITATION_ALREADY_PENDING"

    # Revoke invitation cleanly and confirm token stops working
    revoke_res = api_client.post(
        f"/api/v1/platform-admin/projects/{project_id}/invitations/{inv_row.id}/revoke",
        headers=plat_headers,
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["invitation"]["status"] == "REVOKED"

    revoked_preview = api_client.post("/api/v1/invitations/preview", json={"token": raw_token})
    assert revoked_preview.status_code == 400
    assert revoked_preview.json()["error"]["code"] == "INVITATION_UNAVAILABLE"

    # 2) SMTP enabled & working -> SENT and no fallback URL exposed in response
    smtp_settings = Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY=task14_settings.JWT_SECRET_KEY,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=True,
        SMTP_HOST="smtp.internal.example",
        SMTP_PORT=587,
        SMTP_USE_TLS=True,
        SMTP_USE_SSL=False,
        SMTP_USERNAME="mailer@infrapulse.example",
        SMTP_PASSWORD="super-secret-smtp-password",
        SMTP_FROM_EMAIL="noreply@infrapulse.example",
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=50,
    )
    smtp_app = create_app(smtp_settings)

    def _override_smtp_db() -> Generator[Session]:
        yield db_session

    smtp_app.dependency_overrides[get_db_session] = _override_smtp_db

    sent_email_messages: list[object] = []
    mock_smtp_instance = MagicMock()
    mock_smtp_instance.send_message.side_effect = lambda msg: sent_email_messages.append(msg) or {}
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp_instance
    mock_smtp_cm.__exit__.return_value = False

    with (
        TestClient(smtp_app) as smtp_client,
        patch("app.services.email_service.smtplib.SMTP", return_value=mock_smtp_cm) as smtp_cls,
    ):
        sent_res = smtp_client.post(
            f"/api/v1/platform-admin/projects/{project_id}/invitations",
            headers=plat_headers,
            json={"email": f"smtp.ok.{tag}@example.com"},
        )
        assert sent_res.status_code == 201, sent_res.text
        sent_body = sent_res.json()
        assert sent_body["delivery_status"] == "SENT"
        assert sent_body["one_time_invitation_url"] is None
        smtp_cls.assert_called_once()
        mock_smtp_instance.starttls.assert_called_once()
        mock_smtp_instance.login.assert_called_once_with(
            "mailer@infrapulse.example", "super-secret-smtp-password"
        )
        assert len(sent_email_messages) == 1
        assert "#token=" in str(sent_email_messages[0])

    # 3) SMTP failure must report FAILED (never SENT) and fall back to manual #token= link
    fail_smtp_cm = MagicMock()
    fail_smtp_cm.__enter__.side_effect = smtplib.SMTPConnectError(421, "Service unavailable")
    with (
        TestClient(smtp_app) as smtp_client,
        patch("app.services.email_service.smtplib.SMTP", return_value=fail_smtp_cm),
    ):
        fail_res = smtp_client.post(
            f"/api/v1/platform-admin/projects/{project_id}/invitations",
            headers=plat_headers,
            json={"email": f"smtp.fail.{tag}@example.com"},
        )
        assert fail_res.status_code == 201, fail_res.text
        fail_body = fail_res.json()
        assert fail_body["delivery_status"] == "FAILED"
        assert fail_body["delivery_error"] is not None
        assert isinstance(fail_body["one_time_invitation_url"], str)
        assert "#token=" in fail_body["one_time_invitation_url"]


def test_invitation_only_registration_accept_replay_expiry_and_email_lock(
    api_client: TestClient,
    db_session: Session,
    task14_settings: Settings,
) -> None:
    """Verify fixed email/role registration-accept, existing-user accept, replay, and expiry."""
    tag = uuid.uuid4().hex[:8]
    plat_admin, _ = PlatformAdminService().bootstrap_platform_admin_cli(
        db_session,
        email=f"plat.reg.{tag}@example.com",
        display_name="Plat Reg",
        password=TEST_PASSWORD,
        settings=task14_settings,
    )
    existing_user = _seed_user(
        db_session, task14_settings, email=f"exist.pa.{tag}@example.com", name="Existing PA"
    )
    other_user = _seed_user(
        db_session, task14_settings, email=f"wrong.user.{tag}@example.com", name="Wrong User"
    )
    plat_headers = _auth_headers(api_client, email=plat_admin.email)

    new_email = f"new.onboarded.{tag}@example.com"
    create_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": f"Invited Onboarding Project {tag}",
            "initial_admin_email": new_email,
            "send_invitation": True,
        },
    )
    assert create_res.status_code == 201
    new_token = create_res.json()["one_time_invitation_url"].split("#token=", 1)[1]
    project_id = create_res.json()["project"]["project"]["id"]

    # Unknown token returns generic non-disclosing 400
    bad_preview = api_client.post(
        "/api/v1/invitations/preview",
        json={"token": "not-a-valid-invitation-token-value"},
    )
    assert bad_preview.status_code == 400
    assert bad_preview.json()["error"]["code"] == "INVITATION_UNAVAILABLE"

    # Valid token preview reveals only project + email + role
    preview_res = api_client.post("/api/v1/invitations/preview", json={"token": new_token})
    assert preview_res.status_code == 200
    assert preview_res.json()["invited_email"] == new_email
    assert preview_res.json()["role_code"] == RoleCode.PROJECT_ADMINISTRATOR.value

    # Extra client-supplied role/email/platform fields are rejected strictly (422)
    tampered = api_client.post(
        "/api/v1/invitations/register-and-accept",
        json={
            "token": new_token,
            "display_name": "Attacker PA",
            "password": "StrongInvite!12345",
            "email": "spoofed@example.com",
            "is_platform_admin": True,
        },
    )
    assert tampered.status_code == 422

    # Legitimate invitation-only registration creates user locked to invited_email + PA ONLY
    reg_res = api_client.post(
        "/api/v1/invitations/register-and-accept",
        json={
            "token": new_token,
            "display_name": "Onboarded Corridor Admin",
            "password": "StrongInvite!12345",
        },
    )
    assert reg_res.status_code == 201, reg_res.text
    reg_body = reg_res.json()
    assert reg_body["project_id"] == project_id
    assert reg_body["role_code"] == RoleCode.PROJECT_ADMINISTRATOR.value
    assert reg_body["user"]["email"] == new_email
    assert reg_body["user"]["is_platform_admin"] is False
    assert reg_body["user"]["platform_roles"] == []
    assert isinstance(reg_body["access_token"], str)

    new_pa_headers = {"Authorization": f"Bearer {reg_body['access_token']}"}
    assert (
        api_client.get(f"/api/v1/projects/{project_id}", headers=new_pa_headers).status_code
        == 200
    )
    assert (
        api_client.get("/api/v1/platform-admin/projects", headers=new_pa_headers).status_code == 403
    )
    assert (
        db_session.scalar(
            select(UserPlatformRole).where(
                UserPlatformRole.user_id == uuid.UUID(reg_body["user"]["id"])
            )
        )
        is None
    )

    # Single-use replay protection across preview, accept, and register-and-accept
    assert (
        api_client.post("/api/v1/invitations/preview", json={"token": new_token}).status_code == 400
    )
    assert (
        api_client.post(
            "/api/v1/invitations/register-and-accept",
            json={
                "token": new_token,
                "display_name": "Replay Attempt",
                "password": "StrongInvite!12345",
            },
        ).status_code
        == 400
    )

    # Existing user invitation cannot be abused via register-and-accept (non-disclosing)
    exist_inv_res = api_client.post(
        f"/api/v1/platform-admin/projects/{project_id}/invitations",
        headers=plat_headers,
        json={"email": existing_user.email},
    )
    assert exist_inv_res.status_code == 201
    exist_token = exist_inv_res.json()["one_time_invitation_url"].split("#token=", 1)[1]

    reg_exist = api_client.post(
        "/api/v1/invitations/register-and-accept",
        json={
            "token": exist_token,
            "display_name": "Duplicate Attempt",
            "password": "StrongInvite!12345",
        },
    )
    assert reg_exist.status_code == 400
    assert reg_exist.json()["error"]["code"] == "INVITATION_UNAVAILABLE"

    # Wrong authenticated user cannot accept another email's invitation
    wrong_headers = _auth_headers(api_client, email=other_user.email)
    wrong_accept = api_client.post(
        "/api/v1/invitations/accept",
        headers=wrong_headers,
        json={"token": exist_token},
    )
    assert wrong_accept.status_code == 400
    assert wrong_accept.json()["error"]["code"] == "INVITATION_UNAVAILABLE"

    # Matching existing user accepts cleanly, then token cannot be replayed
    exist_headers = _auth_headers(api_client, email=existing_user.email)
    ok_accept = api_client.post(
        "/api/v1/invitations/accept",
        headers=exist_headers,
        json={"token": exist_token},
    )
    assert ok_accept.status_code == 200
    assert ok_accept.json()["role_code"] == RoleCode.PROJECT_ADMINISTRATOR.value
    assert (
        api_client.post(
            "/api/v1/invitations/accept",
            headers=exist_headers,
            json={"token": exist_token},
        ).status_code
        == 400
    )

    # Expired invitation is rejected on preview and accept
    exp_res = api_client.post(
        f"/api/v1/platform-admin/projects/{project_id}/invitations",
        headers=plat_headers,
        json={"email": f"expired.{tag}@example.com"},
    )
    assert exp_res.status_code == 201
    exp_token = exp_res.json()["one_time_invitation_url"].split("#token=", 1)[1]
    exp_id = uuid.UUID(exp_res.json()["invitation"]["id"])
    exp_row = db_session.get(ProjectInvitation, exp_id)
    assert exp_row is not None
    exp_row.expires_at = utc_now() - timedelta(minutes=5)
    db_session.flush()

    assert (
        api_client.post("/api/v1/invitations/preview", json={"token": exp_token}).status_code
        == 400
    )


def test_auth_login_and_invitation_rate_limiting(
    db_session: Session,
) -> None:
    """Verify sliding-window rate limits return 429 with Retry-After on login and invitations."""
    tight_settings = Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="task14-ratelimit-test-secret-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=3,
        AUTH_RATE_LIMIT_WINDOW_SECONDS=60,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=3,
        INVITATION_RATE_LIMIT_WINDOW_SECONDS=60,
    )
    app = create_app(tight_settings)

    def _override_tight_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_tight_db

    with TestClient(app) as client:
        for _ in range(3):
            res = client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@example.com", "password": "wrong-password-1234"},
            )
            assert res.status_code == 401
        limited_login = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "wrong-password-1234"},
        )
        assert limited_login.status_code == 429
        assert limited_login.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert int(limited_login.headers["Retry-After"]) >= 1

        for _ in range(3):
            inv_res = client.post(
                "/api/v1/invitations/preview",
                json={"token": "invalid-invitation-token-123456"},
            )
            assert inv_res.status_code == 400
        limited_inv = client.post(
            "/api/v1/invitations/preview",
            json={"token": "invalid-invitation-token-123456"},
        )
        assert limited_inv.status_code == 429
        assert limited_inv.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert int(limited_inv.headers["Retry-After"]) >= 1


def test_platform_admin_optional_self_assignment_rbac_atomicity_and_audit(
    api_client: TestClient,
    db_session: Session,
    task14_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify optional self-assignment, RBAC separation, mutual exclusion, and rollback."""
    tag = uuid.uuid4().hex[:8]
    svc = PlatformAdminService()
    plat_admin, _ = svc.bootstrap_platform_admin_cli(
        db_session,
        email=f"plat-self-{tag}@example.com",
        display_name="Self Assign Plat Admin",
        password=TEST_PASSWORD,
        settings=task14_settings,
    )
    pa_user = _seed_user(
        db_session, task14_settings, email=f"pa-only-{tag}@example.com", name="PA Only"
    )
    fe_user = _seed_user(
        db_session, task14_settings, email=f"fe-only-{tag}@example.com", name="FE Only"
    )
    plain_user = _seed_user(
        db_session, task14_settings, email=f"plain-{tag}@example.com", name="Plain User"
    )

    isolated_proj = Project(
        name=f"Isolated Existing {tag}",
        description="Existing",
        status="ACTIVE",
        created_by=pa_user.id,
    )
    contractor = Contractor(name=f"Self Assign Contractor {tag}", status="ACTIVE")
    db_session.add_all([isolated_proj, contractor])
    db_session.flush()
    db_session.add(
        ProjectContractor(
            project_id=isolated_proj.id,
            contractor_id=contractor.id,
            is_active=True,
            added_by_user_id=pa_user.id,
        )
    )
    roles = {r.code: r.id for r in db_session.scalars(select(Role))}
    db_session.add_all(
        [
            UserProjectRole(
                user_id=pa_user.id,
                project_id=isolated_proj.id,
                role_id=roles[RoleCode.PROJECT_ADMINISTRATOR.value],
                contractor_id=None,
                is_active=True,
            ),
            UserProjectRole(
                user_id=fe_user.id,
                project_id=isolated_proj.id,
                role_id=roles[RoleCode.FIELD_ENGINEER.value],
                contractor_id=contractor.id,
                is_active=True,
            ),
        ]
    )
    db_session.commit()

    plat_headers = _auth_headers(api_client, email=plat_admin.email)
    pa_headers = _auth_headers(api_client, email=pa_user.email)
    fe_headers = _auth_headers(api_client, email=fe_user.email)
    plain_headers = _auth_headers(api_client, email=plain_user.email)

    # 1. Non-platform users (ordinary user, PA, FE) are rejected on self-assigned creation
    for denied_headers in (plain_headers, pa_headers, fe_headers):
        denied_res = api_client.post(
            "/api/v1/platform-admin/projects",
            headers=denied_headers,
            json={
                "name": f"Denied Self {tag}",
                "assign_creator_as_project_admin": True,
            },
        )
        assert denied_res.status_code == 403

    # 2. Mutual exclusion: cannot combine self-assignment with alternative target or invitation
    for invalid_payload in (
        {
            "name": f"Conflict User {tag}",
            "assign_creator_as_project_admin": True,
            "initial_admin_user_id": str(pa_user.id),
        },
        {
            "name": f"Conflict Email {tag}",
            "assign_creator_as_project_admin": True,
            "initial_admin_email": pa_user.email,
        },
        {
            "name": f"Conflict Invite {tag}",
            "assign_creator_as_project_admin": True,
            "initial_admin_email": f"invite-{tag}@example.com",
            "send_invitation": True,
        },
    ):
        bad_res = api_client.post(
            "/api/v1/platform-admin/projects",
            headers=plat_headers,
            json=invalid_payload,
        )
        assert bad_res.status_code == 422

    # 3. Omitting assign_creator_as_project_admin preserves legacy behavior (no creator membership)
    delegated_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": f"Delegated Corridor {tag}",
            "initial_admin_user_id": str(pa_user.id),
        },
    )
    assert delegated_res.status_code == 201
    delegated_body = delegated_res.json()
    delegated_id = delegated_body["project"]["project"]["id"]
    assert delegated_body["assignment_mode"] == "DIRECT_MEMBERSHIP"
    assert delegated_body["creator_assigned_as_project_admin"] is False
    assert (
        api_client.get(
            f"/api/v1/projects/{delegated_id}/work-zones", headers=plat_headers
        ).status_code
        == 403
    )

    # 4. Self-assignment creates project + active PROJECT_ADMINISTRATOR membership atomically
    self_proj_name = f"Self Bootstrapped Corridor {tag}"
    self_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": self_proj_name,
            "description": "Self-assigned initial project administrator",
            "assign_creator_as_project_admin": True,
        },
    )
    assert self_res.status_code == 201, self_res.text
    self_body = self_res.json()
    self_proj_id = self_body["project"]["project"]["id"]
    assert self_body["assignment_mode"] == "DIRECT_MEMBERSHIP"
    assert self_body["creator_assigned_as_project_admin"] is True
    assert self_body["project"]["project"]["active_admin_count"] == 1
    assert self_body["project"]["invitations"] == []
    assert self_body["project"]["project_admins"][0]["user_id"] == str(plat_admin.id)
    assert self_body["project"]["project_admins"][0]["user_email"] == plat_admin.email

    # 5. Global platform role remains single, UserProjectRole exists, and no invites issued
    plat_roles = db_session.scalars(
        select(UserPlatformRole).where(UserPlatformRole.user_id == plat_admin.id)
    ).all()
    assert len(plat_roles) == 1
    assert plat_roles[0].is_active is True

    proj_uuid = uuid.UUID(self_proj_id)
    memberships = db_session.scalars(
        select(UserProjectRole).where(
            UserProjectRole.user_id == plat_admin.id,
            UserProjectRole.project_id == proj_uuid,
        )
    ).all()
    assert len(memberships) == 1
    assert memberships[0].is_active is True
    assert memberships[0].role_id == roles[RoleCode.PROJECT_ADMINISTRATOR.value]
    assert memberships[0].assigned_by_user_id == plat_admin.id
    assert (
        db_session.scalar(
            select(ProjectInvitation).where(ProjectInvitation.project_id == proj_uuid)
        )
        is None
    )

    # 6. Creator accesses self-assigned project as PROJECT_ADMINISTRATOR only
    my_projects = api_client.get("/api/v1/projects", headers=plat_headers)
    assert my_projects.status_code == 200
    assert {item["id"] for item in my_projects.json()["items"]} == {self_proj_id}

    assert (
        api_client.patch(
            f"/api/v1/projects/{self_proj_id}",
            headers=plat_headers,
            json={"description": "Updated by self-assigned PA"},
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{self_proj_id}/work-zones", headers=plat_headers
        ).status_code
        == 200
    )
    # Still cannot perform QUALITY_INSPECTOR-only decisions (missing inspection:decide)
    fake_wp_id = uuid.uuid4()
    assert (
        api_client.post(
            f"/api/v1/projects/{self_proj_id}/work-packages/{fake_wp_id}/inspection-decision",
            headers=plat_headers,
            json={"decision": "ACCEPTED"},
        ).status_code
        == 403
    )
    # Still denied on unrelated project without membership
    assert (
        api_client.get(
            f"/api/v1/projects/{isolated_proj.id}/work-zones", headers=plat_headers
        ).status_code
        == 403
    )

    # 7. Audit records accurately reflect creator, role, and self-assignment metadata
    audit_rows = db_session.scalars(
        select(AuditEvent).where(AuditEvent.project_id == proj_uuid)
    ).all()
    by_action = {row.action: row for row in audit_rows}
    assert {"PROJECT_CREATED", "PROJECT_ADMIN_BOOTSTRAPPED"} <= by_action.keys()
    assert by_action["PROJECT_CREATED"].actor_user_id == plat_admin.id
    assert (
        by_action["PROJECT_CREATED"].actor_role_code
        == PlatformRoleCode.PLATFORM_ADMINISTRATOR.value
    )
    assert by_action["PROJECT_CREATED"].details_json["self_assigned"] is True
    assert by_action["PROJECT_ADMIN_BOOTSTRAPPED"].details_json["self_assigned"] is True
    assert by_action["PROJECT_ADMIN_BOOTSTRAPPED"].details_json["target_user_id"] == str(
        plat_admin.id
    )

    # 8. Transactional rollback check: failure during audit insert leaves zero orphan rows
    rollback_name = f"Rollback Self Assign {tag}"
    from app.repositories.audit_repository import AuditRepository

    def _boom(*args: object, **kwargs: object) -> object:
        raise RuntimeError("Simulated audit write failure")

    monkeypatch.setattr(AuditRepository, "create_event", _boom)
    with pytest.raises(RuntimeError, match="Simulated audit write failure"):
        api_client.post(
            "/api/v1/platform-admin/projects",
            headers=plat_headers,
            json={
                "name": rollback_name,
                "assign_creator_as_project_admin": True,
            },
        )
    monkeypatch.undo()
    db_session.expire_all()
    assert db_session.scalar(select(Project).where(Project.name == rollback_name)) is None


