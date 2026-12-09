"""Comprehensive Day 7 PostGIS geometry validation, work-zone API, RBAC, and lifecycle tests."""
from __future__ import annotations

import json
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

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
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository

POLY_ALPHA = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}

POLY_TOUCHING_EAST = {
    "type": "Polygon",
    "coordinates": [[[0.01, 0.0], [0.02, 0.0], [0.02, 0.01], [0.01, 0.01], [0.01, 0.0]]],
}

POLY_DISJOINT = {
    "type": "Polygon",
    "coordinates": [[[10.0, 10.0], [10.01, 10.0], [10.01, 10.01], [10.0, 10.01], [10.0, 10.0]]],
}

MULTIPOLY_VALID = {
    "type": "MultiPolygon",
    "coordinates": [
        [[[1.0, 1.0], [1.01, 1.0], [1.01, 1.01], [1.0, 1.01], [1.0, 1.0]]],
        [[[1.02, 1.0], [1.03, 1.0], [1.03, 1.01], [1.02, 1.01], [1.02, 1.0]]],
    ],
}


@pytest.fixture()
def wz_settings() -> Settings:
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
def wz_client(wz_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=wz_settings)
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


def _seed_project(session: Session, *, name: str, creator: User) -> Project:
    project = Project(name=name, description="Geo project", created_by=creator.id)
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def _assign_role(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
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
                    project_id=project.id, contractor_id=contractor.id, is_active=True
                )
            )
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    row = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=True,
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
# Geometry normalization, precision & PostGIS validation tests (Tests 1-16)
# ---------------------------------------------------------------------------


def test_geometry_validation_normalization_precision_and_rejections(
    wz_client: TestClient,
    db_session: Session,
    wz_settings: Settings,
) -> None:
    pa = _seed_user(
        db_session, wz_settings, email="gpa@infrapulse.example.com", display_name="Geo PA"
    )
    project = _seed_project(db_session, name="Geometry Verification Project", creator=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    headers = _auth_header(wz_client, email=pa.email)

    # 1, 3, 4, 5, 6. Valid Polygon normalized to MultiPolygon SRID 4326 preserving precision
    precise_poly = {
        "type": "Polygon",
        "coordinates": [
            [
                [-0.127647123456, 51.507222123456],
                [-0.125647123456, 51.507222123456],
                [-0.125647123456, 51.509222123456],
                [-0.127647123456, 51.509222123456],
                [-0.127647123456, 51.507222123456],
            ]
        ],
    }
    r1 = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        json={"name": "Precise Zone", "geometry": precise_poly},
    )
    assert r1.status_code == 201
    feat = r1.json()
    assert feat["type"] == "Feature"
    assert feat["properties"]["status"] == "DRAFT"
    assert feat["geometry"]["type"] == "MultiPolygon"
    assert feat["geometry"]["coordinates"][0][0][0][0] == pytest.approx(-0.127647123456, abs=1e-11)

    db_meta = db_session.execute(
        text(
            "SELECT ST_SRID(geometry), GeometryType(geometry), ST_IsValid(geometry), "
            "ST_IsEmpty(geometry) FROM work_zones WHERE id = :id"
        ),
        {"id": uuid.UUID(feat["id"])},
    ).one()
    assert db_meta == (4326, "MULTIPOLYGON", True, False)

    # 2. Valid MultiPolygon accepted
    r2 = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        json={"name": "Multi Sector", "geometry": MULTIPOLY_VALID},
    )
    assert r2.status_code == 201
    assert r2.json()["geometry"]["type"] == "MultiPolygon"

    # 7-16. Reject invalid geometries cleanly with 422 and zero extra rows inserted
    before_count = len(list(db_session.scalars(select(WorkZone.id))))
    invalid_payloads: list[object] = [
        {"type": "Polygon", "coordinates": []},  # 7. empty
        {"type": "Polygon", "coordinates": [[]]},  # 7. empty ring
        {"type": "Polygon", "coordinates": "not-an-array"},  # 8. malformed
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [1.0, 1.0], [1.0, 0.0], [0.0, 1.0], [0.0, 0.0]]],
        },  # 9. self-intersecting bowtie
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]],
        },  # 10. unclosed ring
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [1.0, 0.0], [0.0, 0.0]]],
        },  # 11. too few coordinates
        {
            "type": "Polygon",
            "coordinates": [[[181.0, 0.0], [182.0, 0.0], [182.0, 1.0], [181.0, 0.0]]],
        },  # 12. out-of-range lon
        {
            "type": "Polygon",
            "coordinates": [[[0.0, 91.0], [1.0, 91.0], [1.0, 92.0], [0.0, 91.0]]],
        },  # 13. out-of-range lat
        {"type": "Point", "coordinates": [0.0, 0.0]},  # 15. unsupported type
        {
            "type": "Polygon",
            "coordinates": [
                [[i * 0.0001, 0.0] for i in range(5005)] + [[0.0, 0.0]]
            ],
        },  # 16. excessive vertex count
    ]
    for bad_geo in invalid_payloads:
        bad_resp = wz_client.post(
            f"/api/v1/projects/{project.id}/work-zones",
            headers=headers,
            json={"name": "Invalid Zone", "geometry": bad_geo},
        )
        assert bad_resp.status_code == 422

    # 14. NaN/Infinity JSON rejection (raw body with NaN literal)
    nan_resp = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers={**headers, "Content-Type": "application/json"},
        content=json.dumps({"name": "NaN Zone", "geometry": POLY_ALPHA}).replace(
            "0.01", "NaN", 1
        ),
    )
    assert nan_resp.status_code == 422

    after_count = len(list(db_session.scalars(select(WorkZone.id))))
    assert after_count == before_count


