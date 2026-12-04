"""Comprehensive Day 6 project, contractor association, CLI bootstrap, and isolation tests."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app import cli
from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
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
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository


@pytest.fixture()
def day6_settings() -> Settings:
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
def api_client(day6_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=day6_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_user(
    session: Session,
    settings: Settings,
    *,
    email: str,
    display_name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password("ValidPassphrase!2026", settings),
        display_name=display_name,
        is_active=is_active,
        token_version=1,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _seed_project(session: Session, *, name: str, creator: User) -> Project:
    project = Project(name=name, description="Initial description", created_by=creator.id)
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _seed_contractor(
    session: Session,
    *,
    name: str,
    status: str = "ACTIVE",
) -> Contractor:
    contractor = Contractor(
        name=name,
        status=status,
        contact_name="Site Ops",
        contact_email="ops@contractor.example.com",
    )
    session.add(contractor)
    session.commit()
    session.refresh(contractor)
    return contractor


def _link_contractor(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    is_active: bool = True,
) -> ProjectContractor:
    assoc = ProjectContractor(
        project_id=project.id,
        contractor_id=contractor.id,
        is_active=is_active,
    )
    session.add(assoc)
    session.commit()
    session.refresh(assoc)
    return assoc


def _seed_membership(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
    is_active: bool = True,
) -> UserProjectRole:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    row = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=is_active,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _auth_header(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# Project management & CLI bootstrap tests (Tests 1-11, 33-34)
# ---------------------------------------------------------------------------


def test_project_list_detail_isolation_update_and_archive(
    api_client: TestClient,
    db_session: Session,
    day6_settings: Settings,
) -> None:
    admin = _seed_user(
        db_session,
        day6_settings,
        email="pa@infrapulse.example.com",
        display_name="Primary PA",
    )
    inspector = _seed_user(
        db_session,
        day6_settings,
        email="qi@infrapulse.example.com",
        display_name="Inspector",
    )
    outsider = _seed_user(
        db_session,
        day6_settings,
        email="outsider@infrapulse.example.com",
        display_name="Outsider",
    )

    p1 = _seed_project(db_session, name="North Quay Utility Renewal", creator=admin)
    p2 = _seed_project(db_session, name="Harbour Bypass", creator=admin)
    p3 = _seed_project(db_session, name="Inactive Link Project", creator=admin)

    _seed_membership(db_session, user=admin, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _seed_membership(db_session, user=inspector, project=p1, role_code=RoleCode.QUALITY_INSPECTOR)
    # Inactive membership on p3 must not expose p3
    _seed_membership(
        db_session,
        user=admin,
        project=p3,
        role_code=RoleCode.PROJECT_ADMINISTRATOR,
        is_active=False,
    )

    # 1. Unauthenticated project list returns 401
    assert api_client.get("/api/v1/projects").status_code == 401

    # 2. User sees only active-membership projects
    pa_headers = _auth_header(api_client, email=admin.email)
    list_resp = api_client.get("/api/v1/projects", headers=pa_headers)
    assert list_resp.status_code == 200
    assert [item["id"] for item in list_resp.json()["items"]] == [str(p1.id)]

    # 3 & 4. Non-member cannot read project details or probe external project UUIDs
    outsider_headers = _auth_header(api_client, email=outsider.email)
    r_existing = api_client.get(f"/api/v1/projects/{p1.id}", headers=outsider_headers)
    r_missing = api_client.get(f"/api/v1/projects/{uuid.uuid4()}", headers=outsider_headers)
    assert r_existing.status_code == 403
    assert r_missing.status_code == 403
    assert r_existing.json()["error"]["code"] == r_missing.json()["error"]["code"]
    assert api_client.get(f"/api/v1/projects/{p2.id}", headers=pa_headers).status_code == 403

    # 6. Non-admin cannot update or archive project
    qi_headers = _auth_header(api_client, email=inspector.email)
    assert (
        api_client.patch(
            f"/api/v1/projects/{p1.id}",
            headers=qi_headers,
            json={"name": "Hijacked Name"},
        ).status_code
        == 403
    )
    assert (
        api_client.post(f"/api/v1/projects/{p1.id}/archive", headers=qi_headers).status_code
        == 403
    )

    # 11. Duplicate project name (case-insensitive) rejected with 409
    dup_resp = api_client.patch(
        f"/api/v1/projects/{p1.id}",
        headers=pa_headers,
        json={"name": "harbour bypass"},
    )
    assert dup_resp.status_code == 409
    assert dup_resp.json()["error"]["code"] == "PROJECT_NAME_EXISTS"

    # 5. Project admin updates permitted metadata
    upd_resp = api_client.patch(
        f"/api/v1/projects/{p1.id}",
        headers=pa_headers,
        json={"name": "North Quay — Package NQ-04", "description": "Updated scope"},
    )
    assert upd_resp.status_code == 200
    assert upd_resp.json()["name"] == "North Quay — Package NQ-04"
    assert upd_resp.json()["description"] == "Updated scope"

    # 7. Project archive blocked when active work package exists, succeeds once terminal
    c1 = _seed_contractor(db_session, name=f"Civil-{uuid.uuid4().hex[:6]}")
    _link_contractor(db_session, project=p1, contractor=c1)

    zone_id = uuid.uuid4()
    wp_id = uuid.uuid4()
    act_id = db_session.execute(text("SELECT id FROM activity_types LIMIT 1")).scalar_one()
    now = datetime.now(UTC)
    db_session.execute(
        text(
            "INSERT INTO work_zones (id, project_id, name, status, geometry, created_by) "
            "VALUES (:id, :p, 'Zone 1', 'ACTIVE', "
            "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 4326)), :u)"
        ),
        {"id": zone_id, "p": p1.id, "u": admin.id},
    )
    db_session.add(
        WorkPackage(
            id=wp_id,
            project_id=p1.id,
            contractor_id=c1.id,
            work_zone_id=zone_id,
            activity_type_id=act_id,
            title="WP-NQ04-CUT-001",
            status="IN_PROGRESS",
            planned_start_at=now,
            planned_end_at=now + timedelta(hours=2),
            created_by=admin.id,
        )
    )
    db_session.commit()

    blocked_archive = api_client.post(f"/api/v1/projects/{p1.id}/archive", headers=pa_headers)
    assert blocked_archive.status_code == 409
    assert blocked_archive.json()["error"]["code"] == "PROJECT_HAS_ACTIVE_WORK"

    # Complete work package -> archive succeeds and preserves records read-only
    wp_row = db_session.get(WorkPackage, wp_id)
    assert wp_row is not None
    wp_row.status = "ACCEPTED"
    db_session.commit()

    archive_resp = api_client.post(f"/api/v1/projects/{p1.id}/archive", headers=pa_headers)
    assert archive_resp.status_code == 200
    assert archive_resp.json()["status"] == "ARCHIVED"

    # Historical read access remains available; further writes are rejected
    assert api_client.get(f"/api/v1/projects/{p1.id}", headers=qi_headers).status_code == 200
    assert (
        api_client.patch(
            f"/api/v1/projects/{p1.id}",
            headers=pa_headers,
            json={"description": "Post-archive edit"},
        ).status_code
        == 409
    )

    actions = list(
        db_session.scalars(select(AuditEvent.action).where(AuditEvent.project_id == p1.id))
    )
    assert "PROJECT_UPDATED" in actions
    assert "PROJECT_ARCHIVED" in actions


def test_create_project_cli_atomic_bootstrap_and_rollback(
    monkeypatch: pytest.MonkeyPatch,
    db_session: Session,
    day6_settings: Settings,
) -> None:
    admin = _seed_user(
        db_session,
        day6_settings,
        email="cli-pa@infrapulse.example.com",
        display_name="CLI Admin",
    )

    class _NoCloseFactory:
        def __call__(self) -> _NoCloseFactory:
            return self

        def __enter__(self) -> Session:
            return db_session

        def __exit__(self, *_args: object) -> None:
            return None

    monkeypatch.setattr(cli, "get_session_factory", _NoCloseFactory)

    # 8. Missing user fails cleanly without creating project
    assert (
        cli.main(
            [
                "create-project",
                "--name",
                "Failed Bootstrap Project",
                "--admin-email",
                "nonexistent@infrapulse.example.com",
            ]
        )
        == 1
    )
    assert (
        db_session.scalar(
            select(Project).where(Project.name == "Failed Bootstrap Project")
        )
        is None
    )

    # 9 & 33. Atomic creation writes Project + initial PA + both audit events
    ok = cli.main(
        [
            "create-project",
            "--name",
            "Chennai Utility Corridor",
            "--admin-email",
            admin.email,
            "--description",
            "Corridor phase 1",
        ]
    )
    assert ok == 0
    project = db_session.scalar(select(Project).where(Project.name == "Chennai Utility Corridor"))
    assert project is not None
    membership = db_session.scalar(
        select(UserProjectRole).where(
            UserProjectRole.project_id == project.id,
            UserProjectRole.user_id == admin.id,
            UserProjectRole.is_active.is_(True),
        )
    )
    assert membership is not None
    actions = list(
        db_session.scalars(
            select(AuditEvent.action).where(AuditEvent.project_id == project.id)
        )
    )
    assert "PROJECT_CREATED" in actions
    assert "PROJECT_ADMIN_BOOTSTRAPPED" in actions

    # 11. Duplicate project name fails cleanly
    assert (
        cli.main(
            [
                "create-project",
                "--name",
                "chennai utility corridor",
                "--admin-email",
                admin.email,
            ]
        )
        == 1
    )

    # 10. Simulate mid-transaction failure -> rolls back Project cleanly
    from app.services.project_service import ProjectService

    failing_audit = AuditRepository()

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Simulated audit persistence error")

    monkeypatch.setattr(failing_audit, "create_event", _boom)
    svc = ProjectService(audit_repo=failing_audit)
    with pytest.raises(RuntimeError, match="Simulated audit"):
        svc.create_project_cli(
            db_session,
            name="Atomic Rollback Test Project",
            description=None,
            admin_email=admin.email,
        )
    assert (
        db_session.scalar(
            select(Project).where(Project.name == "Atomic Rollback Test Project")
        )
        is None
    )


# ---------------------------------------------------------------------------
# Contractor associations, role isolation, and membership checks (Tests 12-38)
# ---------------------------------------------------------------------------


def test_contractor_roster_association_lifecycle_and_shared_profile_policy(
    api_client: TestClient,
    db_session: Session,
    day6_settings: Settings,
) -> None:
    pa = _seed_user(
        db_session, day6_settings, email="pa1@infrapulse.example.com", display_name="PA1"
    )
    sup = _seed_user(
        db_session, day6_settings, email="sup1@infrapulse.example.com", display_name="SUP1"
    )
    eng = _seed_user(
        db_session, day6_settings, email="eng1@infrapulse.example.com", display_name="ENG1"
    )
    qi = _seed_user(
        db_session, day6_settings, email="qi1@infrapulse.example.com", display_name="QI1"
    )

    p1 = _seed_project(db_session, name="Project North", creator=pa)
    p2 = _seed_project(db_session, name="Project South", creator=pa)

    c_shared = _seed_contractor(db_session, name=f"SharedCivil-{uuid.uuid4().hex[:6]}")
    c_other = _seed_contractor(db_session, name=f"OtherCivil-{uuid.uuid4().hex[:6]}")
    c_inactive = _seed_contractor(
        db_session,
        name=f"InactiveGlobal-{uuid.uuid4().hex[:6]}",
        status="INACTIVE",
    )

    # Link c_other in p1, link c_shared in p2 initially
    _link_contractor(db_session, project=p1, contractor=c_other)
    _link_contractor(db_session, project=p2, contractor=c_shared)

    _seed_membership(db_session, user=pa, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _seed_membership(db_session, user=pa, project=p2, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _seed_membership(
        db_session,
        user=sup,
        project=p1,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c_other,
    )
    _seed_membership(
        db_session,
        user=eng,
        project=p1,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c_other,
    )
    _seed_membership(db_session, user=qi, project=p1, role_code=RoleCode.QUALITY_INSPECTOR)

    pa_h = _auth_header(api_client, email=pa.email)
    sup_h = _auth_header(api_client, email=sup.email)
    eng_h = _auth_header(api_client, email=eng.email)
    qi_h = _auth_header(api_client, email=qi.email)

    # 16. Attach existing shared contractor c_shared to p1
    attach_resp = api_client.post(
        f"/api/v1/projects/{p1.id}/contractors",
        headers=pa_h,
        json={"contractor_id": str(c_shared.id)},
    )
    assert attach_resp.status_code == 201

    # 17. Duplicate active attachment rejected with 409
    assert (
        api_client.post(
            f"/api/v1/projects/{p1.id}/contractors",
            headers=pa_h,
            json={"contractor_id": str(c_shared.id)},
        ).status_code
        == 409
    )

    # 19 & 20. Nonexistent project rejected; globally INACTIVE contractor rejected
    assert (
        api_client.post(
            f"/api/v1/projects/{uuid.uuid4()}/contractors",
            headers=pa_h,
            json={"contractor_id": str(c_shared.id)},
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{p1.id}/contractors",
            headers=pa_h,
            json={"contractor_id": str(c_inactive.id)},
        ).status_code
        == 422
    )

    # 12, 13, 14, 15. Role-filtered contractor roster listing
    pa_roster = api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=pa_h)
    assert pa_roster.status_code == 200
    assert pa_roster.json()["total"] == 2

    qi_roster = api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=qi_h)
    assert qi_roster.status_code == 200
    assert qi_roster.json()["total"] == 2

    sup_roster = api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=sup_h)
    assert sup_roster.status_code == 200
    assert [r["contractor_id"] for r in sup_roster.json()["items"]] == [str(c_other.id)]

    eng_roster = api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=eng_h)
    assert eng_roster.status_code == 200
    assert [r["contractor_id"] for r in eng_roster.json()["items"]] == [str(c_other.id)]

    # 21 & 22. Atomic create-and-associate contractor & duplicate conflict
    new_name = f"MetroCable-{uuid.uuid4().hex[:6]}"
    create_resp = api_client.post(
        f"/api/v1/projects/{p1.id}/contractors/create-and-associate",
        headers=pa_h,
        json={"name": new_name, "contact_name": "Lead Ops"},
    )
    assert create_resp.status_code == 201
    new_contractor_id = create_resp.json()["contractor_id"]

    dup_create = api_client.post(
        f"/api/v1/projects/{p1.id}/contractors/create-and-associate",
        headers=pa_h,
        json={"name": new_name.lower()},
    )
    assert dup_create.status_code == 409
    assert dup_create.json()["error"]["code"] == "CONTRACTOR_NAME_CONFLICT"

    # 23. Shared contractor profile locked across projects; exclusive profile editable
    shared_edit = api_client.patch(
        f"/api/v1/projects/{p1.id}/contractors/{c_shared.id}/profile",
        headers=pa_h,
        json={"contact_name": "Unauthorized Global Overwrite"},
    )
    assert shared_edit.status_code == 409
    assert shared_edit.json()["error"]["code"] == "SHARED_CONTRACTOR_PROFILE_LOCKED"

    excl_edit = api_client.patch(
        f"/api/v1/projects/{p1.id}/contractors/{new_contractor_id}/profile",
        headers=pa_h,
        json={"contact_phone": "+44-20-7946-0100"},
    )
    assert excl_edit.status_code == 200
    assert excl_edit.json()["contact_phone"] == "+44-20-7946-0100"

    # 18, 25, 26, 32. Deactivating association blocks contractor user immediately & keeps records
    del_link = api_client.delete(
        f"/api/v1/projects/{p1.id}/contractors/{c_other.id}",
        headers=pa_h,
    )
    assert del_link.status_code == 200
    assert del_link.json()["is_active"] is False

    # Immediate revocation on next request for sup and eng bound to c_other
    assert (
        api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=sup_h).status_code
        == 403
    )
    assert (
        api_client.get(f"/api/v1/projects/{p1.id}", headers=eng_h).status_code == 403
    )

    # Global contractor master still ACTIVE & historical membership still preserved
    assert db_session.get(Contractor, c_other.id) is not None
    assert db_session.get(Contractor, c_other.id).status == "ACTIVE"  # type: ignore[union-attr]

    # Reactivate preserves original association row & restores access
    reactivate_link = api_client.post(
        f"/api/v1/projects/{p1.id}/contractors",
        headers=pa_h,
        json={"contractor_id": str(c_other.id)},
    )
    assert reactivate_link.status_code == 200
    assert reactivate_link.json()["is_active"] is True
    assert (
        api_client.get(f"/api/v1/projects/{p1.id}/contractors", headers=sup_h).status_code
        == 200
    )

    # 35. Audit trail records association lifecycle
    actions = list(
        db_session.scalars(select(AuditEvent.action).where(AuditEvent.project_id == p1.id))
    )
    for expected in (
        "CONTRACTOR_CREATED",
        "PROJECT_CONTRACTOR_ADDED",
        "PROJECT_CONTRACTOR_DEACTIVATED",
        "PROJECT_CONTRACTOR_REACTIVATED",
        "CONTRACTOR_PROFILE_UPDATED",
    ):
        assert expected in actions


def test_membership_requires_active_project_contractor_and_single_active_role(
    api_client: TestClient,
    db_session: Session,
    day6_settings: Settings,
) -> None:
    pa = _seed_user(
        db_session, day6_settings, email="mpa@infrapulse.example.com", display_name="MPA"
    )
    worker = _seed_user(
        db_session, day6_settings, email="mw@infrapulse.example.com", display_name="Worker"
    )

    p1 = _seed_project(db_session, name="Project One", creator=pa)
    p2 = _seed_project(db_session, name="Project Two", creator=pa)
    _seed_membership(db_session, user=pa, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    c_p2_only = _seed_contractor(db_session, name=f"P2Only-{uuid.uuid4().hex[:6]}")
    _link_contractor(db_session, project=p2, contractor=c_p2_only, is_active=True)

    c_p1_inactive = _seed_contractor(db_session, name=f"P1Inactive-{uuid.uuid4().hex[:6]}")
    _link_contractor(db_session, project=p1, contractor=c_p1_inactive, is_active=False)

    c_p1_active = _seed_contractor(db_session, name=f"P1Active-{uuid.uuid4().hex[:6]}")
    _link_contractor(db_session, project=p1, contractor=c_p1_active, is_active=True)

    pa_h = _auth_header(api_client, email=pa.email)

    # 27 & 29. Contractor linked only to P2 rejected for P1 membership
    r_other = api_client.post(
        f"/api/v1/projects/{p1.id}/memberships",
        headers=pa_h,
        json={
            "user_id": str(worker.id),
            "role_code": "FIELD_ENGINEER",
            "contractor_id": str(c_p2_only.id),
        },
    )
    assert r_other.status_code == 422
    assert r_other.json()["error"]["code"] == "CONTRACTOR_NOT_ASSOCIATED_WITH_PROJECT"

    # 28. Inactive project-contractor link rejected for membership assignment
    r_inactive_assoc = api_client.post(
        f"/api/v1/projects/{p1.id}/memberships",
        headers=pa_h,
        json={
            "user_id": str(worker.id),
            "role_code": "CONTRACTOR_SUPERVISOR",
            "contractor_id": str(c_p1_inactive.id),
        },
    )
    assert r_inactive_assoc.status_code == 422

    # 30. Assigning valid active association succeeds
    ok = api_client.post(
        f"/api/v1/projects/{p1.id}/memberships",
        headers=pa_h,
        json={
            "user_id": str(worker.id),
            "role_code": "FIELD_ENGINEER",
            "contractor_id": str(c_p1_active.id),
        },
    )
    assert ok.status_code == 201

    # 31. Single active role per user per project enforced cleanly (409 ACTIVE_MEMBERSHIP_EXISTS)
    second_role = api_client.post(
        f"/api/v1/projects/{p1.id}/memberships",
        headers=pa_h,
        json={
            "user_id": str(worker.id),
            "role_code": "QUALITY_INSPECTOR",
        },
    )
    assert second_role.status_code == 409
    assert second_role.json()["error"]["code"] == "ACTIVE_MEMBERSHIP_EXISTS"

    # 37. AuditRepository remains append-only (no update/delete methods)
    assert not hasattr(AuditRepository, "update")
    assert not hasattr(AuditRepository, "delete")
