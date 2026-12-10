"""PostGIS GIS-03 spatial intersection/overlap and GIS-04 proximity/distance/buffer tests."""
from __future__ import annotations

import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_zone import WorkZone

# Chennai test geometries (SRID 4326)
# Base box: lon 80.2700..80.2720, lat 13.0800..13.0820 (~217m x 221m)
BASE_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2700, 13.0800],
            [80.2720, 13.0800],
            [80.2720, 13.0820],
            [80.2700, 13.0820],
            [80.2700, 13.0800],
        ]
    ],
}

EQUALS_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2700, 13.0800],
            [80.2720, 13.0800],
            [80.2720, 13.0820],
            [80.2700, 13.0820],
            [80.2700, 13.0800],
        ]
    ],
}

INNER_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2705, 13.0805],
            [80.2715, 13.0805],
            [80.2715, 13.0815],
            [80.2705, 13.0815],
            [80.2705, 13.0805],
        ]
    ],
}

OUTER_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2690, 13.0790],
            [80.2730, 13.0790],
            [80.2730, 13.0830],
            [80.2690, 13.0830],
            [80.2690, 13.0790],
        ]
    ],
}

PARTIAL_OVERLAP_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2710, 13.0800],
            [80.2730, 13.0800],
            [80.2730, 13.0820],
            [80.2710, 13.0820],
            [80.2710, 13.0800],
        ]
    ],
}

TOUCH_EDGE_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2720, 13.0800],
            [80.2740, 13.0800],
            [80.2740, 13.0820],
            [80.2720, 13.0820],
            [80.2720, 13.0800],
        ]
    ],
}

TOUCH_POINT_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2720, 13.0820],
            [80.2740, 13.0820],
            [80.2740, 13.0840],
            [80.2720, 13.0840],
            [80.2720, 13.0820],
        ]
    ],
}

# ~55m east of BASE_ZONE (0.0005 deg lon at lat 13.08 is ~54m)
NEARBY_55M_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2725, 13.0800],
            [80.2735, 13.0800],
            [80.2735, 13.0820],
            [80.2725, 13.0820],
            [80.2725, 13.0800],
        ]
    ],
}

# ~550m east of BASE_ZONE
MEDIUM_550M_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.2770, 13.0800],
            [80.2780, 13.0800],
            [80.2780, 13.0820],
            [80.2770, 13.0820],
            [80.2770, 13.0800],
        ]
    ],
}

# > 15km away
FAR_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.4500, 13.0800],
            [80.4520, 13.0800],
            [80.4520, 13.0820],
            [80.4500, 13.0820],
            [80.4500, 13.0800],
        ]
    ],
}


