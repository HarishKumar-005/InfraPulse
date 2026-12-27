"""Geo-03 backend tests: PostGIS geofence engine, accuracy/boundary rules, versioning, and RBAC."""
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_location import EvidenceLocation
from app.models.evidence_requirement import EvidenceRequirement
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.geofence_repository import GeofenceRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.evidence_service import EvidenceService
from app.services.geofence_service import GeofenceService
from tests.db_cleanup import assert_current_connection_is_test_db
from tests.test_evidence_storage_and_checklist import InMemoryEvidenceStorage

TEST_PASSWORD = "InfraPulse#Geo03Password!"

# ~550 m x ~550 m square in Chennai (80.268..80.273, 13.080..13.085)
SQUARE_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.268, 13.080],
            [80.273, 13.080],
            [80.273, 13.085],
            [80.268, 13.085],
            [80.268, 13.080],
        ]
    ],
}

# Disjoint second square ~1.5 km east
EAST_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.285, 13.080],
            [80.290, 13.080],
            [80.290, 13.085],
            [80.285, 13.085],
            [80.285, 13.080],
        ]
    ],
}

# MultiPolygon with 2 disjoint components
MULTI_ZONE = {
    "type": "MultiPolygon",
    "coordinates": [
        SQUARE_ZONE["coordinates"],
        EAST_ZONE["coordinates"],
    ],
}

# Polygon with a ~220 m x ~220 m hole in the center (80.2695..80.2715, 13.0815..13.0835)
HOLE_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.268, 13.080],
            [80.273, 13.080],
            [80.273, 13.085],
            [80.268, 13.085],
            [80.268, 13.080],
        ],
        [
            [80.2695, 13.0815],
            [80.2715, 13.0815],
            [80.2715, 13.0835],
            [80.2695, 13.0835],
            [80.2695, 13.0815],
        ],
    ],
}

# Concave L-shaped polygon (north-east quadrant missing: 80.2705..80.273, 13.0825..13.085)
L_SHAPED_ZONE = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.268, 13.080],
            [80.273, 13.080],
            [80.273, 13.0825],
            [80.2705, 13.0825],
            [80.2705, 13.085],
            [80.268, 13.085],
            [80.268, 13.080],
        ]
    ],
}


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (48, 32), color=(40, 120, 170))
    out = BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture(scope="module")
def geo03_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="geo03-test-secret-key-at-least-32-chars",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        MAX_UPLOAD_BYTES=2 * 1024 * 1024,
        MAX_IMAGE_WIDTH=1024,
        MAX_IMAGE_HEIGHT=1024,
        MAX_IMAGE_PIXELS=500_000,
        VISION_ENABLED=False,
        GEOFENCE_MAX_ACCURACY_M=100.0,
    )


@pytest.fixture
def db_connection() -> Generator[Connection]:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            assert_current_connection_is_test_db(conn)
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
def mem_storage() -> InMemoryEvidenceStorage:
    return InMemoryEvidenceStorage()


