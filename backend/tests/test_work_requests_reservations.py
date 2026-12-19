"""Day 9 tests for work requests, 3D PostGIS reservation conflicts, RBAC, audit, and concurrency."""
from __future__ import annotations

import json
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
from app.schemas.work_package import WorkPackageCreateRequest
from app.services.activity_compatibility_service import canonicalize_activity_pair
from app.services.authorization_service import AuthorizationService
from app.services.work_request_service import WorkRequestService
from tests.db_cleanup import delete_test_audit_events

POLY_BASE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}

POLY_TOUCHING_EAST = {
    "type": "Polygon",
    "coordinates": [[[0.01, 0.0], [0.02, 0.0], [0.02, 0.01], [0.01, 0.01], [0.01, 0.0]]],
}

POLY_DISJOINT = {
    "type": "Polygon",
    "coordinates": [[[5.0, 5.0], [5.01, 5.0], [5.01, 5.01], [5.0, 5.01], [5.0, 5.0]]],
}

# Concave L-shape and upper-right square share bounding-box overlap yet zero ST_Intersects!
POLY_L_SHAPE = {
    "type": "Polygon",
    "coordinates": [
        [[0.0, 0.0], [0.03, 0.0], [0.03, 0.01], [0.01, 0.01], [0.01, 0.03], [0.0, 0.03], [0.0, 0.0]]
    ],
}

POLY_NESTED_DISJOINT_IN_BBOX = {
    "type": "Polygon",
    "coordinates": [[[0.02, 0.02], [0.03, 0.02], [0.03, 0.03], [0.02, 0.03], [0.02, 0.02]]],
}


@pytest.fixture()
def day9_settings() -> Settings:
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
def api_client(day9_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=day9_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_user(session: Session, settings: Settings, *, email: str, display_name: str) -> User:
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
        description="Day 9 conflict test project",
        status=status_value,
        created_by=creator.id,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _seed_contractor(
    session: Session,
    *,
    project: Project,
    name: str,
    added_by: User,
    global_status: str = "ACTIVE",
    assoc_active: bool = True,
) -> Contractor:
    contractor = Contractor(name=name, status=global_status)
    session.add(contractor)
    session.flush()
    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=contractor.id,
            is_active=assoc_active,
            added_by_user_id=added_by.id,
        )
    )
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


def _seed_zone(
    session: Session,
    *,
    project: Project,
    creator: User,
    name: str,
    geojson: dict[str, object],
    status_value: str = "ACTIVE",
) -> WorkZone:
    repo = WorkZoneRepository()
    validated = repo.validate_and_normalize_geometry(session, geojson_dict=geojson)
    zone = WorkZone(
        project_id=project.id,
        name=name,
        status=status_value,
        geometry=validated.wkb_element,
        created_by=creator.id,
    )
    session.add(zone)
    session.commit()
    session.refresh(zone)
    return zone