@pytest.fixture()
def sa_settings() -> Settings:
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
def sa_client(sa_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=sa_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_user(session: Session, settings: Settings, *, email: str, name: str) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password("ValidPassphrase!2026", settings),
        display_name=name,
        is_active=True,
        token_version=1,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def _seed_project(session: Session, *, name: str, creator: User) -> Project:
    project = Project(name=name, description="GIS verification project", created_by=creator.id)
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
        link = session.scalar(
            select(ProjectContractor).where(
                ProjectContractor.project_id == project.id,
                ProjectContractor.contractor_id == contractor.id,
            )
        )
        if link is None:
            session.add(
                ProjectContractor(
                    project_id=project.id, contractor_id=contractor.id, is_active=True
                )
            )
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


def _auth_header(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _create_zone(
    client: TestClient,
    *,
    project_id: uuid.UUID,
    headers: dict[str, str],
    name: str,
    geometry: dict[str, object],
) -> str:
    resp = client.post(
        f"/api/v1/projects/{project_id}/work-zones",
        headers=headers,
        json={"name": name, "geometry": geometry},
    )
    assert resp.status_code == 201
    return str(resp.json()["id"])


def test_gis03_spatial_relationships_areas_and_geometries(
    sa_client: TestClient,
    db_session: Session,
    sa_settings: Settings,
) -> None:
    pa = _seed_user(db_session, sa_settings, email="gis03pa@infrapulse.example.com", name="PA")
    project = _seed_project(db_session, name="GIS-03 Test Project", creator=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    headers = _auth_header(sa_client, email=pa.email)

    base_id = _create_zone(
        sa_client, project_id=project.id, headers=headers, name="Base Corridor", geometry=BASE_ZONE
    )
    eq_id = _create_zone(
        sa_client, project_id=project.id, headers=headers, name="Clone Zone", geometry=EQUALS_ZONE
    )
    inner_id = _create_zone(
        sa_client, project_id=project.id, headers=headers, name="Inner Pocket", geometry=INNER_ZONE
    )
    outer_id = _create_zone(
        sa_client, project_id=project.id, headers=headers, name="Outer Envelop", geometry=OUTER_ZONE
    )
    overlap_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="East Half Overlap",
        geometry=PARTIAL_OVERLAP_ZONE,
    )
    edge_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Adjacent Edge",
        geometry=TOUCH_EDGE_ZONE,
    )
    point_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Corner Point Touch",
        geometry=TOUCH_POINT_ZONE,
    )
    disjoint_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Separated Nearby",
        geometry=NEARBY_55M_ZONE,
    )

    resp = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/spatial-analysis",
        headers=headers,
        json={"include_disjoint": False, "limit": 50},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["selected_zone"]["id"] == base_id
    assert body["selected_zone"]["area_m2"] > 40_000.0
    assert body["selected_zone"]["area_ha"] > 4.0
    assert "advisory" in body["advisory_note"].lower()

    by_id = {item["zone_id"]: item for item in body["results"]}
    assert base_id not in by_id
    assert disjoint_id not in by_id
    assert len(by_id) == 6

    assert by_id[eq_id]["relationship"] == "EQUALS"
    assert by_id[eq_id]["overlap_pct_selected"] == pytest.approx(100.0, abs=0.05)
    assert by_id[eq_id]["overlap_pct_comparison"] == pytest.approx(100.0, abs=0.05)
    assert by_id[eq_id]["shared_polygon_geojson"] is not None

    assert by_id[inner_id]["relationship"] == "CONTAINS"
    assert by_id[inner_id]["overlap_pct_comparison"] == pytest.approx(100.0, abs=0.05)
    assert by_id[inner_id]["overlap_pct_selected"] == pytest.approx(25.0, abs=0.2)

    assert by_id[outer_id]["relationship"] == "WITHIN"
    assert by_id[outer_id]["overlap_pct_selected"] == pytest.approx(100.0, abs=0.05)
    assert by_id[outer_id]["overlap_pct_comparison"] == pytest.approx(25.0, abs=0.2)

    assert by_id[overlap_id]["relationship"] == "PARTIAL_OVERLAP"
    assert by_id[overlap_id]["overlap_pct_selected"] == pytest.approx(50.0, abs=0.2)
    assert by_id[overlap_id]["shared_area_m2"] > 20_000.0
    assert by_id[overlap_id]["shared_polygon_geojson"] is not None

    assert by_id[edge_id]["relationship"] == "TOUCHES"
    assert by_id[edge_id]["shared_area_m2"] == 0.0
    assert by_id[edge_id]["shared_polygon_geojson"] is None
    assert by_id[edge_id]["shared_boundary_geojson"] is not None

    assert by_id[point_id]["relationship"] == "TOUCHES"
    assert by_id[point_id]["shared_area_m2"] == 0.0
    assert by_id[point_id]["touch_points_geojson"] is not None

    assert body["relationship_counts"] == {
        "EQUALS": 1,
        "CONTAINS": 1,
        "WITHIN": 1,
        "PARTIAL_OVERLAP": 1,
        "TOUCHES": 2,
        "DISJOINT": 0,
    }

    with_disjoint = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/spatial-analysis",
        headers=headers,
        json={"include_disjoint": True, "limit": 50},
    )
    assert with_disjoint.status_code == 200
    d_body = with_disjoint.json()
    d_by_id = {item["zone_id"]: item for item in d_body["results"]}
    assert disjoint_id in d_by_id
    assert d_by_id[disjoint_id]["relationship"] == "DISJOINT"
    assert d_by_id[disjoint_id]["shared_area_m2"] == 0.0
    assert d_body["relationship_counts"]["DISJOINT"] == 1