# ---------------------------------------------------------------------------
# Role permissions, cross-project isolation, and archived project (Tests 17-26)
# ---------------------------------------------------------------------------


def test_work_zone_rbac_and_cross_project_and_archived_project_isolation(
    wz_client: TestClient,
    db_session: Session,
    wz_settings: Settings,
) -> None:
    pa = _seed_user(db_session, wz_settings, email="pa@infrapulse.example.com", display_name="PA")
    sup = _seed_user(db_session, wz_settings, email="cs@infrapulse.example.com", display_name="CS")
    eng = _seed_user(db_session, wz_settings, email="fe@infrapulse.example.com", display_name="FE")
    qi = _seed_user(db_session, wz_settings, email="qi@infrapulse.example.com", display_name="QI")
    outsider = _seed_user(
        db_session, wz_settings, email="out@infrapulse.example.com", display_name="Out"
    )

    p1 = _seed_project(db_session, name="Active Geo Project", creator=pa)
    p2 = _seed_project(db_session, name="Other Geo Project", creator=pa)
    c1 = Contractor(name=f"ZoneContractor-{uuid.uuid4().hex[:6]}", status="ACTIVE")
    db_session.add(c1)
    db_session.commit()
    db_session.refresh(c1)

    _assign_role(db_session, user=pa, project=p1, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=p2, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=sup, project=p1, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=c1
    )
    _assign_role(
        db_session, user=eng, project=p1, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=p1, role_code=RoleCode.QUALITY_INSPECTOR)

    pa_h = _auth_header(wz_client, email=pa.email)
    sup_h = _auth_header(wz_client, email=sup.email)
    eng_h = _auth_header(wz_client, email=eng.email)
    qi_h = _auth_header(wz_client, email=qi.email)
    out_h = _auth_header(wz_client, email=outsider.email)

    # 17. Unauthenticated returns 401
    assert wz_client.get(f"/api/v1/projects/{p1.id}/work-zones").status_code == 401

    # 18. Non-member returns 403
    assert wz_client.get(f"/api/v1/projects/{p1.id}/work-zones", headers=out_h).status_code == 403

    # 19. PA creates zone in p1 and another zone in p2
    z1_resp = wz_client.post(
        f"/api/v1/projects/{p1.id}/work-zones",
        headers=pa_h,
        json={"name": "P1 Zone", "geometry": POLY_ALPHA},
    )
    assert z1_resp.status_code == 201
    z1_id = z1_resp.json()["id"]

    z2_resp = wz_client.post(
        f"/api/v1/projects/{p2.id}/work-zones",
        headers=pa_h,
        json={"name": "P2 Zone", "geometry": POLY_DISJOINT},
    )
    assert z2_resp.status_code == 201
    z2_id = z2_resp.json()["id"]

    # 20, 21, 22. CS, FE, QI can read project zones
    for reader_h in (sup_h, eng_h, qi_h):
        fc = wz_client.get(f"/api/v1/projects/{p1.id}/work-zones", headers=reader_h)
        assert fc.status_code == 200
        assert [f["id"] for f in fc.json()["features"]] == [z1_id]
        assert wz_client.get(
            f"/api/v1/projects/{p1.id}/work-zones/{z1_id}", headers=reader_h
        ).status_code == 200

    # 23, 24. Non-admins cannot create, edit, or transition zones
    for non_admin_h in (sup_h, eng_h, qi_h):
        assert (
            wz_client.post(
                f"/api/v1/projects/{p1.id}/work-zones",
                headers=non_admin_h,
                json={"name": "Illegal", "geometry": POLY_ALPHA},
            ).status_code
            == 403
        )
        assert (
            wz_client.patch(
                f"/api/v1/projects/{p1.id}/work-zones/{z1_id}",
                headers=non_admin_h,
                json={"name": "Illegal Rename"},
            ).status_code
            == 403
        )
        assert (
            wz_client.patch(
                f"/api/v1/projects/{p1.id}/work-zones/{z1_id}/status",
                headers=non_admin_h,
                json={"status": "ACTIVE"},
            ).status_code
            == 403
        )

    # 25. Cross-project zone UUID probing returns 404 (concealed)
    assert (
        wz_client.get(
            f"/api/v1/projects/{p1.id}/work-zones/{z2_id}",
            headers=pa_h,
        ).status_code
        == 404
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{p1.id}/work-zones/{z2_id}",
            headers=pa_h,
            json={"name": "Cross Project Steal"},
        ).status_code
        == 404
    )

    # 26. Archived project blocks all work-zone mutations while preserving read access
    assert wz_client.post(f"/api/v1/projects/{p1.id}/archive", headers=pa_h).status_code == 200
    assert (
        wz_client.post(
            f"/api/v1/projects/{p1.id}/work-zones",
            headers=pa_h,
            json={"name": "Post Archive Zone", "geometry": POLY_ALPHA},
        ).status_code
        == 409
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{p1.id}/work-zones/{z1_id}",
            headers=pa_h,
            json={"name": "Post Archive Edit"},
        ).status_code
        == 409
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{p1.id}/work-zones/{z1_id}/status",
            headers=pa_h,
            json={"status": "ACTIVE"},
        ).status_code
        == 409
    )
    assert wz_client.get(f"/api/v1/projects/{p1.id}/work-zones", headers=qi_h).status_code == 200


