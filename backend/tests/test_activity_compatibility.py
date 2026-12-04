"""Day 8 tests for activity catalogue, compatibility, resolver, RBAC, concurrency, and audit."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import Permission, RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.repositories.audit_repository import AuditRepository
from app.schemas.activity_compatibility import ActivityCompatibilityUpsertRequest
from app.services.activity_compatibility_service import (
    ActivityCompatibilityService,
    canonicalize_activity_pair,
)
from app.services.authorization_service import AuthorizationService


@pytest.fixture()
def day8_settings() -> Settings:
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
def api_client(day8_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=day8_settings)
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
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password("ValidPassphrase!2026", settings),
        display_name=display_name,
        is_active=True,
        token_version=1,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _seed_project(
    session: Session,
    *,
    name: str,
    creator: User,
    status_value: str = "ACTIVE",
) -> Project:
    project = Project(
        name=name,
        description="Day 8 activity compatibility test project",
        status=status_value,
        created_by=creator.id,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _seed_contractor_in_project(
    session: Session,
    *,
    project: Project,
    name: str,
    added_by: User,
) -> Contractor:
    contractor = Contractor(name=name, status="ACTIVE")
    session.add(contractor)
    session.flush()
    link = ProjectContractor(
        project_id=project.id,
        contractor_id=contractor.id,
        is_active=True,
        added_by_user_id=added_by.id,
    )
    session.add(link)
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
) -> UserProjectRole:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    membership = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=True,
    )
    session.add(membership)
    session.commit()
    session.refresh(membership)
    return membership


def _seed_project_activity(
    session: Session,
    *,
    project: Project,
    code: str,
    name: str,
    is_active: bool = True,
) -> ActivityType:
    act = ActivityType(
        project_id=project.id,
        code=code,
        name=name,
        description=f"Project-scoped activity {code}",
        is_active=is_active,
    )
    session.add(act)
    session.commit()
    session.refresh(act)
    return act


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _global_activities_by_code(session: Session) -> dict[str, ActivityType]:
    rows = list(
        session.scalars(
            select(ActivityType).where(ActivityType.project_id.is_(None))
        )
    )
    return {row.code: row for row in rows}


# ---------------------------------------------------------------------------
# Activity catalogue tests
# ---------------------------------------------------------------------------


def test_effective_catalogue_returns_global_and_project_specific_without_leakage(
    api_client: TestClient,
    db_session: Session,
    day8_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day8_settings, email=f"pa-{tag}@example.com", display_name="PA")
    project_a = _seed_project(db_session, name=f"Project Alpha {tag}", creator=pa)
    project_b = _seed_project(db_session, name=f"Project Beta {tag}", creator=pa)
    _assign_role(db_session, user=pa, project=project_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=project_b, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    act_a = _seed_project_activity(
        db_session,
        project=project_a,
        code=f"HYDRO_JETTING_{tag}".upper(),
        name="Hydro Jetting",
        is_active=True,
    )
    act_a_inactive = _seed_project_activity(
        db_session,
        project=project_a,
        code=f"OLD_ACTIVITY_{tag}".upper(),
        name="Deprecated Activity",
        is_active=False,
    )
    act_b = _seed_project_activity(
        db_session,
        project=project_b,
        code=f"BRIDGE_PAINTING_{tag}".upper(),
        name="Bridge Painting",
        is_active=True,
    )

    headers = _login_headers(client=api_client, email=pa.email)

    resp_a = api_client.get(f"/api/v1/projects/{project_a.id}/activities", headers=headers)
    assert resp_a.status_code == 200
    body_a = resp_a.json()
    items_a = body_a["items"]
    ids_a = [item["id"] for item in items_a]
    codes_a = [item["code"] for item in items_a]

    # Global activities appear once; inactive & other-project activities are excluded.
    assert len(ids_a) == len(set(ids_a))
    assert "ROAD_CUTTING" in codes_a
    assert "UNDERGROUND_CABLE_INSTALLATION" in codes_a
    assert "ROAD_RESTORATION" in codes_a
    assert act_a.code in codes_a
    assert act_a_inactive.code not in codes_a
    assert act_b.code not in codes_a
    assert body_a["total"] == len(items_a)

    for item in items_a:
        if item["id"] == str(act_a.id):
            assert item["scope"] == "PROJECT"
            assert item["project_id"] == str(project_a.id)
            assert item["is_active"] is True
        else:
            assert item["scope"] == "GLOBAL"
            assert item["project_id"] is None

    # Optional include_inactive reveals project's inactive activity without leaking Project B.
    resp_a_all = api_client.get(
        f"/api/v1/projects/{project_a.id}/activities?include_inactive=true",
        headers=headers,
    )
    assert resp_a_all.status_code == 200
    codes_a_all = {item["code"] for item in resp_a_all.json()["items"]}
    assert act_a_inactive.code in codes_a_all
    assert act_b.code not in codes_a_all

    # Archived project remains readable.
    project_a.status = "ARCHIVED"
    db_session.commit()
    resp_archived = api_client.get(f"/api/v1/projects/{project_a.id}/activities", headers=headers)
    assert resp_archived.status_code == 200
    assert "ROAD_CUTTING" in {item["code"] for item in resp_archived.json()["items"]}


# ---------------------------------------------------------------------------
# Compatibility CRUD, canonicalization, and idempotency tests
# ---------------------------------------------------------------------------


def test_compatibility_crud_canonical_ordering_idempotency_and_audit(
    api_client: TestClient,
    db_session: Session,
    day8_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(
        db_session,
        day8_settings,
        email=f"pa-crud-{tag}@example.com",
        display_name="PA",
    )
    project = _seed_project(db_session, name=f"Compat CRUD {tag}", creator=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    globals_map = _global_activities_by_code(db_session)
    road_cutting = globals_map["ROAD_CUTTING"]
    cable_install = globals_map["UNDERGROUND_CABLE_INSTALLATION"]
    restoration = globals_map["ROAD_RESTORATION"]
    proj_act = _seed_project_activity(
        db_session,
        project=project,
        code=f"MANHOLE_REHAB_{tag}".upper(),
        name="Manhole Rehab",
    )

    low_id, high_id = canonicalize_activity_pair(road_cutting.id, cable_install.id)
    assert low_id != high_id

    headers = _login_headers(client=api_client, email=pa.email)

    # Submit in reverse canonical order (high, low) -> must store canonical (low, high)
    put_create = api_client.put(
        f"/api/v1/projects/{project.id}/activity-compatibility/{high_id}/{low_id}",
        headers={**headers, "X-Request-ID": f"req-day8-{tag}"},
        json={"rule": "INCOMPATIBLE", "reason": "  Excavation conflicts with cable lay  "},
    )
    assert put_create.status_code == 201
    created_data = put_create.json()
    assert created_data["activity_a_id"] == str(low_id)
    assert created_data["activity_b_id"] == str(high_id)
    assert created_data["rule"] == "INCOMPATIBLE"
    assert created_data["reason"] == "Excavation conflicts with cable lay"
    assert created_data["mutation_status"] == "CREATED"
    assert created_data["updated_by"] == str(pa.id)

    # Identical repeated PUT in forward order returns 200 UNCHANGED without duplicating rows/audits.
    put_idempotent = api_client.put(
        f"/api/v1/projects/{project.id}/activity-compatibility/{low_id}/{high_id}",
        headers=headers,
        json={"rule": "INCOMPATIBLE", "reason": "Excavation conflicts with cable lay"},
    )
    assert put_idempotent.status_code == 200
    assert put_idempotent.json()["id"] == created_data["id"]
    assert put_idempotent.json()["mutation_status"] == "UNCHANGED"

    # Update via PUT to COMPATIBLE
    put_update = api_client.put(
        f"/api/v1/projects/{project.id}/activity-compatibility/{high_id}/{low_id}",
        headers=headers,
        json={"rule": "COMPATIBLE", "reason": "Coordinated segmented trench"},
    )
    assert put_update.status_code == 200
    updated_data = put_update.json()
    assert updated_data["id"] == created_data["id"]
    assert updated_data["rule"] == "COMPATIBLE"
    assert updated_data["reason"] == "Coordinated segmented trench"
    assert updated_data["mutation_status"] == "UPDATED"

    # Also support project-specific activity + global activity AND self-pair (A, A)
    put_proj = api_client.put(
        f"/api/v1/projects/{project.id}/activity-compatibility/{proj_act.id}/{restoration.id}",
        headers=headers,
        json={"rule": "INCOMPATIBLE"},
    )
    assert put_proj.status_code == 201

    put_self = api_client.put(
        f"/api/v1/projects/{project.id}/activity-compatibility/{road_cutting.id}/{road_cutting.id}",
        headers=headers,
        json={"rule": "INCOMPATIBLE", "reason": "Duplicate overlapping road cutting"},
    )
    assert put_self.status_code == 201
    assert put_self.json()["activity_a_id"] == str(road_cutting.id)
    assert put_self.json()["activity_b_id"] == str(road_cutting.id)

    # Verify DB row count for (low_id, high_id) is strictly 1
    db_rows = list(
        db_session.scalars(
            select(ActivityCompatibility).where(
                ActivityCompatibility.project_id == project.id,
                ActivityCompatibility.activity_a_id == low_id,
                ActivityCompatibility.activity_b_id == high_id,
            )
        )
    )
    assert len(db_rows) == 1

    # List returns all 3 project rules
    list_resp = api_client.get(
        f"/api/v1/projects/{project.id}/activity-compatibility",
        headers=headers,
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 3

    # Delete via reverse order succeeds & leaves activity_types untouched
    del_resp = api_client.delete(
        f"/api/v1/projects/{project.id}/activity-compatibility/{high_id}/{low_id}",
        headers=headers,
    )
    assert del_resp.status_code == 200
    del_body = del_resp.json()
    assert del_body["deleted"] is True
    assert del_body["previous_rule"] == "COMPATIBLE"
    assert del_body["activity_a_id"] == str(low_id)
    assert del_body["activity_b_id"] == str(high_id)

    assert db_session.get(ActivityType, road_cutting.id) is not None
    assert db_session.get(ActivityType, cable_install.id) is not None

    # Deleting already-deleted rule returns 404
    del_again = api_client.delete(
        f"/api/v1/projects/{project.id}/activity-compatibility/{low_id}/{high_id}",
        headers=headers,
    )
    assert del_again.status_code == 404
    assert del_again.json()["error"]["code"] == "ACTIVITY_COMPATIBILITY_NOT_FOUND"

    # Audit events verify CREATED, UPDATED, DELETED (and NO duplicate for idempotent PUT)
    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == created_data["id"],
            )
            .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
        )
    )
    assert [e.action for e in events] == [
        "ACTIVITY_COMPATIBILITY_CREATED",
        "ACTIVITY_COMPATIBILITY_UPDATED",
        "ACTIVITY_COMPATIBILITY_DELETED",
    ]
    assert events[0].details_json["previous_rule"] is None
    assert events[0].details_json["new_rule"] == "INCOMPATIBLE"
    assert events[1].details_json["previous_rule"] == "INCOMPATIBLE"
    assert events[1].details_json["new_rule"] == "COMPATIBLE"
    assert events[2].details_json["previous_rule"] == "COMPATIBLE"
    assert events[2].details_json["new_rule"] is None
    assert events[0].details_json["canonical_activity_a_id"] == str(low_id)
    assert events[0].details_json["canonical_activity_b_id"] == str(high_id)
    assert events[0].actor_user_id == pa.id
    assert events[0].actor_role_code == RoleCode.PROJECT_ADMINISTRATOR.value
    assert events[0].request_id == f"req-day8-{tag}"
    assert events[0].occurred_at.tzinfo is not None
    assert not hasattr(AuditRepository, "update")
    assert not hasattr(AuditRepository, "delete")


# ---------------------------------------------------------------------------
# Validation failure tests (no side effects)
# ---------------------------------------------------------------------------


def test_compatibility_validation_rejects_bad_inputs_and_cross_project_activities(
    api_client: TestClient,
    db_session: Session,
    day8_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day8_settings, email=f"pa-val-{tag}@example.com", display_name="PA")
    project_a = _seed_project(db_session, name=f"Val Project A {tag}", creator=pa)
    project_b = _seed_project(db_session, name=f"Val Project B {tag}", creator=pa)
    _assign_role(db_session, user=pa, project=project_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=project_b, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    globals_map = _global_activities_by_code(db_session)
    road_cutting = globals_map["ROAD_CUTTING"]
    cable_install = globals_map["UNDERGROUND_CABLE_INSTALLATION"]

    inactive_a = _seed_project_activity(
        db_session,
        project=project_a,
        code=f"INACTIVE_{tag}".upper(),
        name="Inactive Act",
        is_active=False,
    )
    private_b = _seed_project_activity(
        db_session,
        project=project_b,
        code=f"PRIVATE_B_{tag}".upper(),
        name="Private B Act",
        is_active=True,
    )

    headers = _login_headers(client=api_client, email=pa.email)

    # 1. Unknown activity UUID -> 404
    missing_resp = api_client.put(
        f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{uuid.uuid4()}",
        headers=headers,
        json={"rule": "COMPATIBLE"},
    )
    assert missing_resp.status_code == 404
    assert missing_resp.json()["error"]["code"] == "ACTIVITY_NOT_FOUND"

    # 2. Cross-project activity UUID -> 404 (conceals Project B private activity)
    cross_url = (
        f"/api/v1/projects/{project_a.id}/activity-compatibility/"
        f"{road_cutting.id}/{private_b.id}"
    )
    cross_resp = api_client.put(
        cross_url,
        headers=headers,
        json={"rule": "INCOMPATIBLE"},
    )
    assert cross_resp.status_code == 404
    assert cross_resp.json()["error"]["code"] == "ACTIVITY_NOT_FOUND"

    cross_del_resp = api_client.delete(cross_url, headers=headers)
    assert cross_del_resp.status_code == 404
    assert cross_del_resp.json()["error"]["code"] == "ACTIVITY_NOT_FOUND"

    resolver = ActivityCompatibilityService()
    with pytest.raises(Exception) as exc_cross:
        resolver.resolve_compatibility(
            db_session,
            project_id=project_a.id,
            activity_a_id=road_cutting.id,
            activity_b_id=private_b.id,
        )
    assert getattr(exc_cross.value, "code", None) == "ACTIVITY_NOT_FOUND"

    with pytest.raises(Exception) as exc_inactive:
        resolver.resolve_compatibility(
            db_session,
            project_id=project_a.id,
            activity_a_id=road_cutting.id,
            activity_b_id=inactive_a.id,
        )
    assert getattr(exc_inactive.value, "code", None) == "ACTIVITY_INACTIVE"

    # 3. Inactive activity -> 422 ACTIVITY_INACTIVE
    inactive_resp = api_client.put(
        f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{inactive_a.id}",
        headers=headers,
        json={"rule": "COMPATIBLE"},
    )
    assert inactive_resp.status_code == 422
    assert inactive_resp.json()["error"]["code"] == "ACTIVITY_INACTIVE"

    # 4. Invalid rule value -> 422 VALIDATION_ERROR
    for bad_rule in ("UNCONFIGURED", "compatible", "ALLOW", ""):
        bad_resp = api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=headers,
            json={"rule": bad_rule},
        )
        assert bad_resp.status_code == 422
        assert bad_resp.json()["error"]["code"] == "VALIDATION_ERROR"

    # Confirm zero compatibility rows and zero compatibility audit rows were written
    assert (
        db_session.scalar(
            select(ActivityCompatibility).where(ActivityCompatibility.project_id == project_a.id)
        )
        is None
    )
    assert (
        db_session.scalar(
            select(AuditEvent).where(
                AuditEvent.project_id == project_a.id,
                AuditEvent.entity_type == "activity_compatibility",
            )
        )
        is None
    )


# ---------------------------------------------------------------------------
# Compatibility resolver fail-closed & project isolation tests
# ---------------------------------------------------------------------------


def test_resolver_fail_closed_symmetric_and_project_isolated(
    api_client: TestClient,
    db_session: Session,
    day8_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day8_settings, email=f"pa-res-{tag}@example.com", display_name="PA")
    project_a = _seed_project(db_session, name=f"Resolver A {tag}", creator=pa)
    project_b = _seed_project(db_session, name=f"Resolver B {tag}", creator=pa)
    _assign_role(db_session, user=pa, project=project_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=project_b, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    globals_map = _global_activities_by_code(db_session)
    road_cutting = globals_map["ROAD_CUTTING"]
    cable_install = globals_map["UNDERGROUND_CABLE_INSTALLATION"]
    restoration = globals_map["ROAD_RESTORATION"]

    resolver = ActivityCompatibilityService()
    headers = _login_headers(client=api_client, email=pa.email)

    # Unconfigured pair fails closed (no implicit COMPATIBLE default)
    unconf = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=road_cutting.id,
        activity_b_id=cable_install.id,
    )
    assert unconf.status == "ACTIVITY_RULE_UNCONFIGURED"
    assert unconf.is_configured is False
    assert unconf.is_compatible is False
    assert unconf.rule is None
    assert unconf.reason_code == "ACTIVITY_RULE_UNCONFIGURED"

    # Unconfigured self-pair also fails closed
    unconf_self = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=road_cutting.id,
        activity_b_id=road_cutting.id,
    )
    assert unconf_self.status == "ACTIVITY_RULE_UNCONFIGURED"
    assert unconf_self.is_compatible is False

    # Configure Project A: cutting + cable = INCOMPATIBLE
    # Configure Project B: cutting + cable = COMPATIBLE
    assert (
        api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=headers,
            json={"rule": "INCOMPATIBLE", "reason": "Project A policy"},
        ).status_code
        == 201
    )
    assert (
        api_client.put(
            f"/api/v1/projects/{project_b.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=headers,
            json={"rule": "COMPATIBLE", "reason": "Project B split-lane"},
        ).status_code
        == 201
    )
    assert (
        api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{restoration.id}/{restoration.id}",
            headers=headers,
            json={"rule": "INCOMPATIBLE"},
        ).status_code
        == 201
    )

    # Project A resolves INCOMPATIBLE in both (A,B) and (B,A) orderings
    res_a_fwd = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=road_cutting.id,
        activity_b_id=cable_install.id,
    )
    res_a_rev = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=cable_install.id,
        activity_b_id=road_cutting.id,
    )
    assert res_a_fwd.status == "INCOMPATIBLE"
    assert res_a_fwd.is_compatible is False
    assert res_a_fwd.reason_code == "ACTIVITY_INCOMPATIBILITY"
    assert res_a_rev.status == "INCOMPATIBLE"
    assert res_a_rev.rule_id == res_a_fwd.rule_id
    assert res_a_rev.canonical_activity_a_id == res_a_fwd.canonical_activity_a_id

    # Project B resolves COMPATIBLE independently of Project A
    res_b = resolver.resolve_compatibility(
        db_session,
        project_id=project_b.id,
        activity_a_id=cable_install.id,
        activity_b_id=road_cutting.id,
    )
    assert res_b.status == "COMPATIBLE"
    assert res_b.is_compatible is True
    assert res_b.is_configured is True
    assert res_b.reason_code is None

    # Configured self-pair resolves INCOMPATIBLE
    res_self = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=restoration.id,
        activity_b_id=restoration.id,
    )
    assert res_self.status == "INCOMPATIBLE"
    assert res_self.is_compatible is False

    # Deleting Project A's rule restores unconfigured fail-closed state; Project B is untouched.
    assert (
        api_client.delete(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=headers,
        ).status_code
        == 200
    )
    after_del_a = resolver.resolve_compatibility(
        db_session,
        project_id=project_a.id,
        activity_a_id=road_cutting.id,
        activity_b_id=cable_install.id,
    )
    assert after_del_a.status == "ACTIVITY_RULE_UNCONFIGURED"
    assert after_del_a.is_compatible is False

    still_b = resolver.resolve_compatibility(
        db_session,
        project_id=project_b.id,
        activity_a_id=road_cutting.id,
        activity_b_id=cable_install.id,
    )
    assert still_b.status == "COMPATIBLE"
    assert still_b.is_compatible is True


# ---------------------------------------------------------------------------
# Authorization, role matrix, archived project, and IDOR isolation tests
# ---------------------------------------------------------------------------


def test_rbac_authorization_archived_project_and_idor_boundaries(
    api_client: TestClient,
    db_session: Session,
    day8_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(
        db_session, day8_settings, email=f"pa-auth-{tag}@example.com", display_name="PA"
    )
    cs = _seed_user(
        db_session, day8_settings, email=f"cs-auth-{tag}@example.com", display_name="CS"
    )
    fe = _seed_user(
        db_session, day8_settings, email=f"fe-auth-{tag}@example.com", display_name="FE"
    )
    qi = _seed_user(
        db_session, day8_settings, email=f"qi-auth-{tag}@example.com", display_name="QI"
    )
    outsider = _seed_user(
        db_session, day8_settings, email=f"out-{tag}@example.com", display_name="Outsider"
    )

    project_a = _seed_project(db_session, name=f"Auth Project A {tag}", creator=pa)
    project_b = _seed_project(db_session, name=f"Auth Project B {tag}", creator=outsider)

    contractor = _seed_contractor_in_project(
        db_session, project=project_a, name=f"Alpha Contractor {tag}", added_by=pa
    )
    _assign_role(db_session, user=pa, project=project_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project_a,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=fe,
        project=project_a,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(db_session, user=qi, project=project_a, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=outsider, project=project_b, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    globals_map = _global_activities_by_code(db_session)
    road_cutting = globals_map["ROAD_CUTTING"]
    cable_install = globals_map["UNDERGROUND_CABLE_INSTALLATION"]

    # Unauthenticated -> 401 across all 4 endpoints
    assert api_client.get(f"/api/v1/projects/{project_a.id}/activities").status_code == 401
    assert (
        api_client.get(f"/api/v1/projects/{project_a.id}/activity-compatibility").status_code
        == 401
    )
    assert (
        api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            json={"rule": "INCOMPATIBLE"},
        ).status_code
        == 401
    )
    assert (
        api_client.delete(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}"
        ).status_code
        == 401
    )

    pa_headers = _login_headers(client=api_client, email=pa.email)
    cs_headers = _login_headers(client=api_client, email=cs.email)
    fe_headers = _login_headers(client=api_client, email=fe.email)
    qi_headers = _login_headers(client=api_client, email=qi.email)
    out_headers = _login_headers(client=api_client, email=outsider.email)

    # Seed one rule as PA
    assert (
        api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=pa_headers,
            json={"rule": "INCOMPATIBLE"},
        ).status_code
        == 201
    )

    # Outsider (PA of Project B only) denied on Project A reads and mutations -> 403
    assert (
        api_client.get(
            f"/api/v1/projects/{project_a.id}/activities", headers=out_headers
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project_a.id}/activity-compatibility", headers=out_headers
        ).status_code
        == 403
    )
    assert (
        api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=out_headers,
            json={"rule": "COMPATIBLE"},
        ).status_code
        == 403
    )
    assert (
        api_client.delete(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=out_headers,
        ).status_code
        == 403
    )

    # Project B has no rules configured (cannot see Project A's global rule via Project B)
    b_rules = api_client.get(
        f"/api/v1/projects/{project_b.id}/activity-compatibility",
        headers=out_headers,
    )
    assert b_rules.status_code == 200
    assert b_rules.json()["total"] == 0

    # CS, FE, QI can read catalogue & rules (200), but cannot PUT or DELETE (403)
    for role_headers in (cs_headers, fe_headers, qi_headers):
        assert (
            api_client.get(
                f"/api/v1/projects/{project_a.id}/activities", headers=role_headers
            ).status_code
            == 200
        )
        rules_resp = api_client.get(
            f"/api/v1/projects/{project_a.id}/activity-compatibility",
            headers=role_headers,
        )
        assert rules_resp.status_code == 200
        assert rules_resp.json()["total"] == 1

        put_denied = api_client.put(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=role_headers,
            json={"rule": "COMPATIBLE"},
        )
        assert put_denied.status_code == 403
        assert put_denied.json()["error"]["code"] == "PERMISSION_DENIED"

        del_denied = api_client.delete(
            f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
            headers=role_headers,
        )
        assert del_denied.status_code == 403
        assert del_denied.json()["error"]["code"] == "PERMISSION_DENIED"

    # Archived project: read allowed, PUT and DELETE fail closed with 409 PROJECT_ARCHIVED
    project_a.status = "ARCHIVED"
    db_session.commit()

    assert (
        api_client.get(
            f"/api/v1/projects/{project_a.id}/activities", headers=pa_headers
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project_a.id}/activity-compatibility", headers=pa_headers
        ).status_code
        == 200
    )
    put_archived = api_client.put(
        f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
        headers=pa_headers,
        json={"rule": "COMPATIBLE"},
    )
    assert put_archived.status_code == 409
    assert put_archived.json()["error"]["code"] == "PROJECT_ARCHIVED"

    del_archived = api_client.delete(
        f"/api/v1/projects/{project_a.id}/activity-compatibility/{road_cutting.id}/{cable_install.id}",
        headers=pa_headers,
    )
    assert del_archived.status_code == 409
    assert del_archived.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Verify failed authorizations did not overwrite rule or record unauthorized audits
    audit_actions = list(
        db_session.scalars(
            select(AuditEvent.action).where(
                AuditEvent.project_id == project_a.id,
                AuditEvent.entity_type == "activity_compatibility",
            )
        )
    )
    assert audit_actions == ["ACTIVITY_COMPATIBILITY_CREATED"]


# ---------------------------------------------------------------------------
# Concurrent reverse-pair upsert safety test (independent PostgreSQL sessions)
# ---------------------------------------------------------------------------


def test_concurrent_reverse_pair_upserts_produce_single_canonical_row(
    day8_settings: Settings,
) -> None:
    """Two concurrent sessions submitting (A,B) and (B,A) must serialize cleanly with one row."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_user_id: uuid.UUID | None = None

    try:
        with SessionLocal() as seed_session:
            pa = User(
                email=f"race-compat-{tag}@infrapulse.example.com",
                password_hash=hash_password("ValidPassphrase!2026", day8_settings),
                display_name="Compat Race PA",
                is_active=True,
                token_version=1,
            )
            seed_session.add(pa)
            seed_session.flush()
            created_user_id = pa.id

            project = Project(
                name=f"Compat Race {tag}",
                description="Concurrent compatibility upsert test",
                created_by=pa.id,
            )
            seed_session.add(project)
            seed_session.flush()
            created_project_id = project.id

            pa_role = seed_session.scalar(
                select(Role).where(Role.code == RoleCode.PROJECT_ADMINISTRATOR.value)
            )
            assert pa_role is not None
            seed_session.add(
                UserProjectRole(
                    user_id=pa.id,
                    project_id=project.id,
                    role_id=pa_role.id,
                    is_active=True,
                )
            )
            seed_session.commit()

            globals_map = _global_activities_by_code(seed_session)
            a_id = globals_map["ROAD_CUTTING"].id
            b_id = globals_map["UNDERGROUND_CABLE_INSTALLATION"].id
            low_id, high_id = canonicalize_activity_pair(a_id, b_id)

        barrier = threading.Barrier(2)

        def _worker(first_id: uuid.UUID, second_id: uuid.UUID) -> str:
            svc = ActivityCompatibilityService()
            authz = AuthorizationService()
            with SessionLocal() as worker_session:
                actor = worker_session.get(User, created_user_id)
                assert actor is not None
                actor_auth = authz.resolve_project_context(
                    worker_session,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.PROJECT_MANAGE,
                )
                barrier.wait(timeout=5)
                res, _ = svc.upsert_compatibility_rule(
                    worker_session,
                    auth=actor_auth,
                    activity_a_id=first_id,
                    activity_b_id=second_id,
                    payload=ActivityCompatibilityUpsertRequest(
                        rule="INCOMPATIBLE",
                        reason="Concurrent rule check",
                    ),
                )
                return res.mutation_status

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker, low_id, high_id)
            f2 = pool.submit(_worker, high_id, low_id)
            outcomes = sorted([f1.result(timeout=10), f2.result(timeout=10)])

        assert outcomes == ["CREATED", "UNCHANGED"]

        with SessionLocal() as verify_session:
            rows = list(
                verify_session.scalars(
                    select(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
            )
            assert len(rows) == 1
            assert rows[0].activity_a_id == low_id
            assert rows[0].activity_b_id == high_id
            assert rows[0].rule == "INCOMPATIBLE"

            events = list(
                verify_session.scalars(
                    select(AuditEvent).where(
                        AuditEvent.project_id == created_project_id,
                        AuditEvent.entity_type == "activity_compatibility",
                    )
                )
            )
            assert [e.action for e in events] == ["ACTIVITY_COMPATIBILITY_CREATED"]
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.execute(
                    delete(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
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
            if created_user_id is not None:
                cleanup_session.execute(delete(User).where(User.id == created_user_id))
            cleanup_session.commit()
        engine.dispose()