def _set_rule(
    session: Session,
    *,
    project: Project,
    a_id: uuid.UUID,
    b_id: uuid.UUID,
    rule: str,
    actor: User,
    reason: str | None = None,
) -> ActivityCompatibility:
    low_id, high_id = canonicalize_activity_pair(a_id, b_id)
    row = ActivityCompatibility(
        project_id=project.id,
        activity_a_id=low_id,
        activity_b_id=high_id,
        rule=rule,
        reason=reason,
        updated_by=actor.id,
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def _global_activities(session: Session) -> dict[str, ActivityType]:
    rows = list(session.scalars(select(ActivityType).where(ActivityType.project_id.is_(None))))
    return {row.code: row for row in rows}


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# Request validation & snapshot persistence tests
# ---------------------------------------------------------------------------


def test_work_request_validation_and_confirmed_snapshot(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-{tag}@example.com", display_name="PA")
    cs = _seed_user(db_session, day9_settings, email=f"cs-{tag}@example.com", display_name="CS")
    project = _seed_project(db_session, name=f"Val Proj {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"Other Proj {tag}", creator=pa)

    contractor = _seed_contractor(
        db_session, project=project, name=f"Apex {tag}", added_by=pa
    )
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )

    active_zone = _seed_zone(
        db_session, project=project, creator=pa, name="Zone Active", geojson=POLY_BASE
    )
    draft_zone = _seed_zone(
        db_session,
        project=project,
        creator=pa,
        name="Zone Draft",
        geojson=POLY_DISJOINT,
        status_value="DRAFT",
    )
    other_zone = _seed_zone(
        db_session, project=other_project, creator=pa, name="Other Zone", geojson=POLY_BASE
    )

    acts = _global_activities(db_session)
    road_cutting = acts["ROAD_CUTTING"]
    inactive_act = ActivityType(
        project_id=project.id,
        code=f"INACTIVE_{tag}".upper(),
        name="Inactive",
        is_active=False,
    )
    other_act = ActivityType(
        project_id=other_project.id,
        code=f"OTHER_{tag}".upper(),
        name="Other Private",
        is_active=True,
    )
    db_session.add_all([inactive_act, other_act])
    db_session.commit()

    cs_headers = _login_headers(api_client, email=cs.email)

    # 1. Naive timestamps -> 422
    r_naive = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Naive Test",
            "work_zone_id": str(active_zone.id),
            "activity_type_id": str(road_cutting.id),
            "planned_start_at": "2026-12-05T09:00:00",
            "planned_end_at": "2026-12-05T17:00:00",
        },
    )
    assert r_naive.status_code == 422

    # 2. Reversed and equal windows -> 422
    for end_str in ("2026-12-05T08:00:00Z", "2026-12-05T09:00:00Z"):
        r_win = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=cs_headers,
            json={
                "title": "Bad Window",
                "work_zone_id": str(active_zone.id),
                "activity_type_id": str(road_cutting.id),
                "planned_start_at": "2026-12-05T09:00:00Z",
                "planned_end_at": end_str,
            },
        )
        assert r_win.status_code == 422

    # 3. Client-supplied contractor_id rejected (extra="forbid") -> 422
    r_extra = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Spoofed Contractor",
            "contractor_id": str(uuid.uuid4()),
            "work_zone_id": str(active_zone.id),
            "activity_type_id": str(road_cutting.id),
            "planned_start_at": "2026-12-05T09:00:00Z",
            "planned_end_at": "2026-12-05T17:00:00Z",
        },
    )
    assert r_extra.status_code == 422

    # 4. Missing or cross-project work zone -> 404 concealed
    for bad_zone_id in (uuid.uuid4(), other_zone.id):
        r_wz = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=cs_headers,
            json={
                "title": "Bad Zone",
                "work_zone_id": str(bad_zone_id),
                "activity_type_id": str(road_cutting.id),
                "planned_start_at": "2026-12-05T09:00:00Z",
                "planned_end_at": "2026-12-05T17:00:00Z",
            },
        )
        assert r_wz.status_code == 404
        assert r_wz.json()["error"]["code"] == "WORK_ZONE_NOT_FOUND"

    # 5. Inactive (DRAFT) work zone -> 409 WORK_ZONE_NOT_ACTIVE
    r_draft = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Draft Zone Attempt",
            "work_zone_id": str(draft_zone.id),
            "activity_type_id": str(road_cutting.id),
            "planned_start_at": "2026-12-05T09:00:00Z",
            "planned_end_at": "2026-12-05T17:00:00Z",
        },
    )
    assert r_draft.status_code == 409
    assert r_draft.json()["error"]["code"] == "WORK_ZONE_NOT_ACTIVE"

    # 6. Inactive activity -> 422; nonexistent or cross-project activity -> 404
    r_inact_act = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Inactive Activity",
            "work_zone_id": str(active_zone.id),
            "activity_type_id": str(inactive_act.id),
            "planned_start_at": "2026-12-05T09:00:00Z",
            "planned_end_at": "2026-12-05T17:00:00Z",
        },
    )
    assert r_inact_act.status_code == 422
    assert r_inact_act.json()["error"]["code"] == "ACTIVITY_INACTIVE"

    for bad_act_id in (uuid.uuid4(), other_act.id):
        r_bad_act = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=cs_headers,
            json={
                "title": "Missing Activity",
                "work_zone_id": str(active_zone.id),
                "activity_type_id": str(bad_act_id),
                "planned_start_at": "2026-12-05T09:00:00Z",
                "planned_end_at": "2026-12-05T17:00:00Z",
            },
        )
        assert r_bad_act.status_code == 404
        assert r_bad_act.json()["error"]["code"] == "ACTIVITY_NOT_FOUND"

    # Confirm zero work packages or reservations were created by rejected validations
    assert (
        db_session.scalar(select(WorkPackage).where(WorkPackage.project_id == project.id))
        is None
    )
    assert (
        db_session.scalar(select(Reservation).where(Reservation.project_id == project.id))
        is None
    )

    # 7. Valid request using package_title alias and offset timezone -> UTC RESERVED + CONFIRMED
    r_ok = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers={**cs_headers, "X-Request-ID": f"req-ok-{tag}"},
        json={
            "package_title": "WP-NQ04-CUT-001",
            "work_zone_id": str(active_zone.id),
            "activity_type_id": str(road_cutting.id),
            "planned_start_at": "2026-12-05T14:30:00+05:30",
            "planned_end_at": "2026-12-05T17:00:00Z",
        },
    )
    assert r_ok.status_code == 201
    body = r_ok.json()
    assert body["work_package"]["status"] == "READY_TO_START"
    assert body["work_package"]["title"] == "WP-NQ04-CUT-001"
    assert body["work_package"]["contractor_id"] == str(contractor.id)
    assert body["work_package"]["planned_start_at"].startswith("2026-12-05T09:00:00")
    assert body["reservation"]["status"] == "CONFIRMED"
    assert body["conflict_check"] == {"outcome": "CLEAR", "reason_code": None, "conflicts": []}

    # Verify DB PostGIS geometry snapshot has SRID 4326 and MultiPolygon matching zone
    res_geom_check = db_session.execute(
        text(
            "SELECT ST_SRID(reserved_geometry), GeometryType(reserved_geometry), "
            "ST_IsValid(reserved_geometry), ST_Equals(reserved_geometry, ("
            "  SELECT geometry FROM work_zones WHERE id = :zid"
            ")) FROM reservations WHERE id = :rid"
        ),
        {"zid": active_zone.id, "rid": uuid.UUID(body["reservation"]["id"])},
    ).one()
    assert res_geom_check == (4326, "MULTIPOLYGON", True, True)

    # Verify atomic audit events (no large raw geometry dumped in details)
    audits = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == project.id)
            .order_by(AuditEvent.occurred_at.asc())
        )
    )
    assert [a.action for a in audits] == [
        "WORK_PACKAGE_REQUESTED",
        "RESERVATION_CONFIRMED",
        "WORK_PACKAGE_READY_TO_START",
    ]
    assert audits[0].request_id == f"req-ok-{tag}"
    assert "coordinates" not in json.dumps(audits[1].details_json)