# ---------------------------------------------------------------------------
# Lifecycle transitions, geometry immutability, GiST & ST_Intersects (27-45)
# ---------------------------------------------------------------------------


def test_lifecycle_immutability_spatial_queries_and_audit(
    wz_client: TestClient,
    db_session: Session,
    wz_settings: Settings,
) -> None:
    pa = _seed_user(db_session, wz_settings, email="lpa@infrapulse.example.com", display_name="LPA")
    project = _seed_project(db_session, name="Lifecycle Project", creator=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    headers = _auth_header(wz_client, email=pa.email)

    # 27, 38. Create DRAFT and edit DRAFT name + geometry
    z_a = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        json={"name": "Draft Alpha", "geometry": POLY_ALPHA},
    ).json()
    z_b = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        json={"name": "Draft Touching", "geometry": POLY_TOUCHING_EAST},
    ).json()
    z_c = wz_client.post(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        json={"name": "Draft Disjoint", "geometry": POLY_DISJOINT},
    ).json()

    edit_draft = wz_client.patch(
        f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}",
        headers=headers,
        json={"name": "Alpha Edited", "geometry": POLY_ALPHA},
    )
    assert edit_draft.status_code == 200
    assert edit_draft.json()["properties"]["name"] == "Alpha Edited"

    # 35. Invalid transition DRAFT -> SUSPENDED rejected with 409
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}/status",
            headers=headers,
            json={"status": "SUSPENDED"},
        ).status_code
        == 409
    )

    # 28 & 36. DRAFT -> ACTIVE succeeds; ACTIVE geometry cannot be changed
    act = wz_client.patch(
        f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}/status",
        headers=headers,
        json={"status": "ACTIVE"},
    )
    assert act.status_code == 200
    assert act.json()["properties"]["status"] == "ACTIVE"

    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}",
            headers=headers,
            json={"geometry": POLY_DISJOINT},
        ).status_code
        == 409
    )

    # 30 & 37. ACTIVE -> SUSPENDED succeeds; SUSPENDED geometry cannot be changed
    susp = wz_client.patch(
        f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}/status",
        headers=headers,
        json={"status": "SUSPENDED", "suspension_reason": "Excavation barrier repair"},
    )
    assert susp.status_code == 200
    assert susp.json()["properties"]["status"] == "SUSPENDED"
    assert susp.json()["properties"]["suspension_reason"] == "Excavation barrier repair"
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}",
            headers=headers,
            json={"geometry": POLY_DISJOINT},
        ).status_code
        == 409
    )

    # 32. SUSPENDED -> ACTIVE reactivates & clears suspension_reason
    react = wz_client.patch(
        f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}/status",
        headers=headers,
        json={"status": "ACTIVE"},
    )
    assert react.status_code == 200
    assert react.json()["properties"]["suspension_reason"] is None

    # 29, 31, 33, 34, 42. Archive from DRAFT, ACTIVE, SUSPENDED; ARCHIVED is terminal & readable
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_b['id']}/status",
            headers=headers,
            json={"status": "ARCHIVED"},
        ).status_code
        == 200
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_c['id']}/status",
            headers=headers,
            json={"status": "ACTIVE"},
        ).status_code
        == 200
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_c['id']}/status",
            headers=headers,
            json={"status": "SUSPENDED"},
        ).status_code
        == 200
    )
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_c['id']}/status",
            headers=headers,
            json={"status": "ARCHIVED"},
        ).status_code
        == 200
    )
    # Terminal ARCHIVED rejects further transitions
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_c['id']}/status",
            headers=headers,
            json={"status": "ACTIVE"},
        ).status_code
        == 409
    )
    # Archived zone still returned via queryable read API
    arch_list = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        params={"status": "ARCHIVED"},
    )
    assert arch_list.status_code == 200
    assert {f["id"] for f in arch_list.json()["features"]} == {z_b["id"], z_c["id"]}

    # Archive blocked when IN_PROGRESS work package references the zone
    c_org = Contractor(name=f"BlockCo-{uuid.uuid4().hex[:6]}", status="ACTIVE")
    db_session.add(c_org)
    db_session.flush()
    act_id = db_session.execute(text("SELECT id FROM activity_types LIMIT 1")).scalar_one()
    now = datetime.now(UTC)
    db_session.add(
        WorkPackage(
            project_id=project.id,
            contractor_id=c_org.id,
            work_zone_id=uuid.UUID(z_a["id"]),
            activity_type_id=act_id,
            title="Active Package",
            status="IN_PROGRESS",
            planned_start_at=now,
            planned_end_at=now + timedelta(hours=1),
            created_by=pa.id,
        )
    )
    db_session.commit()
    assert (
        wz_client.patch(
            f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}/status",
            headers=headers,
            json={"status": "ARCHIVED"},
        ).status_code
        == 409
    )

    # Bounding-box spatial query filtering + boundary-touching ST_Intersects semantics
    bbox_resp = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=headers,
        params={"bbox": "-0.005,-0.005,0.015,0.015"},
    )
    assert bbox_resp.status_code == 200
    assert {f["id"] for f in bbox_resp.json()["features"]} == {z_a["id"], z_b["id"]}
    assert (
        wz_client.get(
            f"/api/v1/projects/{project.id}/work-zones",
            headers=headers,
            params={"bbox": "1.0,0.0,0.0,1.0"},
        ).status_code
        == 422
    )

    # Boundary-touching intersection check via WorkZoneRepository
    repo = WorkZoneRepository()
    validated_east = repo.validate_and_normalize_geometry(
        db_session, geojson_dict=POLY_TOUCHING_EAST
    )
    intersecting = repo.list_intersecting_geometry(
        db_session,
        project_id=project.id,
        geometry=validated_east.wkb_element,
    )
    assert {row[0].id for row in intersecting} == {uuid.UUID(z_a["id"]), uuid.UUID(z_b["id"])}

    # 39 & 40. Existing GiST index present and not duplicated
    gist_names = list(
        db_session.execute(
            text(
                "SELECT indexname FROM pg_indexes WHERE tablename = 'work_zones' "
                "AND indexdef ILIKE '%USING gist%'"
            )
        ).scalars()
    )
    assert gist_names == ["ix_work_zones_geometry_gist"]

    # 43. Audit trail records all lifecycle events cleanly
    actions = list(
        db_session.scalars(
            select(AuditEvent.action).where(AuditEvent.project_id == project.id)
        )
    )
    for expected in (
        "WORK_ZONE_CREATED",
        "WORK_ZONE_UPDATED",
        "WORK_ZONE_ACTIVATED",
        "WORK_ZONE_SUSPENDED",
        "WORK_ZONE_ARCHIVED",
    ):
        assert expected in actions