def test_gis04_proximity_distance_and_temporary_buffer(
    sa_client: TestClient,
    db_session: Session,
    sa_settings: Settings,
) -> None:
    pa = _seed_user(db_session, sa_settings, email="gis04pa@infrapulse.example.com", name="PA")
    project = _seed_project(db_session, name="GIS-04 Test Project", creator=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    headers = _auth_header(sa_client, email=pa.email)

    base_id = _create_zone(
        sa_client, project_id=project.id, headers=headers, name="Base", geometry=BASE_ZONE
    )
    overlap_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Overlapping",
        geometry=PARTIAL_OVERLAP_ZONE,
    )
    touch_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Touching Edge",
        geometry=TOUCH_EDGE_ZONE,
    )
    near_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Nearby ~54m",
        geometry=NEARBY_55M_ZONE,
    )
    med_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Medium ~540m",
        geometry=MEDIUM_550M_ZONE,
    )
    far_id = _create_zone(
        sa_client,
        project_id=project.id,
        headers=headers,
        name="Far >15km",
        geometry=FAR_ZONE,
    )

    zone_count_before = db_session.query(WorkZone).filter(WorkZone.project_id == project.id).count()

    # 100m proximity + buffer
    resp = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/proximity-analysis",
        headers=headers,
        json={"radius_m": 100, "include_buffer": True, "limit": 100},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["radius_m"] == 100.0
    assert body["radius_km"] == pytest.approx(0.1)
    assert body["buffer"] is not None
    assert body["buffer"]["persisted"] is False
    assert body["buffer"]["geometry"]["type"] == "MultiPolygon"
    assert body["buffer"]["area_m2"] > body["selected_zone"]["area_m2"]

    # Buffer was temporary — persisted zone count must remain unchanged
    zone_count_after = db_session.query(WorkZone).filter(WorkZone.project_id == project.id).count()
    assert zone_count_after == zone_count_before

    ids = [r["zone_id"] for r in body["results"]]
    assert base_id not in ids
    assert overlap_id in ids
    assert touch_id in ids
    assert near_id in ids
    assert med_id not in ids
    assert far_id not in ids

    by_id = {r["zone_id"]: r for r in body["results"]}
    assert by_id[overlap_id]["relationship"] == "INTERSECTING"
    assert by_id[overlap_id]["distance_m"] == 0.0
    assert by_id[touch_id]["relationship"] == "TOUCHING"
    assert by_id[touch_id]["distance_m"] == 0.0
    assert by_id[near_id]["relationship"] == "WITHIN_DISTANCE"
    assert 40.0 < by_id[near_id]["distance_m"] < 70.0
    assert by_id[near_id]["shortest_line_geojson"] is not None
    assert by_id[near_id]["shortest_line_geojson"]["type"] == "LineString"

    # Pairwise distance measurement to far zone (>10km away) works via comparison_zone_id
    dist_resp = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/proximity-analysis",
        headers=headers,
        json={
            "radius_m": 100,
            "include_buffer": False,
            "comparison_zone_id": far_id,
        },
    )
    assert dist_resp.status_code == 200
    dist_body = dist_resp.json()
    assert dist_body["buffer"] is None
    assert len(dist_body["results"]) == 1
    assert dist_body["results"][0]["zone_id"] == far_id
    assert dist_body["results"][0]["distance_m"] > 15_000.0
    assert dist_body["results"][0]["distance_km"] > 15.0

    # Validation: radius <= 0 or > 10000 rejected cleanly
    bad_zero = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/proximity-analysis",
        headers=headers,
        json={"radius_m": 0, "include_buffer": False},
    )
    assert bad_zero.status_code == 422

    bad_max = sa_client.post(
        f"/api/v1/projects/{project.id}/work-zones/{base_id}/proximity-analysis",
        headers=headers,
        json={"radius_m": 10001, "include_buffer": False},
    )
    assert bad_max.status_code == 422