@pytest.fixture
def api_client(
    db_session: Session,
    geo03_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> Generator[TestClient]:
    app = create_app(geo03_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
    with TestClient(app) as client:
        yield client


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_zone(
    session: Session,
    *,
    project_id: uuid.UUID,
    creator_id: uuid.UUID,
    name: str,
    geojson_dict: dict[str, Any],
    zone_status: str = "ACTIVE",
) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=geojson_dict)
    zone = WorkZone(
        project_id=project_id,
        name=name,
        status=zone_status,
        geometry=geo.wkb_element,
        created_by=creator_id,
    )
    session.add(zone)
    session.flush()
    return zone


def _seed_geo03_fixture(
    session: Session,
    settings: Settings,
    *,
    zone_geojson: dict[str, Any] = SQUARE_ZONE,
) -> dict[str, Any]:
    tag = uuid.uuid4().hex[:8]
    pa = User(
        email=normalize_email(f"pa-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 PA",
        is_active=True,
    )
    cs1 = User(
        email=normalize_email(f"cs1-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 CS1",
        is_active=True,
    )
    cs2 = User(
        email=normalize_email(f"cs2-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 CS2",
        is_active=True,
    )
    fe1 = User(
        email=normalize_email(f"fe1-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 FE1",
        is_active=True,
    )
    fe2 = User(
        email=normalize_email(f"fe2-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 FE2",
        is_active=True,
    )
    qi = User(
        email=normalize_email(f"qi-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 QI",
        is_active=True,
    )
    ext_user = User(
        email=normalize_email(f"ext-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo03 External",
        is_active=True,
    )
    session.add_all([pa, cs1, cs2, fe1, fe2, qi, ext_user])
    session.flush()

    project = Project(
        name=f"Geo03 Main {tag}",
        description="Geo03 test project",
        status="ACTIVE",
        created_by=pa.id,
    )
    other_project = Project(
        name=f"Geo03 Other {tag}",
        description="Other project",
        status="ACTIVE",
        created_by=ext_user.id,
    )
    session.add_all([project, other_project])
    session.flush()

    c1 = Contractor(name=f"Geo03 C1 {tag}", status="ACTIVE")
    c2 = Contractor(name=f"Geo03 C2 {tag}", status="ACTIVE")
    session.add_all([c1, c2])
    session.flush()

    session.add_all(
        [
            ProjectContractor(
                project_id=project.id,
                contractor_id=c1.id,
                is_active=True,
                added_by_user_id=pa.id,
            ),
            ProjectContractor(
                project_id=project.id,
                contractor_id=c2.id,
                is_active=True,
                added_by_user_id=pa.id,
            ),
        ]
    )
    session.flush()

    roles_by_code = {r.code: r for r in session.scalars(select(Role))}
    for user, proj, rcode, contr in [
        (pa, project, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs1, project, RoleCode.CONTRACTOR_SUPERVISOR, c1),
        (cs2, project, RoleCode.CONTRACTOR_SUPERVISOR, c2),
        (fe1, project, RoleCode.FIELD_ENGINEER, c1),
        (fe2, project, RoleCode.FIELD_ENGINEER, c1),
        (qi, project, RoleCode.QUALITY_INSPECTOR, None),
        (ext_user, other_project, RoleCode.PROJECT_ADMINISTRATOR, None),
    ]:
        session.add(
            UserProjectRole(
                user_id=user.id,
                project_id=proj.id,
                role_id=roles_by_code[rcode.value].id,
                contractor_id=contr.id if contr else None,
                is_active=True,
            )
        )
    session.flush()

    zone_a = _seed_zone(
        session,
        project_id=project.id,
        creator_id=pa.id,
        name="Primary Square Zone",
        geojson_dict=zone_geojson,
    )
    zone_b = _seed_zone(
        session,
        project_id=project.id,
        creator_id=pa.id,
        name="East Disjoint Zone",
        geojson_dict=EAST_ZONE,
    )
    restore = session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
    assert restore is not None
    reqs = list(
        session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == restore.id,
                EvidenceRequirement.project_id.is_(None),
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    assert len(reqs) == 3

    now = datetime.now(UTC)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=c1.id,
        work_zone_id=zone_a.id,
        activity_type_id=restore.id,
        title="Geo03 Surface WP",
        status="EVIDENCE_PENDING",
        planned_start_at=now,
        planned_end_at=now + timedelta(hours=4),
        assigned_engineer_id=fe1.id,
        created_by=cs1.id,
    )
    session.add(wp)
    session.commit()

    return {
        "project": project,
        "other_project": other_project,
        "pa": pa,
        "cs1": cs1,
        "cs2": cs2,
        "fe1": fe1,
        "fe2": fe2,
        "qi": qi,
        "ext_user": ext_user,
        "zone_a": zone_a,
        "zone_b": zone_b,
        "wp": wp,
        "reqs": reqs,
    }


def _cam_meta(lat: float, lon: float, acc_m: float) -> str:
    now = datetime.now(UTC)
    return json.dumps(
        {
            "latitude": lat,
            "longitude": lon,
            "accuracy_m": acc_m,
            "location_acquired_at": (now - timedelta(seconds=3)).isoformat(),
            "photo_captured_at": (now - timedelta(seconds=1)).isoformat(),
            "capture_method": "IN_APP_CAMERA",
            "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
            "location_status": "POOR_ACCURACY" if acc_m > 100.0 else "ACQUIRED",
            "timestamp_delta_ms": 2000,
        }
    )


def test_spatial_classifications_square_boundary_and_accuracy(
    api_client: TestClient,
    db_session: Session,
    geo03_settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fx = _seed_geo03_fixture(db_session, geo03_settings, zone_geojson=SQUARE_ZONE)
    project: Project = fx["project"]
    wp: WorkPackage = fx["wp"]
    zone_a: WorkZone = fx["zone_a"]
    reqs: list[EvidenceRequirement] = fx["reqs"]
    fe1_h = _login_headers(api_client, email=fx["fe1"].email)
    jpg = _make_jpeg_bytes()

    with caplog.at_level(logging.INFO):
        # 1. Center of square (~275 m from nearest edge), acc=15m -> WITHIN_ZONE
        r_in = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[0].id),
                "location_metadata": _cam_meta(13.0825, 80.2705, 15.0),
            },
            files={"file": ("inside.jpg", jpg, "image/jpeg")},
        )
        assert r_in.status_code == 201, r_in.text
        gf_in = r_in.json()["evidence"]["geofence"]
        assert gf_in["geofence_status"] == "WITHIN_ZONE"
        assert gf_in["work_zone_id"] == str(zone_a.id)
        assert gf_in["is_point_within_geometry"] is True
        assert gf_in["distance_to_boundary_m"] > 200.0
        assert gf_in["is_advisory"] is True
        assert gf_in["is_stale"] is False

        # 2. Clearly outside square (~540 m south), acc=15m -> OUTSIDE_ZONE
        r_out = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[0].id),
                "location_metadata": _cam_meta(13.0750, 80.2705, 15.0),
            },
            files={"file": ("outside.jpg", jpg, "image/jpeg")},
        )
        assert r_out.status_code == 201
        gf_out = r_out.json()["evidence"]["geofence"]
        assert gf_out["geofence_status"] == "OUTSIDE_ZONE"
        assert gf_out["is_point_within_geometry"] is False
        assert gf_out["distance_to_boundary_m"] > 500.0

        # 3. Point on western boundary (lon=80.268, lat=13.0825), acc=5m -> BOUNDARY_UNCERTAIN
        r_edge = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[0].id),
                "location_metadata": _cam_meta(13.0825, 80.268, 5.0),
            },
            files={"file": ("on_edge.jpg", jpg, "image/jpeg")},
        )
        assert r_edge.status_code == 201
        gf_edge = r_edge.json()["evidence"]["geofence"]
        assert gf_edge["geofence_status"] == "BOUNDARY_UNCERTAIN"
        assert gf_edge["is_point_within_geometry"] is True
        assert gf_edge["distance_to_boundary_m"] == pytest.approx(0.0, abs=0.05)

        # 4. Inside (~11 m from south edge 13.080), acc=25 m -> BOUNDARY_UNCERTAIN
        r_near_in = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[1].id),
                "location_metadata": _cam_meta(13.0801, 80.2705, 25.0),
            },
            files={"file": ("near_in.jpg", jpg, "image/jpeg")},
        )
        gf_near_in = r_near_in.json()["evidence"]["geofence"]
        assert gf_near_in["geofence_status"] == "BOUNDARY_UNCERTAIN"
        assert gf_near_in["is_point_within_geometry"] is True
        assert 5.0 < gf_near_in["distance_to_boundary_m"] < 25.0

        # 5. Outside (~11 m south of 13.080), acc=25 m -> BOUNDARY_UNCERTAIN
        r_near_out = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[1].id),
                "location_metadata": _cam_meta(13.0799, 80.2705, 25.0),
            },
            files={"file": ("near_out.jpg", jpg, "image/jpeg")},
        )
        gf_near_out = r_near_out.json()["evidence"]["geofence"]
        assert gf_near_out["geofence_status"] == "BOUNDARY_UNCERTAIN"
        assert gf_near_out["is_point_within_geometry"] is False
        assert 5.0 < gf_near_out["distance_to_boundary_m"] < 25.0

        # 6. Poor accuracy (>100 m threshold) even at exact center -> LOW_ACCURACY
        r_low = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[2].id),
                "location_metadata": _cam_meta(13.0825, 80.2705, 160.0),
            },
            files={"file": ("low_acc.jpg", jpg, "image/jpeg")},
        )
        gf_low = r_low.json()["evidence"]["geofence"]
        assert gf_low["geofence_status"] == "LOW_ACCURACY"
        assert gf_low["reported_accuracy_m"] == pytest.approx(160.0)
        assert gf_low["max_accuracy_threshold_m"] == pytest.approx(100.0)
        assert gf_low["distance_to_boundary_m"] > 200.0

    # Ensure raw coordinates never appeared in server logs or audit_events
    assert "13.0825" not in caplog.text
    assert "80.2705" not in caplog.text
    audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.action == "EVIDENCE_GEOFENCE_EVALUATED",
            )
        )
    )
    assert len(audits) == 6
    for row in audits:
        payload_text = json.dumps(row.details_json)
        assert "13.0825" not in payload_text
        assert "80.2705" not in payload_text
        assert row.details_json["is_advisory"] is True


