"""Comprehensive Day 5 RBAC permission matrix, membership API, CLI, and concurrency tests."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
import pytest
from fastapi import Depends, Query
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app import cli
from app.api.v1.dependencies import (
    get_authorization_service,
    get_db_session,
    get_project_membership,
    require_contractor_scope,
    require_project_permission,
    require_project_roles,
)
from app.core.config import Settings
from app.core.permissions import (
    CONTRACTOR_SCOPED_ROLES,
    ROLE_PERMISSIONS,
    Permission,
    ProjectAuthContext,
    RoleCode,
    get_role_permissions,
    parse_role_code,
    role_has_permission,
    role_requires_contractor,
)
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.services.authorization_service import AuthorizationService
from app.services.membership_service import MembershipService


@pytest.fixture()
def rbac_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        JWT_SECRET_KEY="unit-test-only-jwt-secret-key-at-least-32-chars",
        JWT_ALGORITHM="HS256",
        JWT_ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
    )


@pytest.fixture()
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        outer_tx = conn.begin()
        try:
            yield conn
        finally:
            outer_tx.rollback()
            engine.dispose()


@pytest.fixture()
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def rbac_client(rbac_settings: Settings, db_session: Session) -> Generator[TestClient]:
    """FastAPI TestClient mounting production API + test-only RBAC dependency probe routes."""
    app = create_app(settings=rbac_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session

    @app.get("/_test/projects/{project_id}/membership-context")
    def _probe_membership(
        ctx: Annotated[ProjectAuthContext, Depends(get_project_membership)],
    ) -> dict[str, object]:
        return {
            "user_id": str(ctx.user_id),
            "project_id": str(ctx.project_id),
            "membership_id": str(ctx.membership_id),
            "role_code": ctx.role_code.value,
            "contractor_id": str(ctx.contractor_id) if ctx.contractor_id else None,
        }

    @app.post("/_test/projects/{project_id}/inspections/decide")
    def _probe_inspector_decision(
        ctx: Annotated[
            ProjectAuthContext,
            Depends(require_project_permission(Permission.INSPECTION_DECIDE)),
        ],
    ) -> dict[str, str]:
        return {"role_code": ctx.role_code.value, "status": "AUTHORIZED"}

    @app.get("/_test/projects/{project_id}/inspections/workflow")
    def _probe_inspector_role(
        ctx: Annotated[
            ProjectAuthContext,
            Depends(require_project_roles(RoleCode.QUALITY_INSPECTOR)),
        ],
    ) -> dict[str, str]:
        return {"role_code": ctx.role_code.value}

    @app.get("/_test/projects/{project_id}/contractor-resources")
    def _probe_contractor_resource(
        resource_project_id: Annotated[uuid.UUID, Query()],
        resource_contractor_id: Annotated[uuid.UUID, Query()],
        ctx: Annotated[
            ProjectAuthContext,
            Depends(require_contractor_scope(Permission.WORK_PACKAGE_READ)),
        ],
        authz: Annotated[AuthorizationService, Depends(get_authorization_service)],
    ) -> dict[str, str]:
        authz.enforce_contractor_scope(
            ctx,
            resource_project_id=resource_project_id,
            resource_contractor_id=resource_contractor_id,
        )
        return {
            "role_code": ctx.role_code.value,
            "contractor_id": str(ctx.contractor_id) if ctx.contractor_id else "",
        }

    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _create_user(
    session: Session,
    settings: Settings,
    *,
    email: str,
    display_name: str,
    password: str = "ValidPassphrase!2026",
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(password, settings),
        display_name=display_name,
        is_active=is_active,
        token_version=1,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _create_project(session: Session, *, name: str, creator: User) -> Project:
    project = Project(name=name, description="Day 5 RBAC test project", created_by=creator.id)
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _create_contractor(
    session: Session,
    *,
    name: str,
    status: str = "ACTIVE",
) -> Contractor:
    contractor = Contractor(name=name, status=status)
    session.add(contractor)
    session.commit()
    session.refresh(contractor)
    return contractor


def _assign_role(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
    is_active: bool = True,
    assigned_by: User | None = None,
) -> UserProjectRole:
    if contractor is not None:
        existing_link = session.scalar(
            select(ProjectContractor).where(
                ProjectContractor.project_id == project.id,
                ProjectContractor.contractor_id == contractor.id,
            )
        )
        if existing_link is None:
            session.add(
                ProjectContractor(
                    project_id=project.id,
                    contractor_id=contractor.id,
                    is_active=True,
                    added_by_user_id=assigned_by.id if assigned_by else None,
                )
            )
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    row = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=is_active,
        assigned_by_user_id=assigned_by.id if assigned_by else None,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _auth_header(
    client: TestClient,
    *,
    email: str,
    password: str = "ValidPassphrase!2026",
) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# Permission matrix unit tests
# ---------------------------------------------------------------------------


def test_permission_matrix_covers_exactly_four_roles_and_core_boundaries() -> None:
    assert set(ROLE_PERMISSIONS.keys()) == {
        RoleCode.PROJECT_ADMINISTRATOR,
        RoleCode.CONTRACTOR_SUPERVISOR,
        RoleCode.FIELD_ENGINEER,
        RoleCode.QUALITY_INSPECTOR,
    }
    assert frozenset(CONTRACTOR_SCOPED_ROLES) == frozenset(
        {
            RoleCode.CONTRACTOR_SUPERVISOR,
            RoleCode.FIELD_ENGINEER,
        }
    )

    # Only QUALITY_INSPECTOR holds inspection:decide
    for role in RoleCode:
        expected_decide = role == RoleCode.QUALITY_INSPECTOR
        assert role_has_permission(role, Permission.INSPECTION_DECIDE) is expected_decide

    # Only PROJECT_ADMINISTRATOR holds membership & project admin permissions
    for role in RoleCode:
        expected_admin = role == RoleCode.PROJECT_ADMINISTRATOR
        assert role_has_permission(role, Permission.MEMBERSHIP_READ) is expected_admin
        assert role_has_permission(role, Permission.MEMBERSHIP_MANAGE) is expected_admin
        assert role_has_permission(role, Permission.PROJECT_MANAGE) is expected_admin

    assert role_requires_contractor(RoleCode.CONTRACTOR_SUPERVISOR) is True
    assert role_requires_contractor(RoleCode.FIELD_ENGINEER) is True
    assert role_requires_contractor(RoleCode.PROJECT_ADMINISTRATOR) is False
    assert role_requires_contractor(RoleCode.QUALITY_INSPECTOR) is False
    assert Permission.WORK_PACKAGE_MANAGE in get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR)
    assert Permission.WORK_PACKAGE_MANAGE not in get_role_permissions(RoleCode.FIELD_ENGINEER)

    with pytest.raises(ValueError, match="Unsupported role code"):
        parse_role_code("GLOBAL_SUPERUSER")


# ---------------------------------------------------------------------------
# Authentication, project membership, and DB authority tests (Tests 1-6)
# ---------------------------------------------------------------------------


def test_unauthenticated_and_non_member_and_inactive_membership_denied(
    rbac_client: TestClient,
    db_session: Session,
    rbac_settings: Settings,
) -> None:
    creator = _create_user(
        db_session,
        rbac_settings,
        email="creator@infrapulse.example.com",
        display_name="Creator",
    )
    outsider = _create_user(
        db_session,
        rbac_settings,
        email="outsider@infrapulse.example.com",
        display_name="Outsider",
    )
    project = _create_project(db_session, name="North Quay", creator=creator)
    _assign_role(
        db_session,
        user=creator,
        project=project,
        role_code=RoleCode.QUALITY_INSPECTOR,
        is_active=False,
    )

    # 1. Unauthenticated request receives 401
    unauth = rbac_client.get(f"/api/v1/projects/{project.id}/memberships")
    assert unauth.status_code == 401
    assert unauth.headers.get("www-authenticate") == "Bearer"

    # 2. Authenticated user with no membership receives 403 (same for unknown project)
    outsider_headers = _auth_header(rbac_client, email=outsider.email)
    no_mem_resp = rbac_client.get(
        f"/api/v1/projects/{project.id}/memberships",
        headers=outsider_headers,
    )
    missing_proj_resp = rbac_client.get(
        f"/api/v1/projects/{uuid.uuid4()}/memberships",
        headers=outsider_headers,
    )
    assert no_mem_resp.status_code == 403
    assert missing_proj_resp.status_code == 403
    assert no_mem_resp.json()["error"]["code"] == missing_proj_resp.json()["error"]["code"]

    # 3. Inactive membership is denied
    inactive_headers = _auth_header(rbac_client, email=creator.email)
    inactive_resp = rbac_client.get(
        f"/_test/projects/{project.id}/membership-context",
        headers=inactive_headers,
    )
    assert inactive_resp.status_code == 403


def test_multi_project_roles_and_jwt_claims_cannot_override_database(
    rbac_client: TestClient,
    db_session: Session,
    rbac_settings: Settings,
) -> None:
    user = _create_user(
        db_session,
        rbac_settings,
        email="multi@infrapulse.example.com",
        display_name="Multi Project Operator",
    )
    p1 = _create_project(db_session, name="Project Alpha", creator=user)
    p2 = _create_project(db_session, name="Project Beta", creator=user)
    contractor = _create_contractor(db_session, name=f"Apex-{uuid.uuid4().hex[:6]}")

    # Active PROJECT_ADMINISTRATOR in P1, FIELD_ENGINEER in P2
    m1 = _assign_role(db_session, user=user, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    m2 = _assign_role(
        db_session,
        user=user,
        project=p2,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )

    # 4 & 5. Active project membership resolves to distinct roles per project
    headers = _auth_header(rbac_client, email=user.email)
    ctx_p1 = rbac_client.get(f"/_test/projects/{p1.id}/membership-context", headers=headers)
    ctx_p2 = rbac_client.get(f"/_test/projects/{p2.id}/membership-context", headers=headers)
    assert ctx_p1.status_code == 200
    assert ctx_p1.json()["role_code"] == "PROJECT_ADMINISTRATOR"
    assert ctx_p1.json()["membership_id"] == str(m1.id)
    assert ctx_p2.status_code == 200
    assert ctx_p2.json()["role_code"] == "FIELD_ENGINEER"
    assert ctx_p2.json()["contractor_id"] == str(contractor.id)
    assert ctx_p2.json()["membership_id"] == str(m2.id)

    # 6. JWT carrying extra spoofed role claims cannot elevate P2 permissions
    now = datetime.now(UTC)
    forged_payload = {
        "sub": str(user.id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
        "type": "access",
        "ver": user.token_version,
        "role": "PROJECT_ADMINISTRATOR",
        "roles": ["PROJECT_ADMINISTRATOR", "QUALITY_INSPECTOR"],
    }
    forged_token = jwt.encode(
        forged_payload,
        rbac_settings.JWT_SECRET_KEY,
        algorithm=rbac_settings.JWT_ALGORITHM,
    )
    forged_headers = {"Authorization": f"Bearer {forged_token}"}
    assert rbac_client.get(
        f"/api/v1/projects/{p2.id}/memberships",
        headers=forged_headers,
    ).status_code == 403
    assert rbac_client.post(
        f"/_test/projects/{p2.id}/inspections/decide",
        headers=forged_headers,
    ).status_code == 403


# ---------------------------------------------------------------------------
# Project Administrator membership CRUD & invariant tests (Tests 7-13, 28-33)
# ---------------------------------------------------------------------------


def test_admin_membership_lifecycle_and_audit_trail(
    rbac_client: TestClient,
    db_session: Session,
    rbac_settings: Settings,
) -> None:
    admin = _create_user(
        db_session,
        rbac_settings,
        email="admin@infrapulse.example.com",
        display_name="Primary Admin",
    )
    target = _create_user(
        db_session,
        rbac_settings,
        email="worker@infrapulse.example.com",
        display_name="Target Worker",
    )
    project = _create_project(db_session, name="North Quay Renewal", creator=admin)
    c1 = _create_contractor(db_session, name=f"CivilWorks-{uuid.uuid4().hex[:6]}")
    c2 = _create_contractor(db_session, name=f"CableCorp-{uuid.uuid4().hex[:6]}")
    inactive_c = _create_contractor(
        db_session,
        name=f"DormantCorp-{uuid.uuid4().hex[:6]}",
        status="INACTIVE",
    )
    admin_membership = _assign_role(
        db_session,
        user=admin,
        project=project,
        role_code=RoleCode.PROJECT_ADMINISTRATOR,
        assigned_by=admin,
    )
    db_session.add_all(
        [
            ProjectContractor(project_id=project.id, contractor_id=c1.id, is_active=True),
            ProjectContractor(project_id=project.id, contractor_id=c2.id, is_active=True),
        ]
    )
    db_session.commit()
    headers = _auth_header(rbac_client, email=admin.email)

    # 7. List memberships + assignable lookups
    list_resp = rbac_client.get(f"/api/v1/projects/{project.id}/memberships", headers=headers)
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1
    assert list_resp.json()["items"][0]["role_code"] == "PROJECT_ADMINISTRATOR"

    assert (
        rbac_client.get(
            f"/api/v1/projects/{project.id}/memberships/assignable-users",
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        rbac_client.get(
            f"/api/v1/projects/{project.id}/memberships/assignable-contractors",
            headers=headers,
        ).status_code
        == 200
    )

    # 28 & 29. Reject invalid role code, missing/unneeded/inactive contractor
    assert (
        rbac_client.post(
            f"/api/v1/projects/{project.id}/memberships",
            headers=headers,
            json={"user_id": str(target.id), "role_code": "SUPER_ADMIN"},
        ).status_code
        == 422
    )
    assert (
        rbac_client.post(
            f"/api/v1/projects/{project.id}/memberships",
            headers=headers,
            json={"user_id": str(target.id), "role_code": "CONTRACTOR_SUPERVISOR"},
        ).status_code
        == 422
    )
    assert (
        rbac_client.post(
            f"/api/v1/projects/{project.id}/memberships",
            headers=headers,
            json={
                "user_id": str(target.id),
                "role_code": "CONTRACTOR_SUPERVISOR",
                "contractor_id": str(inactive_c.id),
            },
        ).status_code
        == 422
    )
    assert (
        rbac_client.post(
            f"/api/v1/projects/{project.id}/memberships",
            headers=headers,
            json={
                "user_id": str(target.id),
                "role_code": "QUALITY_INSPECTOR",
                "contractor_id": str(c1.id),
            },
        ).status_code
        == 422
    )

    # 8. Assign valid FIELD_ENGINEER membership
    assign_resp = rbac_client.post(
        f"/api/v1/projects/{project.id}/memberships",
        headers=headers,
        json={
            "email": target.email,
            "role_code": "FIELD_ENGINEER",
            "contractor_id": str(c1.id),
        },
    )
    assert assign_resp.status_code == 201
    created = assign_resp.json()
    membership_id = created["id"]
    assert created["role_code"] == "FIELD_ENGINEER"
    assert created["contractor_id"] == str(c1.id)
    assert created["is_active"] is True

    # 30. Duplicate active membership rejected with 409
    dup_resp = rbac_client.post(
        f"/api/v1/projects/{project.id}/memberships",
        headers=headers,
        json={
            "user_id": str(target.id),
            "role_code": "FIELD_ENGINEER",
            "contractor_id": str(c1.id),
        },
    )
    assert dup_resp.status_code == 409

    # 9. Change contractor and change role
    patch_contractor_resp = rbac_client.patch(
        f"/api/v1/projects/{project.id}/memberships/{membership_id}",
        headers=headers,
        json={"contractor_id": str(c2.id)},
    )
    assert patch_contractor_resp.status_code == 200
    assert patch_contractor_resp.json()["contractor_id"] == str(c2.id)

    patch_role_resp = rbac_client.patch(
        f"/api/v1/projects/{project.id}/memberships/{membership_id}",
        headers=headers,
        json={"role_code": "CONTRACTOR_SUPERVISOR"},
    )
    assert patch_role_resp.status_code == 200
    assert patch_role_resp.json()["role_code"] == "CONTRACTOR_SUPERVISOR"
    assert patch_role_resp.json()["contractor_id"] == str(c2.id)

    # 10. Soft-deactivate via DELETE
    del_resp = rbac_client.delete(
        f"/api/v1/projects/{project.id}/memberships/{membership_id}",
        headers=headers,
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["is_active"] is False
    assert del_resp.json()["deactivated_at"] is not None

    # Inactive membership immediately loses project access without token re-issue
    worker_headers = _auth_header(rbac_client, email=target.email)
    assert (
        rbac_client.get(
            f"/_test/projects/{project.id}/membership-context",
            headers=worker_headers,
        ).status_code
        == 403
    )

    # 11 & 31. Reactivate via POST reuses existing row instead of duplicating
    reactivate_resp = rbac_client.post(
        f"/api/v1/projects/{project.id}/memberships",
        headers=headers,
        json={
            "user_id": str(target.id),
            "role_code": "CONTRACTOR_SUPERVISOR",
            "contractor_id": str(c1.id),
        },
    )
    assert reactivate_resp.status_code == 200
    assert reactivate_resp.json()["id"] == membership_id
    assert reactivate_resp.json()["is_active"] is True
    assert reactivate_resp.json()["contractor_id"] == str(c1.id)

    # 13. Sole active admin cannot self-deactivate or downgrade role
    last_admin_del = rbac_client.delete(
        f"/api/v1/projects/{project.id}/memberships/{admin_membership.id}",
        headers=headers,
    )
    assert last_admin_del.status_code == 409
    assert last_admin_del.json()["error"]["code"] == "LAST_PROJECT_ADMIN_REQUIRED"

    last_admin_downgrade = rbac_client.patch(
        f"/api/v1/projects/{project.id}/memberships/{admin_membership.id}",
        headers=headers,
        json={"role_code": "QUALITY_INSPECTOR"},
    )
    assert last_admin_downgrade.status_code == 409
    assert last_admin_downgrade.json()["error"]["code"] == "LAST_PROJECT_ADMIN_REQUIRED"

    # 32. Verify append-only audit events recorded with zero sensitive data
    actions = list(
        db_session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.project_id == project.id)
            .order_by(AuditEvent.occurred_at.asc())
        )
    )
    assert "PROJECT_MEMBERSHIP_ASSIGNED" in actions
    assert "PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED" in actions
    assert "PROJECT_MEMBERSHIP_ROLE_CHANGED" in actions
    assert "PROJECT_MEMBERSHIP_DEACTIVATED" in actions
    assert "PROJECT_MEMBERSHIP_REACTIVATED" in actions


# ---------------------------------------------------------------------------
# Role boundary & contractor scope tests (Tests 12, 15-27, 33)
# ---------------------------------------------------------------------------


def test_contractor_supervisor_field_engineer_and_quality_inspector_boundaries(
    rbac_client: TestClient,
    db_session: Session,
    rbac_settings: Settings,
) -> None:
    admin = _create_user(
        db_session,
        rbac_settings,
        email="pa@infrapulse.example.com",
        display_name="PA",
    )
    sup = _create_user(
        db_session,
        rbac_settings,
        email="cs@infrapulse.example.com",
        display_name="Supervisor",
    )
    eng = _create_user(
        db_session,
        rbac_settings,
        email="fe@infrapulse.example.com",
        display_name="Engineer",
    )
    insp = _create_user(
        db_session,
        rbac_settings,
        email="qi@infrapulse.example.com",
        display_name="Inspector",
    )

    p1 = _create_project(db_session, name="Project One", creator=admin)
    p2 = _create_project(db_session, name="Project Two", creator=admin)
    c_own = _create_contractor(db_session, name=f"Own-{uuid.uuid4().hex[:6]}")
    c_other = _create_contractor(db_session, name=f"Other-{uuid.uuid4().hex[:6]}")

    _assign_role(db_session, user=admin, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    m_sup = _assign_role(
        db_session,
        user=sup,
        project=p1,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c_own,
    )
    m_eng = _assign_role(
        db_session,
        user=eng,
        project=p1,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c_own,
    )
    _assign_role(db_session, user=insp, project=p1, role_code=RoleCode.QUALITY_INSPECTOR)

    pa_headers = _auth_header(rbac_client, email=admin.email)
    sup_headers = _auth_header(rbac_client, email=sup.email)
    eng_headers = _auth_header(rbac_client, email=eng.email)
    qi_headers = _auth_header(rbac_client, email=insp.email)

    audit_count_before = len(list(db_session.scalars(select(AuditEvent.id))))

    # 12, 17, 23, 26. Non-admins cannot administer memberships
    for non_admin_headers in (sup_headers, eng_headers, qi_headers):
        assert (
            rbac_client.get(
                f"/api/v1/projects/{p1.id}/memberships",
                headers=non_admin_headers,
            ).status_code
            == 403
        )
        assert (
            rbac_client.post(
                f"/api/v1/projects/{p1.id}/memberships",
                headers=non_admin_headers,
                json={"user_id": str(admin.id), "role_code": "QUALITY_INSPECTOR"},
            ).status_code
            == 403
        )
        assert (
            rbac_client.patch(
                f"/api/v1/projects/{p1.id}/memberships/{m_eng.id}",
                headers=non_admin_headers,
                json={"role_code": "PROJECT_ADMINISTRATOR"},
            ).status_code
            == 403
        )
        assert (
            rbac_client.delete(
                f"/api/v1/projects/{p1.id}/memberships/{m_sup.id}",
                headers=non_admin_headers,
            ).status_code
            == 403
        )

    # 21. Field engineer cannot escalate their own role
    assert (
        rbac_client.patch(
            f"/api/v1/projects/{p1.id}/memberships/{m_eng.id}",
            headers=eng_headers,
            json={"role_code": "PROJECT_ADMINISTRATOR"},
        ).status_code
        == 403
    )

    # 33. Failed authorizations write zero extra audit mutations
    audit_count_after = len(list(db_session.scalars(select(AuditEvent.id))))
    assert audit_count_after == audit_count_before

    # 15 & 19. Supervisor and Field Engineer resolve to their contractor in P1
    sup_own = rbac_client.get(
        f"/_test/projects/{p1.id}/contractor-resources",
        params={"resource_project_id": str(p1.id), "resource_contractor_id": str(c_own.id)},
        headers=sup_headers,
    )
    assert sup_own.status_code == 200
    assert sup_own.json()["contractor_id"] == str(c_own.id)

    eng_own = rbac_client.get(
        f"/_test/projects/{p1.id}/contractor-resources",
        params={"resource_project_id": str(p1.id), "resource_contractor_id": str(c_own.id)},
        headers=eng_headers,
    )
    assert eng_own.status_code == 200
    assert eng_own.json()["contractor_id"] == str(c_own.id)

    # 16 & 20. Cross-contractor access rejected with 403
    for scoped_headers in (sup_headers, eng_headers):
        cross_contractor = rbac_client.get(
            f"/_test/projects/{p1.id}/contractor-resources",
            params={
                "resource_project_id": str(p1.id),
                "resource_contractor_id": str(c_other.id),
            },
            headers=scoped_headers,
        )
        assert cross_contractor.status_code == 403

    # 18, 27 & 29. Cross-project access (even with matching contractor_id) rejected
    for role_headers in (sup_headers, eng_headers, qi_headers):
        assert (
            rbac_client.get(
                f"/_test/projects/{p2.id}/membership-context",
                headers=role_headers,
            ).status_code
            == 403
        )
        assert (
            rbac_client.get(
                f"/_test/projects/{p1.id}/contractor-resources",
                params={
                    "resource_project_id": str(p2.id),
                    "resource_contractor_id": str(c_own.id),
                },
                headers=role_headers,
            ).status_code
            == 404
        )

    # 22, 24, 25. Only QUALITY_INSPECTOR can pass inspection decision & inspector role guards
    assert (
        rbac_client.get(
            f"/_test/projects/{p1.id}/inspections/workflow",
            headers=qi_headers,
        ).status_code
        == 200
    )
    assert (
        rbac_client.post(
            f"/_test/projects/{p1.id}/inspections/decide",
            headers=qi_headers,
        ).status_code
        == 200
    )
    for non_qi_headers in (pa_headers, sup_headers, eng_headers):
        assert (
            rbac_client.post(
                f"/_test/projects/{p1.id}/inspections/decide",
                headers=non_qi_headers,
            ).status_code
            == 403
        )


# ---------------------------------------------------------------------------
# Concurrent last-admin preservation test (Test 14)
# ---------------------------------------------------------------------------


def test_concurrent_admin_deactivations_preserve_at_least_one_active_admin(
    rbac_settings: Settings,
) -> None:
    """Two independent PostgreSQL sessions racing to remove two admins keep >= 1 admin."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []

    try:
        with SessionLocal() as seed_session:
            admin1 = User(
                email=f"race-pa1-{tag}@infrapulse.example.com",
                password_hash=hash_password("ValidPassphrase!2026", rbac_settings),
                display_name="Race Admin 1",
                is_active=True,
                token_version=1,
            )
            admin2 = User(
                email=f"race-pa2-{tag}@infrapulse.example.com",
                password_hash=hash_password("ValidPassphrase!2026", rbac_settings),
                display_name="Race Admin 2",
                is_active=True,
                token_version=1,
            )
            seed_session.add_all([admin1, admin2])
            seed_session.flush()
            created_user_ids = [admin1.id, admin2.id]

            project = Project(
                name=f"Concurrent Lock Test {tag}",
                description="Concurrency verification",
                created_by=admin1.id,
            )
            seed_session.add(project)
            seed_session.flush()
            created_project_id = project.id

            pa_role = seed_session.scalar(
                select(Role).where(Role.code == RoleCode.PROJECT_ADMINISTRATOR.value)
            )
            assert pa_role is not None
            m1 = UserProjectRole(
                user_id=admin1.id,
                project_id=project.id,
                role_id=pa_role.id,
                is_active=True,
            )
            m2 = UserProjectRole(
                user_id=admin2.id,
                project_id=project.id,
                role_id=pa_role.id,
                is_active=True,
            )
            seed_session.add_all([m1, m2])
            seed_session.commit()
            m1_id, m2_id = m1.id, m2.id
            u1_id, u2_id = admin1.id, admin2.id

        barrier = threading.Barrier(2)

        def _worker(actor_uid: uuid.UUID, target_mid: uuid.UUID) -> str:
            svc = MembershipService()
            authz = AuthorizationService()
            with SessionLocal() as worker_session:
                actor = worker_session.get(User, actor_uid)
                assert actor is not None
                actor_auth = authz.resolve_project_context(
                    worker_session,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.MEMBERSHIP_MANAGE,
                )
                barrier.wait(timeout=5)
                try:
                    # Each admin concurrently races to step down from PROJECT_ADMINISTRATOR
                    # to QUALITY_INSPECTOR; advisory lock + count_active_admins must allow
                    # strictly one transition and reject the second as LAST_PROJECT_ADMIN_REQUIRED.
                    from app.schemas.membership import MembershipUpdateRequest

                    svc.update_membership(
                        worker_session,
                        project_id=created_project_id,  # type: ignore[arg-type]
                        membership_id=target_mid,
                        payload=MembershipUpdateRequest(role_code=RoleCode.QUALITY_INSPECTOR),
                        actor_auth=actor_auth,
                    )
                    return "OK"
                except Exception as exc:
                    worker_session.rollback()
                    return getattr(exc, "code", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker, u1_id, m1_id)
            f2 = pool.submit(_worker, u2_id, m2_id)
            results = sorted([f1.result(timeout=10), f2.result(timeout=10)])

        assert results == ["LAST_PROJECT_ADMIN_REQUIRED", "OK"]

        with SessionLocal() as verify_session:
            pa_role = verify_session.scalar(
                select(Role).where(Role.code == RoleCode.PROJECT_ADMINISTRATOR.value)
            )
            assert pa_role is not None
            remaining = verify_session.scalars(
                select(UserProjectRole).where(
                    UserProjectRole.project_id == created_project_id,
                    UserProjectRole.role_id == pa_role.id,
                    UserProjectRole.is_active.is_(True),
                )
            ).all()
            assert len(remaining) == 1
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.info["allow_test_audit_cleanup"] = True
                cleanup_session.execute(
                    text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'")
                )
                cleanup_session.execute(
                    delete(AuditEvent).where(AuditEvent.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(Project).where(Project.id == created_project_id)
                )
            if created_user_ids:
                cleanup_session.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup_session.commit()
        engine.dispose()


# ---------------------------------------------------------------------------
# Bootstrap CLI tests (assign-project-role)
# ---------------------------------------------------------------------------


def test_cli_assign_project_role_bootstraps_first_admin_and_audits(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
    rbac_settings: Settings,
) -> None:
    admin = _create_user(
        db_session,
        rbac_settings,
        email="bootstrap-admin@infrapulse.example.com",
        display_name="Bootstrap Admin",
    )
    project = _create_project(db_session, name="Bootstrap Harbour", creator=admin)

    class _NoCloseSessionFactory:
        def __call__(self) -> _NoCloseSessionFactory:
            return self

        def __enter__(self) -> Session:
            return db_session

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr(cli, "get_session_factory", _NoCloseSessionFactory)

    exit_code = cli.main(
        [
            "assign-project-role",
            "--project-id",
            str(project.id),
            "--email",
            admin.email,
            "--role",
            "PROJECT_ADMINISTRATOR",
        ]
    )
    assert exit_code == 0

    audit_row = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.project_id == project.id,
            AuditEvent.action == "PROJECT_ADMIN_BOOTSTRAPPED",
        )
    )
    assert audit_row is not None
    assert audit_row.details_json.get("via_cli") is True

    # Invalid project UUID or nonexistent user returns non-zero cleanly
    bad_project = cli.main(
        [
            "assign-project-role",
            "--project-id",
            "not-a-uuid",
            "--email",
            admin.email,
            "--role",
            "PROJECT_ADMINISTRATOR",
        ]
    )
    assert bad_project == 1

    missing_user = cli.main(
        [
            "assign-project-role",
            "--project-id",
            str(project.id),
            "--email",
            "missing@infrapulse.example.com",
            "--role",
            "PROJECT_ADMINISTRATOR",
        ]
    )
    assert missing_user == 1