def test_gis_endpoints_rbac_and_cross_project_isolation(
    sa_client: TestClient,
    db_session: Session,
    sa_settings: Settings,
) -> None:
    pa = _seed_user(db_session, sa_settings, email="iso_pa@infrapulse.example.com", name="PA")
    eng = _seed_user(db_session, sa_settings, email="iso_eng@infrapulse.example.com", name="Eng")
    outsider = _seed_user(
        db_session, sa_settings, email="iso_out@infrapulse.example.com", name="Outsider"
    )
    contractor = Contractor(name="RoadWorks Co", contact_email="ops@roadworks.example.com")
    db_session.add(contractor)
    db_session.commit()
    db_session.refresh(contractor)

    proj_a = _seed_project(db_session, name="Project A", creator=pa)
    proj_b = _seed_project(db_session, name="Project B", creator=pa)
    _assign_role(db_session, user=pa, project=proj_a, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=proj_b, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=eng,
        project=proj_a,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=outsider,
        project=proj_b,
        role_code=RoleCode.PROJECT_ADMINISTRATOR,
    )

    pa_headers = _auth_header(sa_client, email=pa.email)
    eng_headers = _auth_header(sa_client, email=eng.email)
    out_headers = _auth_header(sa_client, email=outsider.email)

    zone_a = _create_zone(
        sa_client, project_id=proj_a.id, headers=pa_headers, name="Zone A", geometry=BASE_ZONE
    )
    zone_b = _create_zone(
        sa_client, project_id=proj_b.id, headers=pa_headers, name="Zone B", geometry=EQUALS_ZONE
    )

    # Unauthenticated -> 401
    assert (
        sa_client.post(f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/spatial-analysis").status_code
        == 401
    )
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/proximity-analysis"
        ).status_code
        == 401
    )

    # Field engineer holds Permission.WORK_ZONE_READ -> 200, and never sees proj_b zones
    eng_sa = sa_client.post(
        f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/spatial-analysis",
        headers=eng_headers,
    )
    assert eng_sa.status_code == 200
    assert eng_sa.json()["results"] == []

    eng_prox = sa_client.post(
        f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/proximity-analysis",
        headers=eng_headers,
    )
    assert eng_prox.status_code == 200
    assert eng_prox.json()["results"] == []

    # Outsider from proj_b cannot access proj_a -> 403
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/spatial-analysis",
            headers=out_headers,
        ).status_code
        == 403
    )

    # Cross-project zone_id lookup -> 404 concealed
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_b}/spatial-analysis",
            headers=pa_headers,
        ).status_code
        == 404
    )
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/proximity-analysis",
            headers=pa_headers,
            json={"radius_m": 100, "include_buffer": False, "comparison_zone_id": zone_b},
        ).status_code
        == 404
    )

    # Outsider from proj_b cannot access proj_a proximity-analysis -> 403
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/proximity-analysis",
            headers=out_headers,
        ).status_code
        == 403
    )

    # Self-comparison via comparison_zone_id -> 422 INVALID_COMPARISON_ZONE
    self_comp = sa_client.post(
        f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/proximity-analysis",
        headers=pa_headers,
        json={"radius_m": 100, "include_buffer": False, "comparison_zone_id": zone_a},
    )
    assert self_comp.status_code == 422
    assert self_comp.json()["error"]["code"] == "INVALID_COMPARISON_ZONE"

    # QUALITY_INSPECTOR holds Permission.WORK_ZONE_READ -> 200
    qi = _seed_user(db_session, sa_settings, email="iso_qi@infrapulse.example.com", name="QI")
    _assign_role(
        db_session, user=qi, project=proj_a, role_code=RoleCode.QUALITY_INSPECTOR
    )
    qi_headers = _auth_header(sa_client, email=qi.email)
    assert (
        sa_client.post(
            f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/spatial-analysis",
            headers=qi_headers,
        ).status_code
        == 200
    )

    # Limit truncation produces a clear warning when total > limit
    _create_zone(
        sa_client, project_id=proj_a.id, headers=pa_headers, name="Overlap 1", geometry=EQUALS_ZONE
    )
    _create_zone(
        sa_client,
        project_id=proj_a.id,
        headers=pa_headers,
        name="Overlap 2",
        geometry=PARTIAL_OVERLAP_ZONE,
    )
    limited = sa_client.post(
        f"/api/v1/projects/{proj_a.id}/work-zones/{zone_a}/spatial-analysis",
        headers=pa_headers,
        json={"include_disjoint": False, "limit": 1},
    )
    assert limited.status_code == 200
    l_body = limited.json()
    assert l_body["total_compared"] == 2
    assert l_body["returned_count"] == 1
    assert any("limit=1" in w for w in l_body["warnings"])