def test_multipolygon_holes_and_irregular_concave_polygons(
    api_client: TestClient,
    db_session: Session,
    geo03_settings: Settings,
) -> None:
    fx = _seed_geo03_fixture(db_session, geo03_settings, zone_geojson=MULTI_ZONE)
    project: Project = fx["project"]
    wp: WorkPackage = fx["wp"]
    reqs: list[EvidenceRequirement] = fx["reqs"]
    fe1_h = _login_headers(api_client, email=fx["fe1"].email)
    jpg = _make_jpeg_bytes()

    # MultiPolygon: point inside second disjoint component (80.2875, 13.0825) -> WITHIN_ZONE
    r_multi_in = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[0].id),
            "location_metadata": _cam_meta(13.0825, 80.2875, 10.0),
        },
        files={"file": ("multi_b.jpg", jpg, "image/jpeg")},
    )
    assert r_multi_in.json()["evidence"]["geofence"]["geofence_status"] == "WITHIN_ZONE"

    # MultiPolygon: point in the gap between the two components (80.279, 13.0825) -> OUTSIDE_ZONE
    r_multi_gap = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[0].id),
            "location_metadata": _cam_meta(13.0825, 80.279, 10.0),
        },
        files={"file": ("multi_gap.jpg", jpg, "image/jpeg")},
    )
    gf_gap = r_multi_gap.json()["evidence"]["geofence"]
    assert gf_gap["geofence_status"] == "OUTSIDE_ZONE"
    assert gf_gap["is_point_within_geometry"] is False

    # Polygon with hole: assign WP to a hole-zone and verify center of hole is OUTSIDE_ZONE
    hole_zone = _seed_zone(
        db_session,
        project_id=project.id,
        creator_id=fx["pa"].id,
        name="Hole Zone",
        geojson_dict=HOLE_ZONE,
    )
    wp.work_zone_id = hole_zone.id
    db_session.commit()

    r_hole = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[1].id),
            "location_metadata": _cam_meta(13.0825, 80.2705, 10.0),
        },
        files={"file": ("in_hole.jpg", jpg, "image/jpeg")},
    )
    gf_hole = r_hole.json()["evidence"]["geofence"]
    assert gf_hole["geofence_status"] == "OUTSIDE_ZONE"
    assert gf_hole["is_point_within_geometry"] is False
    assert 90.0 < gf_hole["distance_to_boundary_m"] < 130.0

    # Ring inside polygon near hole rim (~11 m from hole edge 13.0815), acc=25m
    r_hole_rim = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[1].id),
            "location_metadata": _cam_meta(13.0814, 80.2705, 25.0),
        },
        files={"file": ("near_hole.jpg", jpg, "image/jpeg")},
    )
    gf_rim = r_hole_rim.json()["evidence"]["geofence"]
    assert gf_rim["geofence_status"] == "BOUNDARY_UNCERTAIN"
    assert gf_rim["is_point_within_geometry"] is True

    # Irregular L-shaped concave polygon: point in concave cutout (80.2720, 13.0840) is OUTSIDE_ZONE
    l_zone = _seed_zone(
        db_session,
        project_id=project.id,
        creator_id=fx["pa"].id,
        name="L-Shaped Corridor",
        geojson_dict=L_SHAPED_ZONE,
    )
    wp.work_zone_id = l_zone.id
    db_session.commit()

    r_notch = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[2].id),
            "location_metadata": _cam_meta(13.0840, 80.2720, 10.0),
        },
        files={"file": ("l_notch.jpg", jpg, "image/jpeg")},
    )
    gf_notch = r_notch.json()["evidence"]["geofence"]
    assert gf_notch["geofence_status"] == "OUTSIDE_ZONE"
    assert gf_notch["is_point_within_geometry"] is False