def test_inactive_contractor_and_missing_association_rejected(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-ci-{tag}@example.com", display_name="PA")
    cs1 = _seed_user(db_session, day9_settings, email=f"cs1-{tag}@example.com", display_name="CS1")
    cs2 = _seed_user(db_session, day9_settings, email=f"cs2-{tag}@example.com", display_name="CS2")
    project = _seed_project(db_session, name=f"Contractor Gate {tag}", creator=pa)

    c_inactive_global = _seed_contractor(
        db_session,
        project=project,
        name=f"Inactive Global {tag}",
        added_by=pa,
        global_status="INACTIVE",
        assoc_active=True,
    )
    c_inactive_assoc = _seed_contractor(
        db_session,
        project=project,
        name=f"Unlinked Assoc {tag}",
        added_by=pa,
        global_status="ACTIVE",
        assoc_active=False,
    )
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c_inactive_global,
    )
    _assign_role(
        db_session,
        user=cs2,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c_inactive_assoc,
    )

    zone = _seed_zone(db_session, project=project, creator=pa, name="Zone A", geojson=POLY_BASE)
    road_cutting = _global_activities(db_session)["ROAD_CUTTING"]

    for user, expected_code in (
        (cs1, "CONTRACTOR_INACTIVE"),
        (cs2, "CONTRACTOR_ASSOCIATION_INACTIVE"),
    ):
        headers = _login_headers(api_client, email=user.email)
        resp = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=headers,
            json={
                "title": "Blocked Contractor",
                "work_zone_id": str(zone.id),
                "activity_type_id": str(road_cutting.id),
                "planned_start_at": "2026-12-05T09:00:00Z",
                "planned_end_at": "2026-12-05T11:00:00Z",
            },
        )
        assert resp.status_code == 403
        assert resp.json()["error"]["code"] == expected_code


# ---------------------------------------------------------------------------
# 3D Conflict engine scenarios
# ---------------------------------------------------------------------------