def test_work_zone_conflict_status_derives_authoritative_3d_state(
    wz_client: TestClient,
    wz_settings: Settings,
    db_session: Session,
) -> None:
    """Verify NOT_ANALYSED, NO_DETECTED_CONFLICT, and CONFLICT_DETECTED derivation."""
    from app.models.activity_compatibility import ActivityCompatibility
    from app.models.activity_type import ActivityType
    from app.models.reservation import Reservation

    pa = _seed_user(
        db_session,
        wz_settings,
        email=f"wz-conf-pa-{uuid.uuid4().hex[:6]}@infrapulse.example.com",
        display_name="Conflict PA",
    )
    sup = _seed_user(
        db_session,
        wz_settings,
        email=f"wz-conf-sup-{uuid.uuid4().hex[:6]}@infrapulse.example.com",
        display_name="Conflict Sup",
    )
    outsider = _seed_user(
        db_session,
        wz_settings,
        email=f"wz-conf-out-{uuid.uuid4().hex[:6]}@infrapulse.example.com",
        display_name="Outsider",
    )

    project = _seed_project(db_session, name="Conflict Status Project", creator=pa)
    other_project = _seed_project(db_session, name="Isolated Other Project", creator=outsider)
    contractor = Contractor(name=f"ConfCo-{uuid.uuid4().hex[:6]}", status="ACTIVE")
    db_session.add(contractor)
    db_session.flush()

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=sup,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=outsider,
        project=other_project,
        role_code=RoleCode.PROJECT_ADMINISTRATOR,
    )

    pa_headers = _auth_header(wz_client, email=pa.email)
    sup_headers = _auth_header(wz_client, email=sup.email)
    out_headers = _auth_header(wz_client, email=outsider.email)

    # Create 4 zones in project:
    # - z_draft: remains DRAFT -> NOT_ANALYSED
    # - z_active_empty: ACTIVE with zero reservations/requests -> NOT_ANALYSED
    # - z_a & z_b: touching ACTIVE zones with COMPATIBLE rule -> NO_DETECTED_CONFLICT
    def _create_zone(
        name: str, geom: dict[str, object], activate: bool = True
    ) -> dict[str, object]:
        r = wz_client.post(
            f"/api/v1/projects/{project.id}/work-zones",
            headers=pa_headers,
            json={"name": name, "geometry": geom},
        )
        assert r.status_code == 201
        feat = r.json()
        if activate:
            act = wz_client.patch(
                f"/api/v1/projects/{project.id}/work-zones/{feat['id']}/status",
                headers=pa_headers,
                json={"status": "ACTIVE"},
            )
            assert act.status_code == 200
            return act.json()  # type: ignore[no-any-return]
        return feat  # type: ignore[no-any-return]

    z_draft = _create_zone("Draft Zone", POLY_DISJOINT, activate=False)
    z_active_empty = _create_zone("Active Unanalysed", POLY_DISJOINT, activate=True)
    z_a = _create_zone("Zone Alpha", POLY_ALPHA, activate=True)
    z_b = _create_zone("Zone Beta Touching", POLY_TOUCHING_EAST, activate=True)

    # Initial check: all zones with no reservations/requests must be NOT_ANALYSED
    initial_list = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert initial_list.status_code == 200
    by_id = {f["id"]: f["properties"] for f in initial_list.json()["features"]}
    for zid in (z_draft["id"], z_active_empty["id"], z_a["id"], z_b["id"]):
        assert by_id[zid]["conflict_status"] == "NOT_ANALYSED"
        assert by_id[zid]["conflict_count"] == 0

    # Configure two activities as COMPATIBLE and submit touching reservations
    acts = list(
        db_session.scalars(
            select(ActivityType).where(ActivityType.is_active.is_(True)).limit(2)
        )
    )
    assert len(acts) == 2
    act_1, act_2 = acts[0], acts[1]
    canon_a, canon_b = (
        (act_1.id, act_2.id) if act_1.id.bytes <= act_2.id.bytes else (act_2.id, act_1.id)
    )
    compat_row = ActivityCompatibility(
        project_id=project.id,
        activity_a_id=canon_a,
        activity_b_id=canon_b,
        rule="COMPATIBLE",
        reason="Compatible during test",
        updated_by=pa.id,
    )
    db_session.add(compat_row)
    db_session.commit()

    start_iso = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    end_iso = (datetime.now(UTC) + timedelta(hours=4)).isoformat()
    res1 = wz_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=sup_headers,
        json={
            "title": "Alpha Package",
            "work_zone_id": z_a["id"],
            "activity_type_id": str(act_1.id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert res1.status_code == 201
    res2 = wz_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=sup_headers,
        json={
            "title": "Beta Touching Package",
            "work_zone_id": z_b["id"],
            "activity_type_id": str(act_2.id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert res2.status_code == 201
    assert res2.json()["conflict_check"]["outcome"] == "CLEAR"

    # Boundary overlap + overlapping UTC window + COMPATIBLE rule => NO_DETECTED_CONFLICT
    compat_list = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert compat_list.status_code == 200
    by_id = {f["id"]: f["properties"] for f in compat_list.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"
    assert by_id[z_b["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"
    assert by_id[z_draft["id"]]["conflict_status"] == "NOT_ANALYSED"
    assert by_id[z_active_empty["id"]]["conflict_status"] == "NOT_ANALYSED"

    # Flip rule to INCOMPATIBLE -> both touching confirmed reservations are now CONFLICT_DETECTED
    compat_row.rule = "INCOMPATIBLE"
    db_session.commit()

    incompat_list = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert incompat_list.status_code == 200
    by_id = {f["id"]: f["properties"] for f in incompat_list.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "CONFLICT_DETECTED"
    assert by_id[z_a["id"]]["conflict_count"] == 1
    assert by_id[z_b["id"]]["conflict_status"] == "CONFLICT_DETECTED"
    assert by_id[z_b["id"]]["conflict_count"] == 1
    assert by_id[z_active_empty["id"]]["conflict_status"] == "NOT_ANALYSED"

    # Also verify a single zone GET matches and outsider project isolation returns 403
    single_a = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones/{z_a['id']}",
        headers=pa_headers,
    )
    assert single_a.status_code == 200
    assert single_a.json()["properties"]["conflict_status"] == "CONFLICT_DETECTED"

    assert (
        wz_client.get(
            f"/api/v1/projects/{project.id}/work-zones",
            headers=out_headers,
        ).status_code
        == 403
    )

    # Cancel res2 reservation -> z_a returns to NO_DETECTED_CONFLICT and z_b returns to NOT_ANALYSED
    res2_row = db_session.scalar(
        select(Reservation).where(Reservation.work_zone_id == uuid.UUID(str(z_b["id"])))
    )
    assert res2_row is not None
    res2_row.status = "CANCELLED"
    db_session.commit()

    post_cancel = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert post_cancel.status_code == 200
    by_id = {f["id"]: f["properties"] for f in post_cancel.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"
    assert by_id[z_b["id"]]["conflict_status"] == "NOT_ANALYSED"

    # Conflict-blocked request on z_b (REQUESTED) -> both z_a and z_b are CONFLICT_DETECTED
    blocked_req = wz_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=sup_headers,
        json={
            "title": "Blocked Touching Package",
            "work_zone_id": z_b["id"],
            "activity_type_id": str(act_2.id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert blocked_req.status_code == 201
    assert blocked_req.json()["work_package"]["status"] == "REQUESTED"
    assert blocked_req.json()["conflict_check"]["outcome"] == "BLOCKED"

    after_blocked = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert after_blocked.status_code == 200
    by_id = {f["id"]: f["properties"] for f in after_blocked.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "CONFLICT_DETECTED"
    assert by_id[z_b["id"]]["conflict_status"] == "CONFLICT_DETECTED"

    # Fail closed: unconfigured compatibility rule still resolves to CONFLICT_DETECTED
    db_session.delete(compat_row)
    db_session.commit()
    unconfigured = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert unconfigured.status_code == 200
    by_id = {f["id"]: f["properties"] for f in unconfigured.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "CONFLICT_DETECTED"
    assert by_id[z_b["id"]]["conflict_status"] == "CONFLICT_DETECTED"

    # Deactivated ActivityType on an active reservation/request must not raise 422
    act_1.is_active = False
    db_session.commit()
    deactivated_ok = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert deactivated_ok.status_code == 200
    act_1.is_active = True
    db_session.commit()

    # Adjacent half-open UTC intervals [t0, t1) and [t1, t2) => NO_DETECTED_CONFLICT
    compat_incompat = ActivityCompatibility(
        project_id=project.id,
        activity_a_id=canon_a,
        activity_b_id=canon_b,
        rule="INCOMPATIBLE",
        reason="Incompatible test",
        updated_by=pa.id,
    )
    db_session.add(compat_incompat)
    blocked_wp = db_session.scalar(
        select(WorkPackage).where(
            WorkPackage.project_id == project.id,
            WorkPackage.status == "REQUESTED",
        )
    )
    assert blocked_wp is not None
    blocked_wp.status = "CANCELLED"
    db_session.commit()

    adj_start = end_iso
    adj_end = (datetime.now(UTC) + timedelta(hours=6)).isoformat()
    adj_res = wz_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=sup_headers,
        json={
            "title": "Adjacent Touching Window Package",
            "work_zone_id": z_b["id"],
            "activity_type_id": str(act_2.id),
            "planned_start_at": adj_start,
            "planned_end_at": adj_end,
        },
    )
    assert adj_res.status_code == 201
    assert adj_res.json()["conflict_check"]["outcome"] == "CLEAR"

    adjacent_list = wz_client.get(
        f"/api/v1/projects/{project.id}/work-zones",
        headers=pa_headers,
    )
    assert adjacent_list.status_code == 200
    by_id = {f["id"]: f["properties"] for f in adjacent_list.json()["features"]}
    assert by_id[z_a["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"
    assert by_id[z_b["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"

    # Non-admin authorised project roles (CS, FE, QI) read identical authoritative status
    fe = _seed_user(
        db_session,
        wz_settings,
        email=f"wz-conf-fe-{uuid.uuid4().hex[:6]}@infrapulse.example.com",
        display_name="Conflict FE",
    )
    qi = _seed_user(
        db_session,
        wz_settings,
        email=f"wz-conf-qi-{uuid.uuid4().hex[:6]}@infrapulse.example.com",
        display_name="Conflict QI",
    )
    _assign_role(
        db_session,
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=qi,
        project=project,
        role_code=RoleCode.QUALITY_INSPECTOR,
    )
    for role_headers in (
        sup_headers,
        _auth_header(wz_client, email=fe.email),
        _auth_header(wz_client, email=qi.email),
    ):
        role_resp = wz_client.get(
            f"/api/v1/projects/{project.id}/work-zones",
            headers=role_headers,
        )
        assert role_resp.status_code == 200
        role_by_id = {f["id"]: f["properties"] for f in role_resp.json()["features"]}
        assert role_by_id[z_a["id"]]["conflict_status"] == "NO_DETECTED_CONFLICT"
        assert role_by_id[z_active_empty["id"]]["conflict_status"] == "NOT_ANALYSED"
