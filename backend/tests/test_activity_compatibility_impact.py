"""Tests for Task 1.3: Activity compatibility overlap impact assessment & 3D regression."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, create_engine, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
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

TEST_PASSWORD = "CompatImpact!12345"

POLY_OVERLAP_A = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.210, 13.060],
            [80.214, 13.060],
            [80.214, 13.064],
            [80.210, 13.064],
            [80.210, 13.060],
        ]
    ],
}

POLY_DISJOINT_B = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.250, 13.090],
            [80.254, 13.090],
            [80.254, 13.094],
            [80.250, 13.094],
            [80.250, 13.090],
        ]
    ],
}


@pytest.fixture(scope="module")
def compat_impact_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="task13-compat-impact-test-secret-key-32",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        VISION_ENABLED=False,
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
    compat_impact_settings: Settings,
) -> Generator[TestClient]:
    app = create_app(compat_impact_settings)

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


def _seed_project(session: Session, *, name: str, creator: User) -> Project:
    p = Project(
        name=name,
        description="Task 1.3 compatibility impact test project",
        status="ACTIVE",
        created_by=creator.id,
    )
    session.add(p)
    session.flush()
    return p


def _seed_contractor(
    session: Session, *, project: Project, name: str, added_by: User
) -> Contractor:
    c = Contractor(name=name, status="ACTIVE")
    session.add(c)
    session.flush()
    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=c.id,
            is_active=True,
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
) -> None:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    session.add(
        UserProjectRole(
            user_id=user.id,
            project_id=project.id,
            role_id=role.id,
            contractor_id=contractor.id if contractor else None,
            is_active=True,
        )
    )
    session.flush()


def _seed_zone(
    session: Session,
    *,
    project: Project,
    creator: User,
    name: str,
    geojson: dict[str, object],
) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=geojson)
    z = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=geo.wkb_element,
        created_by=creator.id,
    )
    session.add(z)
    session.flush()
    return z


def _activity_by_code(session: Session, code: str) -> ActivityType:
    act = session.scalar(
        select(ActivityType).where(ActivityType.project_id.is_(None), ActivityType.code == code)
    )
    assert act is not None
    return act


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_wp(
    client: TestClient,
    *,
    headers: dict[str, str],
    project_id: uuid.UUID,
    zone_id: uuid.UUID,
    activity_id: uuid.UUID,
    title: str,
    start_at: datetime,
    end_at: datetime,
) -> tuple[int, dict[str, object]]:
    res = client.post(
        f"/api/v1/projects/{project_id}/work-packages",
        headers=headers,
        json={
            "work_zone_id": str(zone_id),
            "activity_type_id": str(activity_id),
            "title": title,
            "description": f"Desc {title}",
            "planned_start_at": start_at.isoformat(),
            "planned_end_at": end_at.isoformat(),
        },
    )
    return res.status_code, res.json()


def test_compatibility_changes_warn_on_existing_overlaps_and_preserve_reservations(
    api_client: TestClient,
    db_session: Session,
    compat_impact_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, compat_impact_settings, email=f"pa-{tag}@example.com", name="PA")
    cs = _seed_user(db_session, compat_impact_settings, email=f"cs-{tag}@example.com", name="CS")
    fe = _seed_user(db_session, compat_impact_settings, email=f"fe-{tag}@example.com", name="FE")
    qi = _seed_user(db_session, compat_impact_settings, email=f"qi-{tag}@example.com", name="QI")
    outsider = _seed_user(
        db_session, compat_impact_settings, email=f"out-{tag}@example.com", name="Out"
    )

    proj = _seed_project(db_session, name=f"Compat Impact {tag}", creator=pa)
    other_proj = _seed_project(db_session, name=f"Compat Other {tag}", creator=pa)
    contractor = _seed_contractor(db_session, project=proj, name=f"C {tag}", added_by=pa)
    for u, r, c in [
        (pa, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs, RoleCode.CONTRACTOR_SUPERVISOR, contractor),
        (fe, RoleCode.FIELD_ENGINEER, contractor),
        (qi, RoleCode.QUALITY_INSPECTOR, None),
    ]:
        _assign_role(db_session, user=u, project=proj, role_code=r, contractor=c)
    _assign_role(db_session, user=pa, project=other_proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    other_act = ActivityType(
        project_id=other_proj.id,
        code=f"OTR_{tag[:6].upper()}",
        name="Other Project Activity",
        is_active=True,
    )
    db_session.add(other_act)

    zone_overlap = _seed_zone(
        db_session, project=proj, creator=pa, name=f"Overlap Zone {tag}", geojson=POLY_OVERLAP_A
    )
    zone_disjoint = _seed_zone(
        db_session, project=proj, creator=pa, name=f"Disjoint Zone {tag}", geojson=POLY_DISJOINT_B
    )
    db_session.commit()

    act_cut = _activity_by_code(db_session, "ROAD_CUTTING")
    act_cable = _activity_by_code(db_session, "UNDERGROUND_CABLE_INSTALLATION")

    pa_headers = _login_headers(api_client, email=pa.email)
    cs_headers = _login_headers(api_client, email=cs.email)
    fe_headers = _login_headers(api_client, email=fe.email)
    qi_headers = _login_headers(api_client, email=qi.email)
    out_headers = _login_headers(api_client, email=outsider.email)

    base_start = datetime(2026, 12, 12, 8, 0, tzinfo=UTC)
    base_end = base_start + timedelta(hours=3)

    # 1. Create WP1 (ROAD_CUTTING) on zone_overlap
    st1, d1 = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_overlap.id,
        activity_id=act_cut.id,
        title="WP1 Cutting",
        start_at=base_start,
        end_at=base_end,
    )
    assert st1 == 201
    wp1_id = uuid.UUID(str(d1["work_package"]["id"]))  # type: ignore[index]

    # 2. Before rule configuration, spatial + time overlap fails closed (ACTIVITY_RULE_UNCONFIGURED)
    st_blk, blk_data = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_overlap.id,
        activity_id=act_cable.id,
        title="WP Blocked Unconfigured",
        start_at=base_start + timedelta(hours=1),
        end_at=base_end + timedelta(hours=1),
    )
    assert st_blk == 201
    assert blk_data["reservation"] is None
    assert blk_data["conflict_check"]["outcome"] == "BLOCKED"  # type: ignore[index]
    assert blk_data["conflict_check"]["reason_code"] == "ACTIVITY_RULE_UNCONFIGURED"  # type: ignore[index]

    # 3. Configure (ROAD_CUTTING, UNDERGROUND_CABLE_INSTALLATION) as COMPATIBLE -> overlap succeeds
    r_compat = api_client.put(
        f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cut.id}/{act_cable.id}",
        headers=pa_headers,
        json={"rule": "COMPATIBLE", "reason": "Supervised phased conduit pull allowed"},
    )
    assert r_compat.status_code == 201
    assert r_compat.json()["overlapping_reservations_count"] == 0

    st2, d2 = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_overlap.id,
        activity_id=act_cable.id,
        title="WP2 Overlapping Cabling",
        start_at=base_start + timedelta(hours=1),
        end_at=base_end + timedelta(hours=1),
    )
    assert st2 == 201
    wp2_id = uuid.UUID(str(d2["work_package"]["id"]))  # type: ignore[index]

    # 4. Impact check symmetrically reports 1 overlapping pair; self-pair (A, A) reports 0
    for first, second in [(act_cut.id, act_cable.id), (act_cable.id, act_cut.id)]:
        for h in (pa_headers, cs_headers, fe_headers, qi_headers):
            imp = api_client.get(
                f"/api/v1/projects/{proj.id}/activity-compatibility/{first}/{second}/impact",
                headers=h,
            )
            assert imp.status_code == 200
            body = imp.json()
            assert body["overlapping_reservations_count"] == 1
            assert body["current_rule"] == "COMPATIBLE"
            assert body["warning_message"] is not None
            assert len(body["overlapping_reservation_warnings"]) == 1

    self_imp = api_client.get(
        f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cut.id}/{act_cut.id}/impact",
        headers=pa_headers,
    )
    assert self_imp.status_code == 200
    assert self_imp.json()["overlapping_reservations_count"] == 0

    # Outsider & cross-project activity denied / concealed
    assert (
        api_client.get(
            f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cut.id}/{act_cable.id}/impact",
            headers=out_headers,
        ).status_code
        in (403, 404)
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cut.id}/{other_act.id}/impact",
            headers=pa_headers,
        ).status_code
        == 404
    )

    # 5. Switch to INCOMPATIBLE via reversed pair -> warns AND preserves WP1/WP2!
    r_incompat = api_client.put(
        f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cable.id}/{act_cut.id}",
        headers=pa_headers,
        json={"rule": "INCOMPATIBLE", "reason": "Live trenching unsafe during cable pull"},
    )
    assert r_incompat.status_code == 200
    incompat_body = r_incompat.json()
    assert incompat_body["mutation_status"] == "UPDATED"
    assert incompat_body["overlapping_reservations_count"] == 1
    assert incompat_body["warning_message"] is not None
    assert "NOT cancelled or modified" in incompat_body["warning_message"]

    # Verify WP1, WP2, and both CONFIRMED reservations remain completely untouched!
    for wp_id in (wp1_id, wp2_id):
        wp = db_session.get(WorkPackage, wp_id)
        assert wp is not None and wp.status == "READY_TO_START"
        res_row = db_session.scalar(
            select(Reservation).where(Reservation.work_package_id == wp_id)
        )
        assert res_row is not None and res_row.status == "CONFIRMED"

    # 6. Subsequent reservations:
    # (a) Spatial + time overlap -> blocked with ACTIVITY_INCOMPATIBILITY
    st_blk2, blk2 = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_overlap.id,
        activity_id=act_cable.id,
        title="WP3 Blocked Incompatible",
        start_at=base_start + timedelta(minutes=30),
        end_at=base_end,
    )
    assert st_blk2 == 201
    assert blk2["reservation"] is None
    assert blk2["conflict_check"]["outcome"] == "BLOCKED"  # type: ignore[index]
    assert blk2["conflict_check"]["reason_code"] == "ACTIVITY_INCOMPATIBILITY"  # type: ignore[index]

    # (b) Spatial overlap without time overlap (half-open boundary) -> allowed!
    st_adj_time, _ = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_overlap.id,
        activity_id=act_cable.id,
        title="WP4 Adjacent Half-Open Window",
        start_at=base_end,
        end_at=base_end + timedelta(hours=2),
    )
    assert st_adj_time == 201

    # (c) Time overlap WITHOUT geometry intersection (zone_disjoint) -> allowed!
    st_disjoint, _ = _create_wp(
        api_client,
        headers=cs_headers,
        project_id=proj.id,
        zone_id=zone_disjoint.id,
        activity_id=act_cable.id,
        title="WP5 Disjoint Corridor",
        start_at=base_start + timedelta(minutes=30),
        end_at=base_end,
    )
    assert st_disjoint == 201

    # 7. Delete/revert rule -> warns about existing overlap and leaves reservations intact
    r_del = api_client.delete(
        f"/api/v1/projects/{proj.id}/activity-compatibility/{act_cut.id}/{act_cable.id}",
        headers=pa_headers,
    )
    assert r_del.status_code == 200
    del_body = r_del.json()
    assert del_body["deleted"] is True
    assert del_body["overlapping_reservations_count"] == 1
    assert del_body["warning_message"] is not None

    # Audit events recorded overlap counts atomically
    events = list(
        db_session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.project_id == proj.id,
                AuditEvent.entity_type == "activity_compatibility",
            )
            .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
        )
    )
    assert [e.action for e in events] == [
        "ACTIVITY_COMPATIBILITY_CREATED",
        "ACTIVITY_COMPATIBILITY_UPDATED",
        "ACTIVITY_COMPATIBILITY_DELETED",
    ]
    assert events[0].details_json["existing_overlapping_reservations_count"] == 0
    assert events[1].details_json["existing_overlapping_reservations_count"] == 1
    assert events[2].details_json["existing_overlapping_reservations_count"] == 1