def test_location_quality_provenance_missing_invalid_and_zone_authority(
    api_client: TestClient,
    db_session: Session,
    geo03_settings: Settings,
) -> None:
    fx = _seed_geo03_fixture(db_session, geo03_settings, zone_geojson=SQUARE_ZONE)
    project: Project = fx["project"]
    wp: WorkPackage = fx["wp"]
    zone_a: WorkZone = fx["zone_a"]
    reqs: list[EvidenceRequirement] = fx["reqs"]
    fe1_h = _login_headers(api_client, email=fx["fe1"].email)
    qi_h = _login_headers(api_client, email=fx["qi"].email)
    jpg = _make_jpeg_bytes()

    # 1. Existing-photo submission-time location INSIDE Zone B, NOT assigned Zone A -> OUTSIDE_ZONE
    # Proves authority uses WP's assigned Zone A, never Zone B!
    sub_meta = json.dumps(
        {
            "latitude": 13.0825,
            "longitude": 80.2875,
            "accuracy_m": 12.0,
            "location_acquired_at": (datetime.now(UTC) - timedelta(seconds=3)).isoformat(),
            "photo_captured_at": None,
            "capture_method": "EXISTING_PHOTO",
            "location_provenance": "SUBMISSION_TIME_DEVICE_FIX",
            "location_status": "ACQUIRED",
        }
    )
    r_sub = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id), "location_metadata": sub_meta},
        files={"file": ("existing_in_zone_b.jpg", jpg, "image/jpeg")},
    )
    assert r_sub.status_code == 201
    gf_sub = r_sub.json()["evidence"]["geofence"]
    assert gf_sub["geofence_status"] == "OUTSIDE_ZONE"
    assert gf_sub["work_zone_id"] == str(zone_a.id)
    assert gf_sub["location_provenance"] == "SUBMISSION_TIME_DEVICE_FIX"
    assert "submission-time reading; original capture location not established" in gf_sub["reason"]

    # 2. Legacy upload (no location_metadata) -> NOT_CHECKED
    r_legacy = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[1].id)},
        files={"file": ("legacy.jpg", jpg, "image/jpeg")},
    )
    assert r_legacy.status_code == 201
    gf_legacy = r_legacy.json()["evidence"]["geofence"]
    assert gf_legacy["geofence_status"] == "NOT_CHECKED"

    # 3. Continue Without Location (SKIPPED) -> NOT_CHECKED
    skipped_meta = json.dumps(
        {
            "latitude": None,
            "longitude": None,
            "accuracy_m": None,
            "location_acquired_at": None,
            "photo_captured_at": (datetime.now(UTC) - timedelta(seconds=2)).isoformat(),
            "capture_method": "IN_APP_CAMERA",
            "location_provenance": "NONE",
            "location_status": "SKIPPED",
        }
    )
    r_skip = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[2].id), "location_metadata": skipped_meta},
        files={"file": ("skipped.jpg", jpg, "image/jpeg")},
    )
    assert r_skip.status_code == 201
    assert r_skip.json()["evidence"]["geofence"]["geofence_status"] == "NOT_CHECKED"

    # 4. Client cannot manipulate re-evaluation by supplying a different work_zone_id
    ev_sub_id = r_sub.json()["evidence"]["id"]
    r_spoof = api_client.post(
        f"/api/v1/projects/{project.id}/evidence/{ev_sub_id}/geofence/re-evaluate",
        headers=qi_h,
        json={"work_zone_id": str(fx["zone_b"].id)},
    )
    assert r_spoof.status_code == 422

    # 5. Multiple photos retain their own independent geofence statuses in checklist
    r_chk = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
        headers=qi_h,
    )
    assert r_chk.status_code == 200
    items_by_code = {item["code"]: item for item in r_chk.json()["items"]}
    ev0_gf = items_by_code[reqs[0].code]["evidence_items"][0]["geofence"]
    ev1_gf = items_by_code[reqs[1].code]["evidence_items"][0]["geofence"]
    ev2_gf = items_by_code[reqs[2].code]["evidence_items"][0]["geofence"]
    assert ev0_gf["geofence_status"] == "OUTSIDE_ZONE"
    assert ev1_gf["geofence_status"] == "NOT_CHECKED"
    assert ev2_gf["geofence_status"] == "NOT_CHECKED"

    # 6. OUTSIDE_ZONE never blocks submission for inspection or human ACCEPTED decision
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe1_h,
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/inspection-decision",
            headers=qi_h,
            json={"decision": "ACCEPTED", "comments": "Verified physically on site."},
        ).status_code
        == 200
    )


