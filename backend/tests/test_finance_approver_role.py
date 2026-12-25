"""Payment Phase 1 Increment 1 tests: FINANCE_APPROVER role, RBAC, governance, and audit."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.audit_sanitizer import (
    sanitize_audit_details_for_read,
    validate_audit_details,
)
from app.core.config import Settings
from app.core.permissions import (
    PROJECT_WIDE_ROLES,
    Permission,
    PlatformPermission,
    PlatformRoleCode,
    RoleCode,
    get_platform_role_permissions,
    get_role_permissions,
)
from app.core.security import hash_password, normalize_email
from app.db.locks import (
    LOCK_NAMESPACE_MEMBERSHIP,
    LOCK_NAMESPACE_PLATFORM_ADMIN,
    acquire_project_advisory_lock,
)
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole

TEST_PASSWORD = "FinanceApprover!12345"


@pytest.fixture(scope="module")
def inc1_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="inc1-finance-approver-test-secret-key-32",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=100,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=100,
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


@pytest.fixture
def api_client(
    db_session: Session,
    inc1_settings: Settings,
) -> Generator[TestClient]:
    app = create_app(inc1_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client


def _seed_user(
    session: Session,
    settings: Settings,
    *,
    email: str,
    name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def _grant_platform_admin(session: Session, user: User) -> UserPlatformRole:
    from app.models.platform_role import PlatformRole

    pr = session.scalar(
        select(PlatformRole).where(
            PlatformRole.code == PlatformRoleCode.PLATFORM_ADMINISTRATOR.value
        )
    )
    assert pr is not None
    row = UserPlatformRole(
        user_id=user.id,
        platform_role_id=pr.id,
        is_active=True,
    )
    session.add(row)
    session.flush()
    return row


def _seed_project(session: Session, *, name: str, creator: User, status: str = "ACTIVE") -> Project:
    proj = Project(name=name, description="Inc1 test project", status=status, created_by=creator.id)
    session.add(proj)
    session.flush()
    return proj


def _seed_membership(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
) -> UserProjectRole:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    upr = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=True,
    )
    session.add(upr)
    session.flush()
    return upr


def _seed_contractor(session: Session, *, name: str, project: Project) -> Contractor:
    c = Contractor(name=name, status="ACTIVE")
    session.add(c)
    session.flush()
    session.add(ProjectContractor(project_id=project.id, contractor_id=c.id, is_active=True))
    session.flush()
    return c


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_role_seed_and_check_constraint(db_session: Session) -> None:
    fa_role = db_session.scalar(select(Role).where(Role.code == "FINANCE_APPROVER"))
    assert fa_role is not None
    assert fa_role.name == "Finance Approver"
    assert fa_role.id == uuid.uuid5(uuid.NAMESPACE_DNS, "infrapulse.role.FINANCE_APPROVER")

    bad_role = Role(code="UNSUPPORTED_ROLE", name="Bad Role")
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(bad_role)
        db_session.flush()


def test_exact_six_role_permission_matrix_and_least_privilege() -> None:
    assert RoleCode.FINANCE_APPROVER in PROJECT_WIDE_ROLES

    payment_perms = {
        Permission.PAYMENT_READ,
        Permission.PAYMENT_MANAGE,
        Permission.PAYMENT_EVALUATE,
        Permission.PAYMENT_REQUEST_AUTH,
        Permission.PAYMENT_AUTHORIZE,
        Permission.PAYMENT_CANCEL,
        Permission.PAYMENT_HOLD,
    }

    assert get_role_permissions(RoleCode.PROJECT_ADMINISTRATOR) == frozenset(
        {
            Permission.PROJECT_READ,
            Permission.PROJECT_MANAGE,
            Permission.MEMBERSHIP_READ,
            Permission.MEMBERSHIP_MANAGE,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_ZONE_MANAGE,
            Permission.WORK_PACKAGE_READ,
            Permission.WORK_PACKAGE_MANAGE,
            Permission.RESERVATION_READ,
            Permission.RESERVATION_MANAGE,
            Permission.EVIDENCE_READ,
            Permission.EVIDENCE_SUBMIT,
            Permission.INSPECTION_READ,
            Permission.AI_SCREENING_RUN,
            Permission.AUDIT_READ,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_MANAGE,
            Permission.PAYMENT_EVALUATE,
            Permission.PAYMENT_CANCEL,
            Permission.PAYMENT_HOLD,
        }
    )

    assert get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR) == frozenset(
        {
            Permission.PROJECT_READ,
            Permission.CONTRACTOR_READ,
            Permission.WORK_ZONE_READ,
            Permission.WORK_PACKAGE_READ,
            Permission.WORK_PACKAGE_MANAGE,
            Permission.RESERVATION_READ,
            Permission.RESERVATION_MANAGE,
            Permission.EVIDENCE_READ,
            Permission.EVIDENCE_SUBMIT,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_REQUEST_AUTH,
        }
    )
    assert Permission.PAYMENT_EVALUATE not in get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR)
    assert Permission.PAYMENT_HOLD not in get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR)
    assert Permission.PAYMENT_CANCEL not in get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR)

    assert get_role_permissions(RoleCode.FIELD_ENGINEER).isdisjoint(payment_perms)
    assert get_role_permissions(RoleCode.QUALITY_INSPECTOR).isdisjoint(payment_perms)

    assert get_role_permissions(RoleCode.FINANCE_APPROVER) == frozenset(
        {
            Permission.PROJECT_READ,
            Permission.PAYMENT_READ,
            Permission.PAYMENT_EVALUATE,
            Permission.PAYMENT_AUTHORIZE,
            Permission.PAYMENT_CANCEL,
            Permission.PAYMENT_HOLD,
        }
    )
    assert Permission.PAYMENT_MANAGE not in get_role_permissions(RoleCode.FINANCE_APPROVER)
    assert Permission.PAYMENT_REQUEST_AUTH not in get_role_permissions(RoleCode.FINANCE_APPROVER)

    # Platform Admin holds zero project payment operation permissions.
    platform_perms = get_platform_role_permissions(PlatformRoleCode.PLATFORM_ADMINISTRATOR)
    assert platform_perms == frozenset(PlatformPermission)
    assert {p.value for p in platform_perms}.isdisjoint({p.value for p in payment_perms})


def test_platform_admin_assign_list_revoke_reason_audit_and_locks(
    api_client: TestClient,
    db_session: Session,
    inc1_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    plat_a = _seed_user(db_session, inc1_settings, email=f"pa-a-{tag}@example.com", name="Plat A")
    _grant_platform_admin(db_session, plat_a)
    fa_user_1 = _seed_user(db_session, inc1_settings, email=f"fa-1-{tag}@example.com", name="FA 1")
    fa_user_2 = _seed_user(db_session, inc1_settings, email=f"fa-2-{tag}@example.com", name="FA 2")
    inactive_user = _seed_user(
        db_session,
        inc1_settings,
        email=f"inactive-{tag}@example.com",
        name="Inactive",
        is_active=False,
    )
    proj_a = _seed_project(db_session, name=f"Project A {tag}", creator=plat_a)
    proj_b = _seed_project(db_session, name=f"Project B {tag}", creator=plat_a)
    archived = _seed_project(
        db_session, name=f"Archived {tag}", creator=plat_a, status="ARCHIVED"
    )
    db_session.flush()

    headers_a = _login_headers(api_client, email=plat_a.email)
    url_a = f"/api/v1/platform-admin/projects/{proj_a.id}/finance-approvers"
    url_b = f"/api/v1/platform-admin/projects/{proj_b.id}/finance-approvers"

    # Blank / whitespace reasons -> 422
    assert (
        api_client.post(
            url_a, json={"user_id": str(fa_user_1.id), "reason": "   "}, headers=headers_a
        ).status_code
        == 422
    )
    # Unknown extra field -> 422
    assert (
        api_client.post(
            url_a,
            json={"user_id": str(fa_user_1.id), "reason": "Valid", "extra": True},
            headers=headers_a,
        ).status_code
        == 422
    )
    # Archived project -> 409
    assert (
        api_client.post(
            f"/api/v1/platform-admin/projects/{archived.id}/finance-approvers",
            json={"user_id": str(fa_user_1.id), "reason": "Should fail"},
            headers=headers_a,
        ).status_code
        == 409
    )
    # Non-existent user -> 404; inactive user -> 422
    assert (
        api_client.post(
            url_a, json={"user_id": str(uuid.uuid4()), "reason": "Missing user"}, headers=headers_a
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            url_a, json={"user_id": str(inactive_user.id), "reason": "Inactive"}, headers=headers_a
        ).status_code
        == 422
    )

    # Verify canonical lock order 1000 -> 1001 on assign
    observed_locks: list[tuple[int, uuid.UUID]] = []
    real_lock = acquire_project_advisory_lock

    def _spy_lock(session: Session, *, namespace: int, project_id: uuid.UUID) -> None:
        observed_locks.append((namespace, project_id))
        real_lock(session, namespace=namespace, project_id=project_id)

    req_id = f"req-assign-{tag}"
    with patch(
        "app.services.platform_admin_service.acquire_project_advisory_lock",
        side_effect=_spy_lock,
    ):
        res_assign = api_client.post(
            url_a,
            json={"user_id": str(fa_user_1.id), "reason": "Appointed primary finance reviewer."},
            headers={**headers_a, "X-Request-ID": req_id},
        )
    assert res_assign.status_code == 201, res_assign.text
    assert res_assign.json()["mutation_status"] == "ASSIGNED"
    assert [ns for ns, _ in observed_locks] == [
        LOCK_NAMESPACE_PLATFORM_ADMIN,
        LOCK_NAMESPACE_MEMBERSHIP,
    ]
    assert observed_locks[1][1] == proj_a.id

    # Duplicate active assignment -> 409
    assert (
        api_client.post(
            url_a,
            json={"user_id": str(fa_user_1.id), "reason": "Duplicate"},
            headers=headers_a,
        ).status_code
        == 409
    )

    # Multiple FINANCE_APPROVER accounts on same project (Q1.3) & multi-project service (Q1.2)
    res_assign_2 = api_client.post(
        url_a,
        json={"user_id": str(fa_user_2.id), "reason": "Backup finance reviewer."},
        headers=headers_a,
    )
    assert res_assign_2.status_code == 201, res_assign_2.text
    res_assign_b = api_client.post(
        url_b,
        json={"user_id": str(fa_user_1.id), "reason": "Assigned to Project B."},
        headers=headers_a,
    )
    assert res_assign_b.status_code == 201, res_assign_b.text

    listed_a = api_client.get(url_a, headers=headers_a)
    assert listed_a.status_code == 200
    assert listed_a.json()["active_count"] == 2
    assert listed_a.json()["total"] == 2

    # Check immutable FINANCE_APPROVER_ASSIGNED audit event
    assign_ev = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "FINANCE_APPROVER_ASSIGNED",
            AuditEvent.project_id == proj_a.id,
            AuditEvent.request_id == req_id,
        )
    )
    assert assign_ev is not None
    assert assign_ev.actor_user_id == plat_a.id
    assert assign_ev.actor_role_code == PlatformRoleCode.PLATFORM_ADMINISTRATOR.value
    assert assign_ev.occurred_at.tzinfo is not None
    assert assign_ev.occurred_at.utcoffset() == UTC.utcoffset(assign_ev.occurred_at)
    assert assign_ev.details_json["actor_user_id"] == str(plat_a.id)
    assert assign_ev.details_json["target_user_id"] == str(fa_user_1.id)
    assert assign_ev.details_json["project_id"] == str(proj_a.id)
    assert assign_ev.details_json["action"] == "FINANCE_APPROVER_ASSIGNED"
    assert assign_ev.details_json["reason"] == "Appointed primary finance reviewer."

    # Blank revoke reason -> 422
    assert (
        api_client.request(
            "DELETE",
            f"{url_a}/{fa_user_1.id}",
            json={"reason": "  "},
            headers=headers_a,
        ).status_code
        == 422
    )

    # Revoke with spy verifying lock order 1000 -> 1001 and audit event
    observed_locks.clear()
    revoke_req_id = f"req-revoke-{tag}"
    with patch(
        "app.services.platform_admin_service.acquire_project_advisory_lock",
        side_effect=_spy_lock,
    ):
        res_revoke = api_client.request(
            "DELETE",
            f"{url_a}/{fa_user_1.id}",
            json={"reason": "Rotated off Project A review."},
            headers={**headers_a, "X-Request-ID": revoke_req_id},
        )
    assert res_revoke.status_code == 200, res_revoke.text
    assert res_revoke.json()["mutation_status"] == "DEACTIVATED"
    assert res_revoke.json()["assignment"]["is_active"] is False
    assert [ns for ns, _ in observed_locks] == [
        LOCK_NAMESPACE_PLATFORM_ADMIN,
        LOCK_NAMESPACE_MEMBERSHIP,
    ]

    revoke_ev = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "FINANCE_APPROVER_REVOKED",
            AuditEvent.project_id == proj_a.id,
            AuditEvent.request_id == revoke_req_id,
        )
    )
    assert revoke_ev is not None
    assert revoke_ev.details_json["target_user_id"] == str(fa_user_1.id)
    assert revoke_ev.details_json["reason"] == "Rotated off Project A review."

    # Verify audit_events immutability under least-privilege runtime role
    with pytest.raises(ProgrammingError), db_session.begin_nested():
        db_session.execute(
            text("DELETE FROM public.audit_events WHERE id = :id"),
            {"id": assign_ev.id},
        )


def test_anti_self_and_bidirectional_platform_admin_separation(
    api_client: TestClient,
    db_session: Session,
    inc1_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    plat_a = _seed_user(db_session, inc1_settings, email=f"pa-a-{tag}@example.com", name="Plat A")
    plat_b = _seed_user(db_session, inc1_settings, email=f"pa-b-{tag}@example.com", name="Plat B")
    fa_user = _seed_user(db_session, inc1_settings, email=f"fa-{tag}@example.com", name="FA User")
    _grant_platform_admin(db_session, plat_a)
    _grant_platform_admin(db_session, plat_b)
    proj = _seed_project(db_session, name=f"Sep Proj {tag}", creator=plat_a)
    db_session.flush()

    headers_a = _login_headers(api_client, email=plat_a.email)
    url = f"/api/v1/platform-admin/projects/{proj.id}/finance-approvers"

    # Self-assign -> 403
    res_self = api_client.post(
        url, json={"user_id": str(plat_a.id), "reason": "Self assign"}, headers=headers_a
    )
    assert res_self.status_code == 403
    assert res_self.json()["error"]["code"] == "SELF_FINANCE_ROLE_MUTATION_DENIED"

    # Self-revoke -> 403
    res_self_rev = api_client.request(
        "DELETE", f"{url}/{plat_a.id}", json={"reason": "Self revoke"}, headers=headers_a
    )
    assert res_self_rev.status_code == 403
    assert res_self_rev.json()["error"]["code"] == "SELF_FINANCE_ROLE_MUTATION_DENIED"

    # Platform Admin A assigning different active Platform Admin B -> 409
    res_other_pa = api_client.post(
        url, json={"user_id": str(plat_b.id), "reason": "Cross PA assign"}, headers=headers_a
    )
    assert res_other_pa.status_code == 409
    assert res_other_pa.json()["error"]["code"] == "PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE"

    # Assign eligible non-admin user as FINANCE_APPROVER -> 201
    assert (
        api_client.post(
            url, json={"user_id": str(fa_user.id), "reason": "Eligible reviewer"}, headers=headers_a
        ).status_code
        == 201
    )

    # Reverse direction: granting PLATFORM_ADMINISTRATOR to active FINANCE_APPROVER -> 409
    res_grant = api_client.post(
        "/api/v1/platform-admin/platform-admins",
        json={"user_id": str(fa_user.id)},
        headers=headers_a,
    )
    assert res_grant.status_code == 409
    assert res_grant.json()["error"]["code"] == "FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN"

    # Check user summary exposes is_finance_approver flag cleanly
    users_res = api_client.get(
        f"/api/v1/platform-admin/users?search={fa_user.email}", headers=headers_a
    )
    assert users_res.status_code == 200
    matched = [u for u in users_res.json()["items"] if u["id"] == str(fa_user.id)]
    assert len(matched) == 1
    assert matched[0]["is_finance_approver"] is True


def test_project_admin_and_other_roles_blocked_and_least_privilege_isolation(
    api_client: TestClient,
    db_session: Session,
    inc1_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    plat = _seed_user(db_session, inc1_settings, email=f"plat-{tag}@example.com", name="Plat")
    _grant_platform_admin(db_session, plat)
    proj_a = _seed_project(db_session, name=f"Iso A {tag}", creator=plat)
    proj_b = _seed_project(db_session, name=f"Iso B {tag}", creator=plat)
    contractor = _seed_contractor(session=db_session, name=f"C-{tag}", project=proj_a)

    pa = _seed_user(db_session, inc1_settings, email=f"pa-{tag}@example.com", name="PA")
    cs = _seed_user(db_session, inc1_settings, email=f"cs-{tag}@example.com", name="CS")
    fe = _seed_user(db_session, inc1_settings, email=f"fe-{tag}@example.com", name="FE")
    qi = _seed_user(db_session, inc1_settings, email=f"qi-{tag}@example.com", name="QI")
    fa = _seed_user(db_session, inc1_settings, email=f"fa-{tag}@example.com", name="FA")
    extra = _seed_user(db_session, inc1_settings, email=f"ex-{tag}@example.com", name="Extra")

    _seed_membership(db_session, user=pa, project=proj_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _seed_membership(
        db_session,
        user=cs,
        project=proj_a,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    _seed_membership(
        db_session,
        user=fe,
        project=proj_a,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _seed_membership(db_session, user=qi, project=proj_a, role_code=RoleCode.QUALITY_INSPECTOR)
    db_session.flush()

    plat_headers = _login_headers(api_client, email=plat.email)
    pa_headers = _login_headers(api_client, email=pa.email)
    cs_headers = _login_headers(api_client, email=cs.email)
    fe_headers = _login_headers(api_client, email=fe.email)
    qi_headers = _login_headers(api_client, email=qi.email)

    fa_url_a = f"/api/v1/platform-admin/projects/{proj_a.id}/finance-approvers"

    # Conflicting active role on same project (QI) -> 409
    res_conflict = api_client.post(
        fa_url_a, json={"user_id": str(qi.id), "reason": "Conflict check"}, headers=plat_headers
    )
    assert res_conflict.status_code == 409
    assert res_conflict.json()["error"]["code"] == "ACTIVE_CONFLICTING_PROJECT_ROLE"

    # Platform Admin assigns FA on Project A only
    assert (
        api_client.post(
            fa_url_a, json={"user_id": str(fa.id), "reason": "Project A only"}, headers=plat_headers
        ).status_code
        == 201
    )
    fa_headers = _login_headers(api_client, email=fa.email)

    # All non-platform roles blocked from platform-admin finance-approver endpoints -> 403
    for hdrs in (pa_headers, cs_headers, fe_headers, qi_headers, fa_headers):
        assert api_client.get(fa_url_a, headers=hdrs).status_code == 403
        assert (
            api_client.post(
                fa_url_a, json={"user_id": str(extra.id), "reason": "Blocked"}, headers=hdrs
            ).status_code
            == 403
        )
        assert (
            api_client.request(
                "DELETE", f"{fa_url_a}/{fa.id}", json={"reason": "Blocked"}, headers=hdrs
            ).status_code
            == 403
        )

    # PA blocked from assigning/updating/revoking FINANCE_APPROVER via /memberships -> 403
    res_pa_assign = api_client.post(
        f"/api/v1/projects/{proj_a.id}/memberships",
        json={"user_id": str(extra.id), "role_code": "FINANCE_APPROVER"},
        headers=pa_headers,
    )
    assert res_pa_assign.status_code == 403
    assert res_pa_assign.json()["error"]["code"] == "FINANCE_APPROVER_ROLE_RESTRICTED"

    fa_membership = db_session.scalar(
        select(UserProjectRole).where(
            UserProjectRole.user_id == fa.id,
            UserProjectRole.project_id == proj_a.id,
        )
    )
    assert fa_membership is not None
    res_pa_del = api_client.delete(
        f"/api/v1/projects/{proj_a.id}/memberships/{fa_membership.id}", headers=pa_headers
    )
    assert res_pa_del.status_code == 403
    assert res_pa_del.json()["error"]["code"] == "FINANCE_APPROVER_ROLE_RESTRICTED"

    # FA least-privilege: direct reads of project-wide operational endpoints return 403
    for path in (
        f"/api/v1/projects/{proj_a.id}/work-packages",
        f"/api/v1/projects/{proj_a.id}/contractors",
        f"/api/v1/projects/{proj_a.id}/audit-events",
        f"/api/v1/projects/{proj_a.id}/memberships",
    ):
        assert api_client.get(path, headers=fa_headers).status_code == 403, path

    # Project isolation: FA has zero access on Project B -> 403/404
    res_proj_b = api_client.get(f"/api/v1/projects/{proj_b.id}", headers=fa_headers)
    assert res_proj_b.status_code in (403, 404)

    # FA can read its own authorized Project A metadata (restricted PROJECT_READ)
    res_proj_a = api_client.get(f"/api/v1/projects/{proj_a.id}", headers=fa_headers)
    assert res_proj_a.status_code == 200

    # Missing active membership on Project B -> 404
    assert (
        api_client.request(
            "DELETE",
            f"/api/v1/platform-admin/projects/{proj_b.id}/finance-approvers/{fa.id}",
            json={"reason": "Not assigned here"},
            headers=plat_headers,
        ).status_code
        == 404
    )


def test_audit_sanitizer_blocks_financial_keys() -> None:
    forbidden = (
        "account_number",
        "routing_number",
        "iban",
        "ifsc",
        "upi_id",
        "card_number",
        "cvv",
        "beneficiary_account",
        "bank_account",
    )
    for key in forbidden:
        with pytest.raises(ValueError, match=key):
            validate_audit_details({key: "redacted-test-value"})
        cleaned = sanitize_audit_details_for_read({key: "secret", "safe": "ok"})
        assert key not in cleaned
        assert cleaned["safe"] == "ok"