def test_conflict_engine_all_three_dimensions_boundaries_unconfigured_cancelled_and_multi(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-eng-{tag}@example.com", display_name="PA")
    cs1 = _seed_user(
        db_session, day9_settings, email=f"cs1-eng-{tag}@example.com", display_name="CS1"
    )
    cs2 = _seed_user(
        db_session, day9_settings, email=f"cs2-eng-{tag}@example.com", display_name="CS2"
    )
    project = _seed_project(db_session, name=f"Engine Proj {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"External Proj {tag}", creator=pa)

    c1 = _seed_contractor(db_session, project=project, name=f"C1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2 {tag}", added_by=pa)
    c_ext = _seed_contractor(db_session, project=other_project, name=f"Cext {tag}", added_by=pa)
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
        db_session,
        user=cs1,
        project=other_project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c_ext,
    )

    z_base = _seed_zone(
        db_session, project=project, creator=pa, name="Zone Base", geojson=POLY_BASE
    )
    z_touch = _seed_zone(
        db_session, project=project, creator=pa, name="Zone East Touch", geojson=POLY_TOUCHING_EAST
    )
    z_disjoint = _seed_zone(
        db_session, project=project, creator=pa, name="Zone Far", geojson=POLY_DISJOINT
    )
    z_l = _seed_zone(db_session, project=project, creator=pa, name="Zone L", geojson=POLY_L_SHAPE)
    z_l_disjoint = _seed_zone(
        db_session,
        project=project,
        creator=pa,
        name="Zone L Corner",
        geojson=POLY_NESTED_DISJOINT_IN_BBOX,
    )
    z_ext = _seed_zone(
        db_session, project=other_project, creator=pa, name="Zone Ext", geojson=POLY_BASE
    )

    acts = _global_activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    restore = acts["ROAD_RESTORATION"]

    # Configure: cut+cut = INCOMPATIBLE; cut+cable = COMPATIBLE; cut+restore = UNCONFIGURED!
    _set_rule(
        db_session,
        project=project,
        a_id=cut.id,
        b_id=cut.id,
        rule="INCOMPATIBLE",
        actor=pa,
        reason="Duplicate overlapping road cutting",
    )
    _set_rule(
        db_session,
        project=project,
        a_id=cut.id,
        b_id=cable.id,
        rule="COMPATIBLE",
        actor=pa,
        reason="Split utility trench allowed",
    )
    _set_rule(
        db_session,
        project=project,
        a_id=cable.id,
        b_id=cable.id,
        rule="COMPATIBLE",
        actor=pa,
    )

    cs1_headers = _login_headers(api_client, email=cs1.email)
    cs2_headers = _login_headers(api_client, email=cs2.email)

    # External reservation overlapping POLY_BASE at 09:00-11:00 must never affect Project A.
    ext_wp = api_client.post(
        f"/api/v1/projects/{other_project.id}/work-packages",
        headers=cs1_headers,
        json={
            "title": "External Cutting",
            "work_zone_id": str(z_ext.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T11:00:00Z",
        },
    )
    assert ext_wp.status_code == 201

    # Seed primary CONFIRMED reservation in Project A: z_base, cut, 09:00-11:00Z
    r_seed = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs1_headers,
        json={
            "title": "Primary Cut",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T11:00:00Z",
        },
    )
    assert r_seed.status_code == 201
    primary_res_id = r_seed.json()["reservation"]["id"]

    # Seed a CANCELLED reservation on z_base at 13:00-15:00Z -> must be IGNORED!
    cancelled_wp = WorkPackage(
        project_id=project.id,
        contractor_id=c1.id,
        work_zone_id=z_base.id,
        activity_type_id=cut.id,
        title="Cancelled WP",
        status="CANCELLED",
        planned_start_at="2026-12-06T13:00:00Z",
        planned_end_at="2026-12-06T15:00:00Z",
        created_by=cs1.id,
    )
    db_session.add(cancelled_wp)
    db_session.flush()
    db_session.add(
        Reservation(
            project_id=project.id,
            work_package_id=cancelled_wp.id,
            work_zone_id=z_base.id,
            activity_type_id=cut.id,
            reserved_geometry=z_base.geometry,
            start_at=cancelled_wp.planned_start_at,
            end_at=cancelled_wp.planned_end_at,
            status="CANCELLED",
            cancellation_reason="Rescheduled away",
            created_by=cs1.id,
        )
    )
    db_session.commit()

    # 1. Spatial + time overlap + INCOMPATIBLE -> BLOCKED (REQUESTED, no reservation)
    r_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Blocked Same Cut",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T10:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_blocked.status_code == 201
    b_body = r_blocked.json()
    assert b_body["work_package"]["status"] == "REQUESTED"
    assert b_body["reservation"] is None
    assert b_body["conflict_check"]["outcome"] == "BLOCKED"
    assert b_body["conflict_check"]["reason_code"] == "ACTIVITY_INCOMPATIBILITY"
    assert len(b_body["conflict_check"]["conflicts"]) == 1
    assert b_body["conflict_check"]["conflicts"][0]["reservation_id"] == primary_res_id

    # Repeating the blocked submission must NEVER bypass conflict check
    r_blocked_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Blocked Repeat",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T10:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_blocked_repeat.status_code == 201
    assert r_blocked_repeat.json()["work_package"]["status"] == "REQUESTED"
    assert r_blocked_repeat.json()["reservation"] is None

    # 2. Boundary-touching geometry + time overlap + INCOMPATIBLE -> BLOCKED (ST_Intersects!)
    r_touch_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Boundary Touch Cut",
            "work_zone_id": str(z_touch.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:30:00Z",
            "planned_end_at": "2026-12-06T10:30:00Z",
        },
    )
    assert r_touch_blocked.status_code == 201
    assert r_touch_blocked.json()["work_package"]["status"] == "REQUESTED"
    assert r_touch_blocked.json()["conflict_check"]["reason_code"] == "ACTIVITY_INCOMPATIBILITY"

    # 3. Unconfigured compatibility rule during overlap -> fail closed (ACTIVITY_RULE_UNCONFIGURED)
    r_unconf = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Unconfigured Restore",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(restore.id),
            "planned_start_at": "2026-12-06T09:30:00Z",
            "planned_end_at": "2026-12-06T10:30:00Z",
        },
    )
    assert r_unconf.status_code == 201
    u_body = r_unconf.json()
    assert u_body["work_package"]["status"] == "REQUESTED"
    assert u_body["reservation"] is None
    assert u_body["conflict_check"]["outcome"] == "BLOCKED"
    assert u_body["conflict_check"]["reason_code"] == "ACTIVITY_RULE_UNCONFIGURED"
    assert u_body["conflict_check"]["conflicts"][0]["reason_code"] == "ACTIVITY_RULE_UNCONFIGURED"
    assert u_body["conflict_check"]["conflicts"][0]["compatibility_rule"] is None

    # 4. Spatial + time overlap + COMPATIBLE -> ALLOWED
    r_compat = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Compatible Cable",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T11:00:00Z",
        },
    )
    assert r_compat.status_code == 201
    assert r_compat.json()["work_package"]["status"] == "READY_TO_START"
    assert r_compat.json()["reservation"]["status"] == "CONFIRMED"
    compat_res_id = r_compat.json()["reservation"]["id"]

    # 5. Exact end/start boundary [11:00, 13:00) on same zone with INCOMPATIBLE -> ALLOWED
    r_adj = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Adjacent Slot Cut",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T11:00:00Z",
            "planned_end_at": "2026-12-06T13:00:00Z",
        },
    )
    assert r_adj.status_code == 201
    assert r_adj.json()["work_package"]["status"] == "READY_TO_START"

    # 6. Cancelled reservation slot [13:00, 15:00) -> ALLOWED (cancelled ignored)
    r_canc = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Over Cancelled Cut",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T13:00:00Z",
            "planned_end_at": "2026-12-06T15:00:00Z",
        },
    )
    assert r_canc.status_code == 201
    assert r_canc.json()["work_package"]["status"] == "READY_TO_START"

    # 7. Time overlap without spatial intersection -> ALLOWED (far + overlapping-bbox L-corner)
    r_disjoint = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Disjoint Far Cut",
            "work_zone_id": str(z_disjoint.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T11:00:00Z",
        },
    )
    assert r_disjoint.status_code == 201
    assert r_disjoint.json()["work_package"]["status"] == "READY_TO_START"

    r_l1 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs1_headers,
        json={
            "title": "Concave L Cut",
            "work_zone_id": str(z_l.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-07T09:00:00Z",
            "planned_end_at": "2026-12-07T11:00:00Z",
        },
    )
    assert r_l1.status_code == 201
    r_l2 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Disjoint Inside L BBox",
            "work_zone_id": str(z_l_disjoint.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-07T09:00:00Z",
            "planned_end_at": "2026-12-07T11:00:00Z",
        },
    )
    assert r_l2.status_code == 201
    assert r_l2.json()["work_package"]["status"] == "READY_TO_START"

    # 8. Multiple simultaneous conflicts -> ALL relevant conflicts returned
    # At 09:00-11:00 on z_base we currently have primary_res (cut) and compat_res (cable).
    # For RESTORATION (restore+cut=UNCONFIGURED, restore+cable=UNCONFIGURED), BOTH conflict!
    r_multi = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Multi Conflict Restore",
            "work_zone_id": str(z_base.id),
            "activity_type_id": str(restore.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T11:00:00Z",
        },
    )
    assert r_multi.status_code == 201
    multi_conflicts = r_multi.json()["conflict_check"]["conflicts"]
    assert {c["reservation_id"] for c in multi_conflicts} == {primary_res_id, compat_res_id}