def test_geometry_change_staleness_re_evaluation_rbac_and_failure_resilience(
    api_client: TestClient,
    db_session: Session,
    geo03_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> None:
    fx = _seed_geo03_fixture(db_session, geo03_settings, zone_geojson=SQUARE_ZONE)
    project: Project = fx["project"]
    other_project: Project = fx["other_project"]
    wp: WorkPackage = fx["wp"]
    zone_a: WorkZone = fx["zone_a"]
    reqs: list[EvidenceRequirement] = fx["reqs"]

    fe1_h = _login_headers(api_client, email=fx["fe1"].email)
    fe2_h = _login_headers(api_client, email=fx["fe2"].email)
    cs1_h = _login_headers(api_client, email=fx["cs1"].email)
    cs2_h = _login_headers(api_client, email=fx["cs2"].email)
    pa_h = _login_headers(api_client, email=fx["pa"].email)
    qi_h = _login_headers(api_client, email=fx["qi"].email)
    ext_h = _login_headers(api_client, email=fx["ext_user"].email)
    jpg = _make_jpeg_bytes()

    # Upload one legacy photo (NOT_CHECKED) + one GPS photo initially OUTSIDE_ZONE
    r_noloc = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[2].id)},
        files={"file": ("legacy_before_move.jpg", jpg, "image/jpeg")},
    )
    assert r_noloc.status_code == 201
    assert r_noloc.json()["evidence"]["geofence"]["geofence_status"] == "NOT_CHECKED"

    r_up = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[0].id),
            "location_metadata": _cam_meta(13.0825, 80.2875, 10.0),
        },
        files={"file": ("moved_zone.jpg", jpg, "image/jpeg")},
    )
    assert r_up.status_code == 201
    ev_id = r_up.json()["evidence"]["id"]
    assert r_up.json()["evidence"]["geofence"]["geofence_status"] == "OUTSIDE_ZONE"
    assert r_up.json()["evidence"]["geofence"]["is_stale"] is False

    # Mutate zone_a geometry to EAST_ZONE (which covers 13.0825, 80.2875)
    new_geo = WorkZoneRepository().validate_and_normalize_geometry(
        db_session, geojson_dict=EAST_ZONE
    )
    zone_a.geometry = new_geo.wkb_element
    db_session.commit()

    # Checklist preserves historical OUTSIDE_ZONE as is_stale=True,
    # while NOT_CHECKED does NOT become falsely stale on geometry edit!
    r_chk_stale = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
        headers=qi_h,
    )
    assert r_chk_stale.status_code == 200
    items_stale = {item["code"]: item for item in r_chk_stale.json()["items"]}
    gf_stale = items_stale[reqs[0].code]["evidence_items"][0]["geofence"]
    gf_noloc = items_stale[reqs[2].code]["evidence_items"][0]["geofence"]
    assert gf_stale["geofence_status"] == "OUTSIDE_ZONE"
    assert gf_stale["is_stale"] is True
    assert "changed since this geofence check ran" in gf_stale["stale_reason"]
    assert gf_noloc["geofence_status"] == "NOT_CHECKED"
    assert gf_noloc["is_stale"] is False

    # Unauthorized roles (unassigned FE2, wrong contractor CS2) get 403 on GET & POST;
    # CS1 and assigned FE1 can GET (read), but get 403 on mutating POST /re-evaluate!
    for h in (fe2_h, cs2_h):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence",
                headers=h,
            ).status_code
            == 403
        )
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence/re-evaluate",
                headers=h,
            ).status_code
            == 403
        )
    for read_only_h in (cs1_h, fe1_h):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence",
                headers=read_only_h,
            ).status_code
            == 200
        )
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence/re-evaluate",
                headers=read_only_h,
            ).status_code
            == 403
        )
    assert (
        api_client.get(
            f"/api/v1/projects/{other_project.id}/evidence/{ev_id}/geofence",
            headers=ext_h,
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{other_project.id}/evidence/{ev_id}/geofence/re-evaluate",
            headers=ext_h,
        ).status_code
        == 404
    )

    # Authorized QI & PA can re-evaluate against updated geometry -> appends seq=2 & seq=3
    r_re = api_client.post(
        f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence/re-evaluate",
        headers=qi_h,
    )
    assert r_re.status_code == 200
    re_body = r_re.json()
    assert len(re_body["history"]) == 2
    assert re_body["history"][0]["evaluation_sequence"] == 1
    assert re_body["history"][0]["geofence_status"] == "OUTSIDE_ZONE"
    assert re_body["history"][1]["evaluation_sequence"] == 2
    assert re_body["history"][1]["geofence_status"] == "WITHIN_ZONE"
    assert re_body["latest_check"]["is_stale"] is False

    r_re_pa = api_client.post(
        f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence/re-evaluate",
        headers=pa_h,
    )
    assert r_re_pa.status_code == 200
    assert len(r_re_pa.json()["history"]) == 3

    # Exact threshold boundary: accuracy_m == 100.0 -> WITHIN_ZONE, 100.01 -> LOW_ACCURACY
    r_acc_ok = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[1].id),
            "location_metadata": _cam_meta(13.0825, 80.2875, 100.0),
        },
        files={"file": ("acc_exact_100.jpg", jpg, "image/jpeg")},
    )
    assert r_acc_ok.json()["evidence"]["geofence"]["geofence_status"] == "WITHIN_ZONE"

    r_acc_over = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[1].id),
            "location_metadata": _cam_meta(13.0825, 80.2875, 100.01),
        },
        files={"file": ("acc_over_100.jpg", jpg, "image/jpeg")},
    )
    assert r_acc_over.json()["evidence"]["geofence"]["geofence_status"] == "LOW_ACCURACY"

    # Archived project blocks mutating re-evaluation with 409 PROJECT_ARCHIVED
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch = api_client.post(
        f"/api/v1/projects/{project.id}/evidence/{ev_id}/geofence/re-evaluate",
        headers=qi_h,
    )
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"
    project.status = "ACTIVE"
    db_session.commit()

    # Failed geofence evaluation does not corrupt upload AND writes failure audit event
    class _FailingGeofenceRepo(GeofenceRepository):
        def measure_point_against_work_zone(self, *args: object, **kwargs: object) -> Any:
            raise RuntimeError("Simulated PostGIS query failure")

    from app.services.authorization_service import AuthorizationService

    fe_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=fx["fe1"],
        project_id=project.id,
    )
    resilient_svc = EvidenceService(
        storage=mem_storage,
        geofence_repo=_FailingGeofenceRepo(),
    )
    upload_res = resilient_svc.upload_evidence(
        db_session,
        auth=fe_auth,
        work_package_id=wp.id,
        requirement_id=reqs[1].id,
        raw_bytes=jpg,
        declared_content_type="image/jpeg",
        raw_filename="resilient.jpg",
        settings=geo03_settings,
        raw_location_metadata=_cam_meta(13.0825, 80.2875, 10.0),
    )
    assert upload_res.evidence.geofence is not None
    assert upload_res.evidence.geofence.geofence_status == "CHECK_FAILED"
    assert db_session.get(Evidence, upload_res.evidence.id) is not None
    assert upload_res.evidence.object_key in mem_storage.objects
    fail_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(upload_res.evidence.id),
            AuditEvent.action == "EVIDENCE_GEOFENCE_EVALUATION_FAILED",
        )
    )
    assert fail_audit is not None
    assert fail_audit.details_json["geofence_status"] == "CHECK_FAILED"


