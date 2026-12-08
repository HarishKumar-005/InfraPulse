"""Phase 1 Task 1.1 tests for Field Engineer assignment, D4 rules, RBAC, audit, and concurrency."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.work_package import WorkPackageAssignEngineerRequest
from app.services.activity_compatibility_service import canonicalize_activity_pair
from app.services.authorization_service import AuthorizationService
from app.services.work_request_service import WorkRequestService
from tests.db_cleanup import delete_test_audit_events

POLY_BASE = {
    "type": "Polygon",
    "coordinates": [
        [[80.24, 13.07], [80.25, 13.07], [80.25, 13.08], [80.24, 13.08], [80.24, 13.07]]
    ],
}
TEST_PASSWORD = "InfraPulse#AssignTest2026!"


@pytest.fixture(scope="module")
def assign_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        JWT_SECRET_KEY="assign-test-secret-key-at-least-32-chars",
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
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()
    engine.dispose()


@pytest.fixture()
def db_session(db_connection: Connection) -> Generator[Session]:
    session = Session(
        bind=db_connection,
        join_transaction_mode="create_savepoint",
        expire_on_commit=False,
    )
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def api_client(db_session: Session, assign_settings: Settings) -> Generator[TestClient]:
    app = create_app(assign_settings)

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


def _seed_project(
    session: Session, *, name: str, creator: User, status_value: str = "ACTIVE"
) -> Project:
    proj = Project(
        name=name,
        description="Task 1.1 assignment test project",
        status=status_value,
        created_by=creator.id,
    )
    session.add(proj)
    session.flush()
    return proj


def _seed_contractor(
    session: Session,
    *,
    project: Project,
    name: str,
    added_by: User,
    global_status: str = "ACTIVE",
    assoc_active: bool = True,
) -> Contractor:
    c = Contractor(name=name, status=global_status)
    session.add(c)
    session.flush()
    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=c.id,
            is_active=assoc_active,
            added_by_user_id=added_by.id,
        )
    )
    session.flush()
    return c


def _assign_role(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
    is_active: bool = True,
) -> None:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    session.add(
        UserProjectRole(
            user_id=user.id,
            project_id=project.id,
            role_id=role.id,
            contractor_id=contractor.id if contractor else None,
            is_active=is_active,
        )
    )
    session.flush()


def _seed_zone(session: Session, *, project: Project, creator: User, name: str) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=POLY_BASE)
    zone = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=geo.wkb_element,
        created_by=creator.id,
    )
    session.add(zone)
    session.flush()
    return zone


def _global_activities(session: Session) -> dict[str, ActivityType]:
    rows = list(
        session.scalars(
            select(ActivityType).where(
                ActivityType.project_id.is_(None), ActivityType.is_active.is_(True)
            )
        )
    )
    return {r.code: r for r in rows}


def _set_compat(
    session: Session,
    *,
    project: Project,
    a: ActivityType,
    b: ActivityType,
    rule: str,
    actor: User,
) -> None:
    a_id, b_id = canonicalize_activity_pair(a.id, b.id)
    session.add(
        ActivityCompatibility(
            project_id=project.id,
            activity_a_id=a_id,
            activity_b_id=b_id,
            rule=rule,
            updated_by=actor.id,
        )
    )
    session.flush()


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_create_work_package_with_optional_assigned_engineer_and_validation(
    db_session: Session,
    api_client: TestClient,
    assign_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, assign_settings, email=f"pa-{tag}@example.com", name="PA")
    cs1 = _seed_user(db_session, assign_settings, email=f"cs1-{tag}@example.com", name="CS1")
    fe1 = _seed_user(db_session, assign_settings, email=f"fe1-{tag}@example.com", name="Arjun FE1")
    fe2_other = _seed_user(
        db_session, assign_settings, email=f"fe2-{tag}@example.com", name="Other FE2"
    )
    fe_inactive = _seed_user(
        db_session,
        assign_settings,
        email=f"fe-off-{tag}@example.com",
        name="Inactive FE",
        is_active=False,
    )
    fe_ext = _seed_user(
        db_session, assign_settings, email=f"fe-ext-{tag}@example.com", name="External FE"
    )

    project = _seed_project(session=db_session, name=f"Assign Create {tag}", creator=pa)
    other_project = _seed_project(session=db_session, name=f"Other Proj {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"Alpha {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"Beta {tag}", added_by=pa)
    c_ext = _seed_contractor(db_session, project=other_project, name=f"Gamma {tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session,
        user=fe2_other,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c2,
    )
    _assign_role(
        db_session,
        user=fe_inactive,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=fe_ext,
        project=other_project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c_ext,
    )

    zone = _seed_zone(db_session, project=project, creator=pa, name="Zone A")
    acts = _global_activities(db_session)
    cut = acts["ROAD_CUTTING"]
    restore = acts["ROAD_RESTORATION"]
    _set_compat(db_session, project=project, a=cut, b=cut, rule="INCOMPATIBLE", actor=pa)
    _set_compat(db_session, project=project, a=restore, b=cut, rule="INCOMPATIBLE", actor=pa)
    db_session.commit()

    cs_headers = _login_headers(api_client, email=cs1.email)
    fe1_headers = _login_headers(api_client, email=fe1.email)

    # 1. Create without assigned_engineer_id (backward compatibility)
    r_unassigned = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Unassigned Slot",
            "work_zone_id": str(zone.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-12T04:00:00Z",
            "planned_end_at": "2026-12-12T06:00:00Z",
        },
    )
    assert r_unassigned.status_code == 201, r_unassigned.text
    wp_unassigned = r_unassigned.json()["work_package"]
    assert wp_unassigned["assigned_engineer_id"] is None
    assert wp_unassigned["assigned_engineer_name"] is None

    # 2. Reject invalid assignees on creation cleanly
    for bad_eng_id, expected_status, expected_code in [
        (str(fe2_other.id), 422, "ENGINEER_CONTRACTOR_MISMATCH"),
        (str(cs1.id), 422, "INVALID_ASSIGNEE_ROLE"),
        (str(pa.id), 422, "INVALID_ASSIGNEE_ROLE"),
        (str(fe_inactive.id), 422, "ENGINEER_USER_INACTIVE"),
        (str(fe_ext.id), 422, "ENGINEER_NOT_PROJECT_MEMBER"),
        (str(uuid.uuid4()), 404, "ENGINEER_NOT_FOUND"),
    ]:
        bad_resp = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=cs_headers,
            json={
                "title": "Invalid Assignee",
                "work_zone_id": str(zone.id),
                "activity_type_id": str(restore.id),
                "assigned_engineer_id": bad_eng_id,
                "planned_start_at": "2026-12-12T08:00:00Z",
                "planned_end_at": "2026-12-12T10:00:00Z",
            },
        )
        assert bad_resp.status_code == expected_status, bad_resp.text
        assert bad_resp.json()["error"]["code"] == expected_code

    # 3. Create CLEAR work package with valid FE1 assigned -> ready and executable by FE1
    r_assigned = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Assigned Restore Slot",
            "work_zone_id": str(zone.id),
            "activity_type_id": str(restore.id),
            "assigned_engineer_id": str(fe1.id),
            "planned_start_at": "2026-12-12T08:00:00Z",
            "planned_end_at": "2026-12-12T10:00:00Z",
        },
    )
    assert r_assigned.status_code == 201, r_assigned.text
    wp_assigned = r_assigned.json()["work_package"]
    assert wp_assigned["assigned_engineer_id"] == str(fe1.id)
    assert wp_assigned["assigned_engineer_name"] == "Arjun FE1"
    assert wp_assigned["status"] == "READY_TO_START"

    # BLOCKED creation also retains assigned_engineer_id
    r_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Blocked Overlapping Restore",
            "work_zone_id": str(zone.id),
            "activity_type_id": str(restore.id),
            "assigned_engineer_id": str(fe1.id),
            "planned_start_at": "2026-12-12T04:30:00Z",
            "planned_end_at": "2026-12-12T05:30:00Z",
        },
    )
    assert r_blocked.status_code == 201, r_blocked.text
    assert r_blocked.json()["work_package"]["status"] == "REQUESTED"
    assert r_blocked.json()["work_package"]["assigned_engineer_id"] == str(fe1.id)
    assert r_blocked.json()["work_package"]["assigned_engineer_name"] == "Arjun FE1"

    # Check WORK_PACKAGE_REQUESTED audit details persisted assigned engineer
    audit_row = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.project_id == project.id,
            AuditEvent.entity_id == wp_assigned["id"],
            AuditEvent.action == "WORK_PACKAGE_REQUESTED",
        )
    )
    assert audit_row is not None
    assert audit_row.details_json["assigned_engineer_id"] == str(fe1.id)
    assert audit_row.details_json["assigned_engineer_name"] == "Arjun FE1"

    # FE1 sees assigned packages & can start READY_TO_START package without seed assistance
    fe_list = api_client.get(f"/api/v1/projects/{project.id}/work-packages", headers=fe1_headers)
    assert fe_list.status_code == 200
    assert {item["id"] for item in fe_list.json()["items"]} == {
        wp_assigned["id"],
        r_blocked.json()["work_package"]["id"],
    }
    start_resp = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_assigned['id']}/start",
        headers=fe1_headers,
    )
    assert start_resp.status_code == 200, start_resp.text
    assert start_resp.json()["status"] == "IN_PROGRESS"


def test_list_assignable_engineers_rbac_and_filtering(
    db_session: Session,
    api_client: TestClient,
    assign_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, assign_settings, email=f"pa-l-{tag}@example.com", name="PA")
    cs1 = _seed_user(db_session, assign_settings, email=f"cs1-l-{tag}@example.com", name="CS1")
    fe1 = _seed_user(db_session, assign_settings, email=f"fe1-l-{tag}@example.com", name="Alpha FE")
    fe2 = _seed_user(db_session, assign_settings, email=f"fe2-l-{tag}@example.com", name="Beta FE")
    fe_deact_member = _seed_user(
        db_session, assign_settings, email=f"fedm-{tag}@example.com", name="Deact Member FE"
    )
    fe_inactive_user = _seed_user(
        db_session,
        assign_settings,
        email=f"feiu-{tag}@example.com",
        name="Inactive User FE",
        is_active=False,
    )
    fe_inactive_ctr = _seed_user(
        db_session, assign_settings, email=f"feic-{tag}@example.com", name="Inactive Ctr FE"
    )
    qi = _seed_user(db_session, assign_settings, email=f"qi-l-{tag}@example.com", name="QI")

    project = _seed_project(db_session, name=f"Lookup Proj {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"Alpha Ctr {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"Beta Ctr {tag}", added_by=pa)
    c_off = _seed_contractor(
        db_session, project=project, name=f"Off Ctr {tag}", added_by=pa, assoc_active=False
    )

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=fe2, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c2
    )
    _assign_role(
        db_session,
        user=fe_deact_member,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
        is_active=False,
    )
    _assign_role(
        db_session,
        user=fe_inactive_user,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=fe_inactive_ctr,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c_off,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    db_session.commit()

    pa_headers = _login_headers(api_client, email=pa.email)
    cs1_headers = _login_headers(api_client, email=cs1.email)
    fe1_headers = _login_headers(api_client, email=fe1.email)
    qi_headers = _login_headers(api_client, email=qi.email)

    # CS sees only their own contractor's active FE
    cs_res = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/assignable-engineers",
        headers=cs1_headers,
    )
    assert cs_res.status_code == 200
    assert [i["user_id"] for i in cs_res.json()["items"]] == [str(fe1.id)]

    # CS querying another contractor -> 403 CONTRACTOR_SCOPE_DENIED
    cs_other = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/assignable-engineers?contractor_id={c2.id}",
        headers=cs1_headers,
    )
    assert cs_other.status_code == 403
    assert cs_other.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"

    # PA sees all active FEs across active contractors & can filter by contractor_id
    pa_all = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/assignable-engineers",
        headers=pa_headers,
    )
    assert pa_all.status_code == 200
    assert {i["user_id"] for i in pa_all.json()["items"]} == {str(fe1.id), str(fe2.id)}

    pa_c2 = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/assignable-engineers?contractor_id={c2.id}",
        headers=pa_headers,
    )
    assert pa_c2.status_code == 200
    assert [i["user_id"] for i in pa_c2.json()["items"]] == [str(fe2.id)]

    # FE & QI denied 403
    for hdrs in (fe1_headers, qi_headers):
        denied = api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/assignable-engineers",
            headers=hdrs,
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "INSUFFICIENT_PROJECT_ROLE"


def test_d4_assignment_state_rules_rbac_and_rework_execution_transfer(
    db_session: Session,
    api_client: TestClient,
    assign_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, assign_settings, email=f"pa-d4-{tag}@example.com", name="PA")
    cs1 = _seed_user(db_session, assign_settings, email=f"cs1-d4-{tag}@example.com", name="CS1")
    cs2 = _seed_user(db_session, assign_settings, email=f"cs2-d4-{tag}@example.com", name="CS2")
    fe1 = _seed_user(db_session, assign_settings, email=f"fe1-d4-{tag}@example.com", name="FE One")
    fe2 = _seed_user(db_session, assign_settings, email=f"fe2-d4-{tag}@example.com", name="FE Two")
    qi = _seed_user(db_session, assign_settings, email=f"qi-d4-{tag}@example.com", name="QI")

    project = _seed_project(db_session, name=f"D4 Rules {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"C1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2 {tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=cs2,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c2,
    )
    _assign_role(
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=fe2, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    zone = _seed_zone(db_session, project=project, creator=pa, name="Zone D4")
    cut = _global_activities(db_session)["ROAD_CUTTING"]

    base_start = datetime(2026, 12, 14, 4, 0, tzinfo=UTC)

    def _make_wp(
        title: str, status_value: str, idx: int, eng: User | None = None, with_res: bool = False
    ) -> WorkPackage:
        start_at = base_start + timedelta(hours=idx * 2)
        end_at = base_start + timedelta(hours=idx * 2 + 1)
        wp = WorkPackage(
            project_id=project.id,
            contractor_id=c1.id,
            work_zone_id=zone.id,
            activity_type_id=cut.id,
            assigned_engineer_id=eng.id if eng else None,
            title=title,
            status=status_value,
            planned_start_at=start_at,
            planned_end_at=end_at,
            created_by=cs1.id,
        )
        db_session.add(wp)
        db_session.flush()
        if with_res:
            db_session.add(
                Reservation(
                    project_id=project.id,
                    work_package_id=wp.id,
                    work_zone_id=zone.id,
                    activity_type_id=cut.id,
                    reserved_geometry=zone.geometry,
                    start_at=start_at,
                    end_at=end_at,
                    status="CONFIRMED",
                    created_by=cs1.id,
                )
            )
            db_session.flush()
        return wp

    wp_draft = _make_wp("WP Draft", "DRAFT", 0)
    wp_req = _make_wp("WP Requested", "REQUESTED", 1)
    wp_res = _make_wp("WP Reserved", "RESERVED", 2, with_res=True)
    wp_blk = _make_wp("WP Blocked", "BLOCKED", 3)
    wp_ready = _make_wp("WP Ready", "READY_TO_START", 4, with_res=True)
    wp_prog = _make_wp("WP InProgress", "IN_PROGRESS", 5, eng=fe1, with_res=True)
    wp_ev = _make_wp("WP EvidencePending", "EVIDENCE_PENDING", 6, eng=fe1, with_res=True)
    wp_insp = _make_wp("WP UnderInspection", "UNDER_INSPECTION", 7, eng=fe1, with_res=True)
    wp_rework = _make_wp("WP Rework", "REWORK_REQUIRED", 8, eng=fe1, with_res=True)
    wp_acc = _make_wp("WP Accepted", "ACCEPTED", 9, eng=fe1)
    wp_canc = _make_wp("WP Cancelled", "CANCELLED", 10, eng=fe1)
    db_session.commit()

    pa_headers = _login_headers(api_client, email=pa.email)
    cs1_headers = _login_headers(api_client, email=cs1.email)
    cs2_headers = _login_headers(api_client, email=cs2.email)
    fe1_headers = _login_headers(api_client, email=fe1.email)
    fe2_headers = _login_headers(api_client, email=fe2.email)
    qi_headers = _login_headers(api_client, email=qi.email)

    # 1. Assign, change, UNCHANGED, and clear across DRAFT/REQUESTED/RESERVED/BLOCKED/READY_TO_START
    for wp in (wp_draft, wp_req, wp_res, wp_blk, wp_ready):
        r1 = api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/assign",
            headers=cs1_headers,
            json={"assigned_engineer_id": str(fe1.id)},
        )
        assert r1.status_code == 200, r1.text
        assert r1.json()["mutation_status"] == "ASSIGNED"
        assert r1.json()["work_package"]["assigned_engineer_id"] == str(fe1.id)
        assert r1.json()["work_package"]["assigned_engineer_name"] == "FE One"

        # Idempotent unchanged call
        r_same = api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/assign",
            headers=pa_headers,
            json={"assigned_engineer_id": str(fe1.id)},
        )
        assert r_same.status_code == 200
        assert r_same.json()["mutation_status"] == "UNCHANGED"

        # PA reassigns to FE2, then CS1 unassigns (null)
        r2 = api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/assign",
            headers=pa_headers,
            json={"assigned_engineer_id": str(fe2.id), "reason": "Crew rotation"},
        )
        assert r2.status_code == 200
        assert r2.json()["previous_assigned_engineer_id"] == str(fe1.id)
        assert r2.json()["assigned_engineer_id"] == str(fe2.id)
        assert r2.json()["work_package"]["assigned_engineer_name"] == "FE Two"

        r_clear = api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/assign",
            headers=cs1_headers,
            json={"assigned_engineer_id": None},
        )
        assert r_clear.status_code == 200
        assert r_clear.json()["mutation_status"] == "UNASSIGNED"
        assert r_clear.json()["work_package"]["assigned_engineer_id"] is None
        assert r_clear.json()["work_package"]["assigned_engineer_name"] is None

    # 2. Locked execution states reject change and clear (null) with 409
    for wp_locked in (wp_prog, wp_ev, wp_insp):
        for target_id in (str(fe2.id), None):
            r_lock = api_client.patch(
                f"/api/v1/projects/{project.id}/work-packages/{wp_locked.id}/assign",
                headers=pa_headers,
                json={"assigned_engineer_id": target_id, "reason": "Attempted override"},
            )
            assert r_lock.status_code == 409
            assert r_lock.json()["error"]["code"] == "ASSIGNMENT_LOCKED_DURING_EXECUTION"

    # 3. Terminal states reject change/clear with 409
    for wp_term in (wp_acc, wp_canc):
        r_term = api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp_term.id}/assign",
            headers=pa_headers,
            json={"assigned_engineer_id": str(fe2.id), "reason": "Late edit"},
        )
        assert r_term.status_code == 409
        assert r_term.json()["error"]["code"] == "ASSIGNMENT_TERMINAL_STATE"

    # 4. REWORK_REQUIRED: null unassignment (409), blank reason (422), valid reassignment succeeds
    r_rw_null = api_client.patch(
        f"/api/v1/projects/{project.id}/work-packages/{wp_rework.id}/assign",
        headers=cs1_headers,
        json={"assigned_engineer_id": None, "reason": "Clear attempt"},
    )
    assert r_rw_null.status_code == 409
    assert r_rw_null.json()["error"]["code"] == "UNASSIGNMENT_PROHIBITED_AFTER_START"

    r_rw_noreason = api_client.patch(
        f"/api/v1/projects/{project.id}/work-packages/{wp_rework.id}/assign",
        headers=cs1_headers,
        json={"assigned_engineer_id": str(fe2.id), "reason": "   "},
    )
    assert r_rw_noreason.status_code == 422
    assert r_rw_noreason.json()["error"]["code"] == "REWORK_REASSIGNMENT_REASON_REQUIRED"

    r_rw_ok = api_client.patch(
        f"/api/v1/projects/{project.id}/work-packages/{wp_rework.id}/assign",
        headers=cs1_headers,
        json={
            "assigned_engineer_id": str(fe2.id),
            "reason": "Original FE unavailable for night shift rework",
        },
    )
    assert r_rw_ok.status_code == 200, r_rw_ok.text
    assert r_rw_ok.json()["previous_assigned_engineer_id"] == str(fe1.id)
    assert r_rw_ok.json()["assigned_engineer_id"] == str(fe2.id)
    assert r_rw_ok.json()["work_package"]["assigned_engineer_name"] == "FE Two"

    rw_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.project_id == project.id,
            AuditEvent.entity_id == str(wp_rework.id),
            AuditEvent.action == "WORK_PACKAGE_ENGINEER_ASSIGNED",
        )
    )
    assert rw_audit is not None
    assert rw_audit.details_json["reason"] == "Original FE unavailable for night shift rework"
    assert rw_audit.details_json["work_package_status"] == "REWORK_REQUIRED"

    # Execution authority transfers cleanly to FE2 after rework reopen -> READY_TO_START
    wp_rework.status = "READY_TO_START"
    db_session.commit()
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_rework.id}/start",
            headers=fe1_headers,
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_rework.id}/start",
            headers=fe2_headers,
        ).status_code
        == 200
    )

    # 5. RBAC & boundary rejections
    assert (
        api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/assign",
            headers=cs2_headers,
            json={"assigned_engineer_id": str(fe1.id)},
        ).status_code
        == 403
    )
    for bad_hdrs in (fe1_headers, qi_headers):
        assert (
            api_client.patch(
                f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/assign",
                headers=bad_hdrs,
                json={"assigned_engineer_id": str(fe1.id)},
            ).status_code
            == 403
        )
    # Cross-project / missing WP -> 404
    assert (
        api_client.patch(
            f"/api/v1/projects/{project.id}/work-packages/{uuid.uuid4()}/assign",
            headers=pa_headers,
            json={"assigned_engineer_id": str(fe1.id)},
        ).status_code
        == 404
    )
    # Archived project -> 409 PROJECT_ARCHIVED
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch = api_client.patch(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/assign",
        headers=pa_headers,
        json={"assigned_engineer_id": str(fe1.id)},
    )
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"


def test_concurrent_engineer_assignments_serialize_under_advisory_lock(
    assign_settings: Settings,
) -> None:
    """Concurrent assignments on the same work package serialize cleanly without lost updates."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []

    try:
        with SessionLocal() as setup:
            pa = _seed_user(
                setup, assign_settings, email=f"pa-conc-{tag}@example.com", name="PA Conc"
            )
            cs = _seed_user(
                setup, assign_settings, email=f"cs-conc-{tag}@example.com", name="CS Conc"
            )
            fe1 = _seed_user(
                setup, assign_settings, email=f"fe1-conc-{tag}@example.com", name="FE Conc 1"
            )
            fe2 = _seed_user(
                setup, assign_settings, email=f"fe2-conc-{tag}@example.com", name="FE Conc 2"
            )
            created_user_ids = [pa.id, cs.id, fe1.id, fe2.id]

            proj = _seed_project(setup, name=f"Conc Assign {tag}", creator=pa)
            created_project_id = proj.id
            c1 = _seed_contractor(setup, project=proj, name=f"Conc Ctr {tag}", added_by=pa)
            created_contractor_id = c1.id

            _assign_role(setup, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(
                setup,
                user=cs,
                project=proj,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=c1,
            )
            _assign_role(
                setup, user=fe1, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
            )
            _assign_role(
                setup, user=fe2, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
            )

            zone = _seed_zone(setup, project=proj, creator=pa, name="Conc Zone")
            cut = _global_activities(setup)["ROAD_CUTTING"]
            wp = WorkPackage(
                project_id=proj.id,
                contractor_id=c1.id,
                work_zone_id=zone.id,
                activity_type_id=cut.id,
                title="Conc Assign WP",
                status="READY_TO_START",
                planned_start_at=datetime(2026, 12, 15, 4, 0, tzinfo=UTC),
                planned_end_at=datetime(2026, 12, 15, 6, 0, tzinfo=UTC),
                created_by=cs.id,
            )
            setup.add(wp)
            setup.commit()
            proj_id, wp_id, pa_id, cs_id, fe1_id, fe2_id = (
                proj.id,
                wp.id,
                pa.id,
                cs.id,
                fe1.id,
                fe2.id,
            )

        barrier = threading.Barrier(2)

        def _assign(actor_id: uuid.UUID, target_fe_id: uuid.UUID) -> uuid.UUID | None:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                actor = s.get(User, actor_id)
                assert actor is not None
                ctx = authz.resolve_project_context(s, user=actor, project_id=proj_id)
                barrier.wait()
                res = svc.assign_engineer(
                    s,
                    auth=ctx,
                    work_package_id=wp_id,
                    payload=WorkPackageAssignEngineerRequest(
                        assigned_engineer_id=target_fe_id,
                        reason=f"Concurrent worker {target_fe_id}",
                    ),
                )
                return res.assigned_engineer_id

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_assign, pa_id, fe1_id)
            f2 = pool.submit(_assign, cs_id, fe2_id)
            out1 = f1.result(timeout=20)
            out2 = f2.result(timeout=20)

        assert {out1, out2} == {fe1_id, fe2_id}

        with SessionLocal() as verify:
            final_wp = verify.get(WorkPackage, wp_id)
            assert final_wp is not None
            events = list(
                verify.scalars(
                    select(AuditEvent)
                    .where(
                        AuditEvent.project_id == proj_id,
                        AuditEvent.entity_id == str(wp_id),
                        AuditEvent.action == "WORK_PACKAGE_ENGINEER_ASSIGNED",
                    )
                    .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
                )
            )
            assert len(events) == 2
            assert (
                str(final_wp.assigned_engineer_id)
                == events[-1].details_json["new_assigned_engineer_id"]
            )
    finally:
        with SessionLocal() as cleanup:
            if created_project_id is not None:
                cleanup.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup.execute(delete(WorkZone).where(WorkZone.project_id == created_project_id))
                cleanup.commit()
                delete_test_audit_events(project_id=created_project_id, user_ids=created_user_ids)
                cleanup.execute(
                    delete(UserProjectRole).where(UserProjectRole.project_id == created_project_id)
                )
                cleanup.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup.execute(delete(Project).where(Project.id == created_project_id))
            if created_contractor_id is not None:
                cleanup.execute(delete(Contractor).where(Contractor.id == created_contractor_id))
            if created_user_ids:
                cleanup.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup.commit()
        engine.dispose()