# ---------------------------------------------------------------------------
# RBAC, contractor isolation, archived project, and read scope tests
# ---------------------------------------------------------------------------


def test_rbac_contractor_isolation_and_archived_project(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-r-{tag}@example.com", display_name="PA")
    cs1 = _seed_user(
        db_session, day9_settings, email=f"cs1-r-{tag}@example.com", display_name="CS1"
    )
    cs2 = _seed_user(
        db_session, day9_settings, email=f"cs2-r-{tag}@example.com", display_name="CS2"
    )
    fe = _seed_user(db_session, day9_settings, email=f"fe-r-{tag}@example.com", display_name="FE")
    qi = _seed_user(db_session, day9_settings, email=f"qi-r-{tag}@example.com", display_name="QI")
    outsider = _seed_user(
        db_session, day9_settings, email=f"out-r-{tag}@example.com", display_name="Outsider"
    )

    project = _seed_project(db_session, name=f"RBAC WP {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"Other WP {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"C1r {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2r {tag}", added_by=pa)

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
        db_session, user=fe, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    zone = _seed_zone(db_session, project=project, creator=pa, name="Zone R", geojson=POLY_BASE)
    cut = _global_activities(db_session)["ROAD_CUTTING"]
    valid_payload = {
        "title": "Scoped WP",
        "work_zone_id": str(zone.id),
        "activity_type_id": str(cut.id),
        "planned_start_at": "2026-12-08T09:00:00Z",
        "planned_end_at": "2026-12-08T11:00:00Z",
    }

    # Unauthenticated -> 401
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages", json=valid_payload
        ).status_code
        == 401
    )

    pa_headers = _login_headers(api_client, email=pa.email)
    cs1_headers = _login_headers(api_client, email=cs1.email)
    cs2_headers = _login_headers(api_client, email=cs2.email)
    fe_headers = _login_headers(api_client, email=fe.email)
    qi_headers = _login_headers(api_client, email=qi.email)
    out_headers = _login_headers(api_client, email=outsider.email)

    # Non-member -> 403 PROJECT_ACCESS_DENIED
    r_out = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages", headers=out_headers, json=valid_payload
    )
    assert r_out.status_code == 403
    assert r_out.json()["error"]["code"] == "PROJECT_ACCESS_DENIED"

    # Non-supervisor roles (PA, FE, QI) -> 403 INSUFFICIENT_PROJECT_ROLE
    for h in (pa_headers, fe_headers, qi_headers):
        r_denied = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages", headers=h, json=valid_payload
        )
        assert r_denied.status_code == 403
        assert r_denied.json()["error"]["code"] == "INSUFFICIENT_PROJECT_ROLE"

    # CS1 submits valid request -> belongs strictly to C1
    r_cs1 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages", headers=cs1_headers, json=valid_payload
    )
    assert r_cs1.status_code == 201
    wp1_id = r_cs1.json()["work_package"]["id"]

    # CS2 (different contractor) cannot read WP1 -> 403; FE unassigned cannot read -> 403
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp1_id}", headers=cs2_headers
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp1_id}", headers=fe_headers
        ).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages", headers=cs2_headers
        ).json()["total"]
        == 0
    )

    # PA & QI & owning CS1 can view WP1; all 4 project roles can list project reservations
    for h in (pa_headers, qi_headers, cs1_headers):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/work-packages/{wp1_id}", headers=h
            ).status_code
            == 200
        )
    for h in (pa_headers, cs1_headers, cs2_headers, fe_headers, qi_headers):
        res_list = api_client.get(
            f"/api/v1/projects/{project.id}/reservations?status=CONFIRMED", headers=h
        )
        assert res_list.status_code == 200
        assert res_list.json()["total"] == 1
    assert (
        api_client.get(
            f"/api/v1/projects/{other_project.id}/reservations", headers=out_headers
        ).json()["total"]
        == 0
    )

    # Cross-project WP lookup returns 404
    assert (
        api_client.get(
            f"/api/v1/projects/{other_project.id}/work-packages/{wp1_id}", headers=out_headers
        ).status_code
        == 404
    )

    # Archived project rejects new work-package submissions with 409 PROJECT_ARCHIVED
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages", headers=cs1_headers, json=valid_payload
    )
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"


# ---------------------------------------------------------------------------
# Concurrent two-session PostgreSQL advisory lock safety test
# ---------------------------------------------------------------------------