def test_direct_service_invalid_location_and_zone_unavailable(
    db_session: Session,
    geo03_settings: Settings,
) -> None:
    fx = _seed_geo03_fixture(db_session, geo03_settings, zone_geojson=SQUARE_ZONE)
    project: Project = fx["project"]
    wp: WorkPackage = fx["wp"]
    reqs: list[EvidenceRequirement] = fx["reqs"]
    fe1: User = fx["fe1"]

    from app.models.evidence_submission import EvidenceSubmission
    from app.services.authorization_service import AuthorizationService

    fe_auth = AuthorizationService().resolve_project_context(
        db_session, user=fe1, project_id=project.id
    )
    sub = EvidenceSubmission(
        work_package_id=wp.id,
        submitted_by=fe1.id,
        submission_number=1,
        status="DRAFT",
        submitted_at=datetime.now(UTC),
    )
    db_session.add(sub)
    db_session.flush()

    ev_invalid = Evidence(
        submission_id=sub.id,
        work_package_id=wp.id,
        requirement_id=reqs[0].id,
        object_key=f"projects/{project.id}/geo03/invalid.jpg",
        original_filename="invalid.jpg",
        content_type="image/jpeg",
        size_bytes=512,
        sha256="b" * 64,
        width=40,
        height=30,
        uploaded_by=fe1.id,
        uploaded_at=datetime.now(UTC),
        status="STORED",
    )
    db_session.add(ev_invalid)
    db_session.flush()
    db_session.add(
        EvidenceLocation(
            evidence_id=ev_invalid.id,
            capture_method="IN_APP_CAMERA",
            location_provenance="NONE",
            location_status="INVALID",
            photo_captured_at=datetime.now(UTC),
        )
    )
    db_session.commit()

    svc = GeofenceService()
    loaded = db_session.scalar(select(Evidence).where(Evidence.id == ev_invalid.id))
    assert loaded is not None
    chk_invalid = svc.evaluate_for_evidence(
        db_session,
        evidence=loaded,
        wp=wp,
        auth=fe_auth,
        settings=geo03_settings,
        trigger_source="UPLOAD",
    )
    assert chk_invalid is not None
    assert chk_invalid.geofence_status == "INVALID_LOCATION"

    # Simulate missing/unusable work-zone context via mocked repo -> ZONE_UNAVAILABLE
    class _MissingZoneRepo(GeofenceRepository):
        def get_zone_geometry_context(self, *args: object, **kwargs: object) -> None:
            return None

    ev_valid_loc = Evidence(
        submission_id=sub.id,
        work_package_id=wp.id,
        requirement_id=reqs[1].id,
        object_key=f"projects/{project.id}/geo03/valid_loc.jpg",
        original_filename="valid_loc.jpg",
        content_type="image/jpeg",
        size_bytes=512,
        sha256="c" * 64,
        width=40,
        height=30,
        uploaded_by=fe1.id,
        uploaded_at=datetime.now(UTC),
        status="STORED",
    )
    db_session.add(ev_valid_loc)
    db_session.flush()
    db_session.add(
        EvidenceLocation(
            evidence_id=ev_valid_loc.id,
            location_point=func.ST_SetSRID(func.ST_MakePoint(80.2705, 13.0825), 4326),
            latitude=13.0825,
            longitude=80.2705,
            accuracy_m=10.0,
            location_acquired_at=datetime.now(UTC),
            photo_captured_at=datetime.now(UTC),
            capture_method="IN_APP_CAMERA",
            location_provenance="CAPTURE_TIME_DEVICE_FIX",
            location_status="ACQUIRED",
            timestamp_delta_ms=0,
        )
    )
    db_session.commit()

    loaded_valid = db_session.scalar(select(Evidence).where(Evidence.id == ev_valid_loc.id))
    assert loaded_valid is not None
    chk_zone_missing = GeofenceService(geofence_repo=_MissingZoneRepo()).evaluate_for_evidence(
        db_session,
        evidence=loaded_valid,
        wp=wp,
        auth=fe_auth,
        settings=geo03_settings,
        trigger_source="UPLOAD",
    )
    assert chk_zone_missing is not None
    assert chk_zone_missing.geofence_status == "ZONE_UNAVAILABLE"
    assert (
        db_session.scalar(
            select(func.count(EvidenceGeofenceCheck.id)).where(
                EvidenceGeofenceCheck.evidence_id.in_((ev_invalid.id, ev_valid_loc.id))
            )
        )
        == 2
    )