def test_concurrent_incompatible_submissions_allow_strictly_one_confirmed_reservation(
    day9_settings: Settings,
) -> None:
    """Two independent PostgreSQL sessions racing for the same slot confirm strictly one."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_ids: list[uuid.UUID] = []
    created_user_ids: list[uuid.UUID] = []

    try:
        with SessionLocal() as seed_session:
            pa = _seed_user(
                seed_session, day9_settings, email=f"pa-race-{tag}@example.com", display_name="PA"
            )
            cs1 = _seed_user(
                seed_session, day9_settings, email=f"cs1-race-{tag}@example.com", display_name="CS1"
            )
            cs2 = _seed_user(
                seed_session, day9_settings, email=f"cs2-race-{tag}@example.com", display_name="CS2"
            )
            created_user_ids = [pa.id, cs1.id, cs2.id]

            project = _seed_project(seed_session, name=f"Race Res {tag}", creator=pa)
            created_project_id = project.id

            c1 = _seed_contractor(seed_session, project=project, name=f"RC1 {tag}", added_by=pa)
            c2 = _seed_contractor(seed_session, project=project, name=f"RC2 {tag}", added_by=pa)
            created_contractor_ids = [c1.id, c2.id]

            _assign_role(
                seed_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR
            )
            _assign_role(
                seed_session,
                user=cs1,
                project=project,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=c1,
            )
            _assign_role(
                seed_session,
                user=cs2,
                project=project,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=c2,
            )

            zone = _seed_zone(
                seed_session, project=project, creator=pa, name="Race Zone", geojson=POLY_BASE
            )
            cut = _global_activities(seed_session)["ROAD_CUTTING"]
            _set_rule(
                seed_session,
                project=project,
                a_id=cut.id,
                b_id=cut.id,
                rule="INCOMPATIBLE",
                actor=pa,
                reason="Concurrent cutting blocked",
            )
            zone_id = zone.id
            act_id = cut.id

        barrier = threading.Barrier(2)

        def _worker(user_id: uuid.UUID, title: str) -> tuple[str, str, str]:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as worker_session:
                user = worker_session.get(User, user_id)
                assert user is not None
                auth = authz.resolve_project_context(
                    worker_session,
                    user=user,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_roles=(RoleCode.CONTRACTOR_SUPERVISOR,),
                )
                payload = WorkPackageCreateRequest.model_validate(
                    {
                        "title": title,
                        "work_zone_id": zone_id,
                        "activity_type_id": act_id,
                        "planned_start_at": "2026-12-09T09:00:00Z",
                        "planned_end_at": "2026-12-09T11:00:00Z",
                    }
                )
                barrier.wait(timeout=5)
                res = svc.submit_work_request(worker_session, auth=auth, payload=payload)
                return (
                    res.conflict_check.outcome,
                    res.work_package.status,
                    "HAS_RES" if res.reservation is not None else "NO_RES",
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker, created_user_ids[1], "Concurrent WP 1")
            f2 = pool.submit(_worker, created_user_ids[2], "Concurrent WP 2")
            outcomes = sorted([f1.result(timeout=15), f2.result(timeout=15)])

        assert outcomes == [
            ("BLOCKED", "REQUESTED", "NO_RES"),
            ("CLEAR", "READY_TO_START", "HAS_RES"),
        ]

        with SessionLocal() as verify_session:
            confirmed = list(
                verify_session.scalars(
                    select(Reservation).where(
                        Reservation.project_id == created_project_id,
                        Reservation.status == "CONFIRMED",
                    )
                )
            )
            assert len(confirmed) == 1
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(WorkZone).where(WorkZone.project_id == created_project_id)
                )
                cleanup_session.commit()
                delete_test_audit_events(project_id=created_project_id)
                cleanup_session.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(Project).where(Project.id == created_project_id)
                )
            if created_contractor_ids:
                cleanup_session.execute(
                    delete(Contractor).where(Contractor.id.in_(created_contractor_ids))
                )
            if created_user_ids:
                cleanup_session.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup_session.commit()
        engine.dispose()



def test_additional_edge_cases_zone_states_preceding_adjacent_deactivated_existing_and_fe_scope(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-e-{tag}@example.com", display_name="PA")
    cs = _seed_user(db_session, day9_settings, email=f"cs-e-{tag}@example.com", display_name="CS")
    fe = _seed_user(db_session, day9_settings, email=f"fe-e-{tag}@example.com", display_name="FE")
    project = _seed_project(db_session, name=f"Edge Proj {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"EdgeC {tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )

    z_active = _seed_zone(
        db_session, project=project, creator=pa, name="Active Z", geojson=POLY_BASE
    )
    z_suspended = _seed_zone(
        db_session,
        project=project,
        creator=pa,
        name="Suspended Z",
        geojson=POLY_DISJOINT,
        status_value="SUSPENDED",
    )
    z_archived = _seed_zone(
        db_session,
        project=project,
        creator=pa,
        name="Archived Z",
        geojson=POLY_TOUCHING_EAST,
        status_value="ARCHIVED",
    )

    cut = _global_activities(db_session)["ROAD_CUTTING"]
    proj_act = ActivityType(
        project_id=project.id,
        code=f"TEMP_ACT_{tag}".upper(),
        name="Temp Project Activity",
        is_active=True,
    )
    db_session.add(proj_act)
    db_session.commit()
    db_session.refresh(proj_act)

    _set_rule(
        db_session,
        project=project,
        a_id=cut.id,
        b_id=cut.id,
        rule="INCOMPATIBLE",
        actor=pa,
    )
    _set_rule(
        db_session,
        project=project,
        a_id=cut.id,
        b_id=proj_act.id,
        rule="INCOMPATIBLE",
        actor=pa,
    )

    cs_headers = _login_headers(api_client, email=cs.email)
    fe_headers = _login_headers(api_client, email=fe.email)

    # 1. SUSPENDED and ARCHIVED zones rejected with 409 WORK_ZONE_NOT_ACTIVE
    for z in (z_suspended, z_archived):
        resp = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages",
            headers=cs_headers,
            json={
                "title": "Non-active zone",
                "work_zone_id": str(z.id),
                "activity_type_id": str(cut.id),
                "planned_start_at": "2026-12-10T09:00:00Z",
                "planned_end_at": "2026-12-10T11:00:00Z",
            },
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "WORK_ZONE_NOT_ACTIVE"

    # 2. Seed reservation at [09:00, 11:00) using proj_act, then deactivate proj_act
    r_first = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Existing Temp Activity WP",
            "work_zone_id": str(z_active.id),
            "activity_type_id": str(proj_act.id),
            "planned_start_at": "2026-12-10T09:00:00Z",
            "planned_end_at": "2026-12-10T11:00:00Z",
        },
    )
    assert r_first.status_code == 201
    wp1_id = uuid.UUID(r_first.json()["work_package"]["id"])

    proj_act.is_active = False
    db_session.commit()

    # Preceding adjacent [07:00, 09:00) -> CLEAR
    r_before = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Preceding Slot",
            "work_zone_id": str(z_active.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-10T07:00:00Z",
            "planned_end_at": "2026-12-10T09:00:00Z",
        },
    )
    assert r_before.status_code == 201
    assert r_before.json()["work_package"]["status"] == "READY_TO_START"

    # Overlapping [09:30, 10:30) with active `cut` resolves rule against deactivated `proj_act`
    r_over_deact = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "Over Deactivated Activity",
            "work_zone_id": str(z_active.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-10T09:30:00Z",
            "planned_end_at": "2026-12-10T10:30:00Z",
        },
    )
    assert r_over_deact.status_code == 201
    assert r_over_deact.json()["work_package"]["status"] == "REQUESTED"
    assert r_over_deact.json()["conflict_check"]["reason_code"] == "ACTIVITY_INCOMPATIBILITY"

    # 3. FE list returns 0 when unassigned, then 1 & 200 detail once assigned
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages", headers=fe_headers
        ).json()["total"]
        == 0
    )
    wp_row = db_session.get(WorkPackage, wp1_id)
    assert wp_row is not None
    wp_row.assigned_engineer_id = fe.id
    db_session.commit()

    fe_list = api_client.get(f"/api/v1/projects/{project.id}/work-packages", headers=fe_headers)
    assert fe_list.status_code == 200
    assert fe_list.json()["total"] == 1
    assert fe_list.json()["items"][0]["id"] == str(wp1_id)
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp1_id}", headers=fe_headers
        ).status_code
        == 200
    )


def test_atomic_rollback_when_audit_write_fails(
    db_connection: Connection,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-rb-{tag}@example.com", display_name="PA")
    cs = _seed_user(db_session, day9_settings, email=f"cs-rb-{tag}@example.com", display_name="CS")
    project = _seed_project(db_session, name=f"Rollback Proj {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"RBC {tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    zone = _seed_zone(db_session, project=project, creator=pa, name="RB Zone", geojson=POLY_BASE)
    cut = _global_activities(db_session)["ROAD_CUTTING"]

    class _FailingAuditRepo:
        def create_event(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Simulated audit write failure")

    auth = AuthorizationService().resolve_project_context(
        db_session,
        user=cs,
        project_id=project.id,
        required_roles=(RoleCode.CONTRACTOR_SUPERVISOR,),
    )
    svc = WorkRequestService(audit_repo=_FailingAuditRepo())  # type: ignore[arg-type]
    payload = WorkPackageCreateRequest.model_validate(
        {
            "title": "Should Rollback",
            "work_zone_id": zone.id,
            "activity_type_id": cut.id,
            "planned_start_at": "2026-12-11T09:00:00Z",
            "planned_end_at": "2026-12-11T11:00:00Z",
        }
    )

    sp = db_connection.begin_nested()
    with pytest.raises(RuntimeError, match="Simulated audit write failure"):
        svc.submit_work_request(db_session, auth=auth, payload=payload)
    sp.rollback()

    assert (
        db_session.scalar(select(WorkPackage).where(WorkPackage.project_id == project.id))
        is None
    )
    assert (
        db_session.scalar(select(Reservation).where(Reservation.project_id == project.id))
        is None
    )


def test_reserve_existing_requested_work_package_recovers_after_conflict_without_duplicate(
    api_client: TestClient,
    db_session: Session,
    day9_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day9_settings, email=f"pa-rec-{tag}@example.com", display_name="PA")
    cs1 = _seed_user(
        db_session, day9_settings, email=f"cs1-rec-{tag}@example.com", display_name="CS1"
    )
    cs2 = _seed_user(
        db_session, day9_settings, email=f"cs2-rec-{tag}@example.com", display_name="CS2"
    )
    fe = _seed_user(db_session, day9_settings, email=f"fe-rec-{tag}@example.com", display_name="FE")

    project = _seed_project(db_session, name=f"Recovery Proj {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"Rec C1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"Rec C2 {tag}", added_by=pa)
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
        db_session,
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )

    zone_a = _seed_zone(
        db_session, project=project, creator=pa, name="Zone A", geojson=POLY_BASE
    )
    zone_b = _seed_zone(
        db_session, project=project, creator=pa, name="Zone B", geojson=POLY_DISJOINT
    )
    acts = _global_activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    _set_rule(
        db_session,
        project=project,
        a_id=cut.id,
        b_id=cable.id,
        rule="INCOMPATIBLE",
        actor=pa,
    )

    cs1_headers = _login_headers(api_client, email=f"cs1-rec-{tag}@example.com")
    cs2_headers = _login_headers(api_client, email=f"cs2-rec-{tag}@example.com")
    pa_headers = _login_headers(api_client, email=f"pa-rec-{tag}@example.com")
    fe_headers = _login_headers(api_client, email=f"fe-rec-{tag}@example.com")

    # Occupy Zone A from 09:00 to 12:00 UTC with C2
    occupied = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs2_headers,
        json={
            "title": "Existing Zone A Booking",
            "work_zone_id": str(zone_a.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-20T09:00:00Z",
            "planned_end_at": "2026-12-20T12:00:00Z",
        },
    )
    assert occupied.status_code == 201
    assert occupied.json()["reservation"]["status"] == "CONFIRMED"

    # C1 requests overlapping slot -> creates REQUESTED package with reservation=None
    blocked_req = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs1_headers,
        json={
            "title": "C1 Cable Laying",
            "work_zone_id": str(zone_a.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-20T10:00:00Z",
            "planned_end_at": "2026-12-20T13:00:00Z",
        },
    )
    assert blocked_req.status_code == 201
    blocked_body = blocked_req.json()
    requested_wp_id = blocked_body["work_package"]["id"]
    assert blocked_body["work_package"]["status"] == "REQUESTED"
    assert blocked_body["reservation"] is None
    assert blocked_body["conflict_check"]["outcome"] == "BLOCKED"

    # Unauthorized roles & cross-contractor supervisor cannot reserve on this package
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
            headers=cs2_headers,
            json={
                "planned_start_at": "2026-12-20T13:00:00Z",
                "planned_end_at": "2026-12-20T16:00:00Z",
            },
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
            headers=pa_headers,
            json={
                "planned_start_at": "2026-12-20T13:00:00Z",
                "planned_end_at": "2026-12-20T16:00:00Z",
            },
        ).status_code
        == 403
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
            headers=fe_headers,
            json={
                "planned_start_at": "2026-12-20T13:00:00Z",
                "planned_end_at": "2026-12-20T16:00:00Z",
            },
        ).status_code
        == 403
    )

    # Attempting to change zone or activity context is rejected 409
    mismatch = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
        headers=cs1_headers,
        json={
            "work_zone_id": str(zone_b.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-20T13:00:00Z",
            "planned_end_at": "2026-12-20T16:00:00Z",
        },
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["error"]["code"] == "WORK_PACKAGE_CONTEXT_MISMATCH"

    # Retrying with another still-overlapping slot stays REQUESTED with reservation=None
    still_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
        headers=cs1_headers,
        json={
            "work_zone_id": str(zone_a.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-20T11:30:00Z",
            "planned_end_at": "2026-12-20T14:00:00Z",
        },
    )
    assert still_blocked.status_code == 200
    assert still_blocked.json()["work_package"]["id"] == requested_wp_id
    assert still_blocked.json()["work_package"]["status"] == "REQUESTED"
    assert still_blocked.json()["reservation"] is None
    assert still_blocked.json()["conflict_check"]["outcome"] == "BLOCKED"

    # Reserving clear post-12:00 slot attaches CONFIRMED reservation to SAME package
    recovered = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
        headers=cs1_headers,
        json={
            "work_zone_id": str(zone_a.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-20T12:00:00Z",
            "planned_end_at": "2026-12-20T15:00:00Z",
        },
    )
    assert recovered.status_code == 200
    rec_body = recovered.json()
    assert rec_body["work_package"]["id"] == requested_wp_id
    assert rec_body["work_package"]["status"] == "READY_TO_START"
    assert rec_body["work_package"]["planned_start_at"] == "2026-12-20T12:00:00Z"
    assert rec_body["work_package"]["planned_end_at"] == "2026-12-20T15:00:00Z"
    assert rec_body["reservation"] is not None
    assert rec_body["reservation"]["work_package_id"] == requested_wp_id
    assert rec_body["reservation"]["status"] == "CONFIRMED"
    assert rec_body["conflict_check"]["outcome"] == "CLEAR"

    # Verify zero duplicate packages were created (only C2 booking + C1 recovered package)
    wp_list = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages", headers=pa_headers
    ).json()
    assert wp_list["total"] == 2

    # Already-reserved package rejects duplicate reservation attempt with 409
    duplicate_attempt = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{requested_wp_id}/reservation",
        headers=cs1_headers,
        json={
            "planned_start_at": "2026-12-20T16:00:00Z",
            "planned_end_at": "2026-12-20T18:00:00Z",
        },
    )
    assert duplicate_attempt.status_code == 409
    assert duplicate_attempt.json()["error"]["code"] == "WORK_PACKAGE_ALREADY_RESERVED"

    events = list(
        db_session.scalars(select(AuditEvent).where(AuditEvent.project_id == project.id))
    )
    assert any(
        e.action == "RESERVATION_CONFIRMED"
        and e.details_json.get("existing_work_package_recovery") is True
        for e in events
    )
