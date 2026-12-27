"""Geo-02 backend tests: location persistence, PostGIS geometry, validation, and rollback."""
from __future__ import annotations

import hashlib
import json
import logging
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_location import EvidenceLocation
from app.models.evidence_requirement import EvidenceRequirement
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.authorization_service import AuthorizationService
from app.services.evidence_service import EvidenceService
from tests.db_cleanup import assert_current_connection_is_test_db
from tests.test_evidence_storage_and_checklist import InMemoryEvidenceStorage

TEST_PASSWORD = "InfraPulse#Geo02Password!"
POLY_ZONE = {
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


def _make_jpeg_with_gps_exif() -> bytes:
    """Create a valid JPEG containing private EXIF tags to confirm EXIF stripping remains active."""
    img = Image.new("RGB", (48, 32), color=(40, 110, 160))
    out = BytesIO()
    exif = img.getexif()
    exif[274] = 6  # Orientation tag
    exif[315] = "Private Photographer Name"
    img.save(out, format="JPEG", exif=exif.tobytes())
    return out.getvalue()


@pytest.fixture(scope="module")
def geo02_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="geo02-test-secret-key-at-least-32-chars",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        MAX_UPLOAD_BYTES=2 * 1024 * 1024,
        MAX_IMAGE_WIDTH=1024,
        MAX_IMAGE_HEIGHT=1024,
        MAX_IMAGE_PIXELS=500_000,
        VISION_ENABLED=False,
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
    geo02_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> Generator[TestClient]:
    app = create_app(geo02_settings)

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


def _seed_geo02_fixture(
    session: Session,
    settings: Settings,
) -> dict[str, object]:
    tag = uuid.uuid4().hex[:8]
    pa = User(
        email=normalize_email(f"pa-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 PA",
        is_active=True,
    )
    cs1 = User(
        email=normalize_email(f"cs1-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 CS1",
        is_active=True,
    )
    cs2 = User(
        email=normalize_email(f"cs2-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 CS2",
        is_active=True,
    )
    fe1 = User(
        email=normalize_email(f"fe1-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 FE1",
        is_active=True,
    )
    fe2 = User(
        email=normalize_email(f"fe2-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 FE2",
        is_active=True,
    )
    qi = User(
        email=normalize_email(f"qi-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 QI",
        is_active=True,
    )
    ext_user = User(
        email=normalize_email(f"ext-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="Geo02 External",
        is_active=True,
    )
    session.add_all([pa, cs1, cs2, fe1, fe2, qi, ext_user])
    session.flush()

    project = Project(
        name=f"Geo02 Main {tag}",
        description="Geo02 test project",
        status="ACTIVE",
        created_by=pa.id,
    )
    other_project = Project(
        name=f"Geo02 Other {tag}",
        description="Other project",
        status="ACTIVE",
        created_by=ext_user.id,
    )
    session.add_all([project, other_project])
    session.flush()

    c1 = Contractor(name=f"Geo02 C1 {tag}", status="ACTIVE")
    c2 = Contractor(name=f"Geo02 C2 {tag}", status="ACTIVE")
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

    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=POLY_ZONE)
    zone = WorkZone(
        project_id=project.id,
        name="Geo02 Corridor Zone",
        status="ACTIVE",
        geometry=geo.wkb_element,
        created_by=pa.id,
    )
    session.add(zone)
    session.flush()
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
        work_zone_id=zone.id,
        activity_type_id=restore.id,
        title="Geo02 Surface Package",
        status="EVIDENCE_PENDING",
        planned_start_at=now,
        planned_end_at=now + timedelta(hours=4),
        assigned_engineer_id=fe1.id,
        created_by=cs1.id,
    )
    session.add(wp)
    session.commit()

    return {
        "tag": tag,
        "project": project,
        "other_project": other_project,
        "pa": pa,
        "cs1": cs1,
        "cs2": cs2,
        "fe1": fe1,
        "fe2": fe2,
        "qi": qi,
        "ext_user": ext_user,
        "zone": zone,
        "wp": wp,
        "reqs": reqs,
    }


def test_evidence_location_persistence_provenance_legacy_and_rework(
    api_client: TestClient,
    db_session: Session,
    geo02_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fx = _seed_geo02_fixture(db_session, geo02_settings)
    project: Project = fx["project"]  # type: ignore[assignment]
    wp: WorkPackage = fx["wp"]  # type: ignore[assignment]
    reqs: list[EvidenceRequirement] = fx["reqs"]  # type: ignore[assignment]
    fe1: User = fx["fe1"]  # type: ignore[assignment]
    fe2: User = fx["fe2"]  # type: ignore[assignment]
    cs1: User = fx["cs1"]  # type: ignore[assignment]
    cs2: User = fx["cs2"]  # type: ignore[assignment]
    qi: User = fx["qi"]  # type: ignore[assignment]
    ext_user: User = fx["ext_user"]  # type: ignore[assignment]

    fe1_h = _login_headers(api_client, email=fe1.email)
    fe2_h = _login_headers(api_client, email=fe2.email)
    cs1_h = _login_headers(api_client, email=cs1.email)
    cs2_h = _login_headers(api_client, email=cs2.email)
    qi_h = _login_headers(api_client, email=qi.email)
    ext_h = _login_headers(api_client, email=ext_user.email)

    jpg_bytes = _make_jpeg_with_gps_exif()
    now = datetime.now(UTC)

    # 1. In-app camera capture with valid fix -> PostGIS POINT(4326), EXIF stripped, safe audit
    acquired_at = now - timedelta(seconds=8)
    captured_at = now - timedelta(seconds=6)
    camera_meta = {
        "latitude": 13.082715,
        "longitude": 80.270712,
        "accuracy_m": 12.4,
        "location_acquired_at": acquired_at.isoformat(),
        "photo_captured_at": captured_at.isoformat(),
        "capture_method": "IN_APP_CAMERA",
        "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
        "location_status": "ACQUIRED",
        "timestamp_delta_ms": 2000,
        "status_detail": "Fresh device fix acquired (±12.4 m).",
    }
    with caplog.at_level(logging.INFO):
        r_cam = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[0].id),
                "location_metadata": json.dumps(camera_meta),
            },
            files={"file": ("camera_shot.jpg", jpg_bytes, "image/jpeg")},
        )
    assert r_cam.status_code == 201, r_cam.text
    ev_cam = r_cam.json()["evidence"]
    ev_cam_id = uuid.UUID(ev_cam["id"])
    assert ev_cam["location"] is not None
    assert ev_cam["location"]["latitude"] == pytest.approx(13.082715)
    assert ev_cam["location"]["longitude"] == pytest.approx(80.270712)
    assert ev_cam["location"]["accuracy_m"] == pytest.approx(12.4)
    assert ev_cam["location"]["capture_method"] == "IN_APP_CAMERA"
    assert ev_cam["location"]["location_provenance"] == "CAPTURE_TIME_DEVICE_FIX"
    assert ev_cam["location"]["location_status"] == "ACQUIRED"
    assert ev_cam["location"]["timestamp_delta_ms"] == 2000

    # Verify PostGIS POINT SRID 4326 persisted accurately in PostgreSQL
    pg_point = db_session.execute(
        text(
            "SELECT ST_SRID(location_point), GeometryType(location_point), "
            "ST_X(location_point), ST_Y(location_point) "
            "FROM evidence_locations WHERE evidence_id = :eid"
        ),
        {"eid": ev_cam_id},
    ).one()
    assert pg_point[0] == 4326
    assert pg_point[1] == "POINT"
    assert pg_point[2] == pytest.approx(80.270712)
    assert pg_point[3] == pytest.approx(13.082715)

    # Confirm EXIF stripping + SHA-256 integrity intact
    stored_bytes = mem_storage.objects[ev_cam["object_key"]]
    assert ev_cam["sha256"] == hashlib.sha256(stored_bytes).hexdigest()
    assert b"Private Photographer Name" not in stored_bytes
    with Image.open(BytesIO(stored_bytes)) as normalized_img:
        assert len(normalized_img.getexif()) == 0

    # Confirm audit payload has safe non-coordinate flags only and logs do not contain raw coords
    audit_row = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(ev_cam_id),
            AuditEvent.action == "EVIDENCE_UPLOADED",
        )
    )
    assert audit_row is not None
    assert audit_row.details_json["has_location_metadata"] is True
    assert audit_row.details_json["capture_method"] == "IN_APP_CAMERA"
    assert audit_row.details_json["location_provenance"] == "CAPTURE_TIME_DEVICE_FIX"
    assert audit_row.details_json["has_coordinates"] is True
    assert "latitude" not in audit_row.details_json
    assert "longitude" not in audit_row.details_json
    assert "13.082715" not in json.dumps(audit_row.details_json)
    assert "13.082715" not in caplog.text
    assert "80.270712" not in caplog.text

    # 2. Existing-photo submission-time location + server POOR_ACCURACY normalization (> 100 m)
    existing_sub_meta = {
        "latitude": 13.083500,
        "longitude": 80.271500,
        "accuracy_m": 185.0,
        "location_acquired_at": (now - timedelta(seconds=3)).isoformat(),
        "photo_captured_at": None,
        "capture_method": "EXISTING_PHOTO",
        "location_provenance": "SUBMISSION_TIME_DEVICE_FIX",
        "location_status": "ACQUIRED",  # server should normalize to POOR_ACCURACY
        "timestamp_delta_ms": None,
        "status_detail": "Low precision submission fix.",
    }
    r_existing = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[1].id),
            "location_metadata": json.dumps(existing_sub_meta),
        },
        files={"file": ("gallery_surface.jpg", jpg_bytes, "image/jpeg")},
    )
    assert r_existing.status_code == 201, r_existing.text
    ev_existing = r_existing.json()["evidence"]
    assert ev_existing["location"]["capture_method"] == "EXISTING_PHOTO"
    assert ev_existing["location"]["location_provenance"] == "SUBMISSION_TIME_DEVICE_FIX"
    assert ev_existing["location"]["location_status"] == "POOR_ACCURACY"
    assert ev_existing["location"]["photo_captured_at"] is None
    assert ev_existing["location"]["timestamp_delta_ms"] is None

    # 3. Continue Without Location (SKIPPED) + denial/timeout/unavailable statuses (multiple photos)
    for idx, (method, loc_status) in enumerate(
        [
            ("IN_APP_CAMERA", "SKIPPED"),
            ("EXISTING_PHOTO", "PERMISSION_DENIED"),
            ("EXISTING_PHOTO", "TIMEOUT"),
            ("EXISTING_PHOTO", "POSITION_UNAVAILABLE"),
        ]
    ):
        noloc_meta = {
            "latitude": None,
            "longitude": None,
            "accuracy_m": None,
            "location_acquired_at": None,
            "photo_captured_at": (now - timedelta(seconds=2)).isoformat()
            if method == "IN_APP_CAMERA"
            else None,
            "capture_method": method,
            "location_provenance": "NONE",
            "location_status": loc_status,
            "timestamp_delta_ms": None,
        }
        r_noloc = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
            headers=fe1_h,
            data={
                "requirement_id": str(reqs[2].id),
                "location_metadata": json.dumps(noloc_meta),
            },
            files={"file": (f"noloc_{idx}.jpg", jpg_bytes, "image/jpeg")},
        )
        assert r_noloc.status_code == 201, r_noloc.text
        loc_dto = r_noloc.json()["evidence"]["location"]
        assert loc_dto["location_provenance"] == "NONE"
        assert loc_dto["location_status"] == loc_status
        assert loc_dto["latitude"] is None
        assert loc_dto["longitude"] is None

    # 4. Legacy upload without location_metadata field succeeds with location=None
    r_legacy = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("legacy_client.jpg", jpg_bytes, "image/jpeg")},
    )
    assert r_legacy.status_code == 201, r_legacy.text
    ev_legacy = r_legacy.json()["evidence"]
    assert ev_legacy["location"] is None

    # 5. Checklist preserves exact per-photo location pairing across multiple photos
    r_chk = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
        headers=qi_h,
    )
    assert r_chk.status_code == 200
    items_by_code = {row["code"]: row for row in r_chk.json()["items"]}
    req0_evs = {ev["id"]: ev for ev in items_by_code[reqs[0].code]["evidence_items"]}
    assert req0_evs[ev_cam["id"]]["location"]["latitude"] == pytest.approx(13.082715)
    assert req0_evs[ev_legacy["id"]]["location"] is None
    assert len(items_by_code[reqs[2].code]["evidence_items"]) == 4
    statuses_req2 = [
        ev["location"]["location_status"] for ev in items_by_code[reqs[2].code]["evidence_items"]
    ]
    assert statuses_req2 == ["SKIPPED", "PERMISSION_DENIED", "TIMEOUT", "POSITION_UNAVAILABLE"]

    # 6. Authz visibility: CS1 allowed; CS2, FE2 (unassigned), ext_user denied
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
            headers=cs1_h,
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/history",
            headers=qi_h,
        ).status_code
        == 200
    )
    for denied_h in (cs2_h, fe2_h):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
                headers=denied_h,
            ).status_code
            == 403
        )
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/checklist",
            headers=ext_h,
        ).status_code
        == 403
    )

    # 7. Submit -> Rework -> Reopen -> Cycle 2 preserves distinct location metadata per cycle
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
            json={
                "decision": "REWORK_REQUIRED",
                "rework_reasons": ["Reshoot after edge sealing"],
            },
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/reopen-for-rework",
            headers=fe1_h,
            json={"reviewed_rework_reasons": True, "notes": "Resealed"},
        ).status_code
        == 200
    )
    cycle2_meta = {
        "latitude": 13.084444,
        "longitude": 80.274444,
        "accuracy_m": 6.5,
        "location_acquired_at": (datetime.now(UTC) - timedelta(seconds=4)).isoformat(),
        "photo_captured_at": (datetime.now(UTC) - timedelta(seconds=3)).isoformat(),
        "capture_method": "IN_APP_CAMERA",
        "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
        "location_status": "ACQUIRED",
        "timestamp_delta_ms": 1000,
    }
    r_c2 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[0].id),
            "location_metadata": json.dumps(cycle2_meta),
        },
        files={"file": ("cycle2_cam.jpg", jpg_bytes, "image/jpeg")},
    )
    assert r_c2.status_code == 201

    r_hist = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence/history",
        headers=qi_h,
    )
    assert r_hist.status_code == 200
    subs = r_hist.json()["submissions"]
    assert len(subs) == 2
    assert subs[0]["evidence_items"][0]["location"]["latitude"] == pytest.approx(13.082715)
    assert subs[1]["evidence_items"][0]["location"]["latitude"] == pytest.approx(13.084444)


@pytest.mark.parametrize(
    ("label", "payload_raw"),
    [
        ("malformed_json", "{not-json"),
        ("non_object_json", "[1, 2, 3]"),
        (
            "non_finite_nan",
            '{"latitude": NaN, "longitude": 80.27, "accuracy_m": 10, '
            '"location_acquired_at": "2026-12-09T10:00:00Z", '
            '"photo_captured_at": "2026-12-09T10:00:01Z", '
            '"capture_method": "IN_APP_CAMERA", '
            '"location_provenance": "CAPTURE_TIME_DEVICE_FIX", '
            '"location_status": "ACQUIRED"}',
        ),
        (
            "lat_out_of_range_high",
            json.dumps(
                {
                    "latitude": 91.5,
                    "longitude": 80.27,
                    "accuracy_m": 10.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "lon_out_of_range_low",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": -181.2,
                    "accuracy_m": 10.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "boolean_coordinate",
            json.dumps(
                {
                    "latitude": True,
                    "longitude": 80.27,
                    "accuracy_m": 10.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "non_positive_accuracy",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "excessive_accuracy",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 250000.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "naive_datetime",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": "2026-12-09T10:00:00",
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "future_clock_skew",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": (datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
                    "photo_captured_at": (datetime.now(UTC) + timedelta(minutes=15)).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "stale_past_age",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": (datetime.now(UTC) - timedelta(hours=36)).isoformat(),
                    "photo_captured_at": (datetime.now(UTC) - timedelta(hours=36)).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "camera_sub_provenance_mismatch",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "SUBMISSION_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "existing_photo_capture_provenance_mismatch",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": None,
                    "capture_method": "EXISTING_PHOTO",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "existing_photo_claims_capture_time",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "EXISTING_PHOTO",
                    "location_provenance": "SUBMISSION_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "camera_missing_photo_captured_at",
            json.dumps(
                {
                    "latitude": None,
                    "longitude": None,
                    "accuracy_m": None,
                    "location_acquired_at": None,
                    "photo_captured_at": None,
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "NONE",
                    "location_status": "SKIPPED",
                }
            ),
        ),
        (
            "none_provenance_with_coords",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": datetime.now(UTC).isoformat(),
                    "photo_captured_at": None,
                    "capture_method": "EXISTING_PHOTO",
                    "location_provenance": "NONE",
                    "location_status": "SKIPPED",
                }
            ),
        ),
        (
            "none_provenance_with_acquired_status",
            json.dumps(
                {
                    "latitude": None,
                    "longitude": None,
                    "accuracy_m": None,
                    "location_acquired_at": None,
                    "photo_captured_at": None,
                    "capture_method": "EXISTING_PHOTO",
                    "location_provenance": "NONE",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "delta_window_exceeded",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": (datetime.now(UTC) - timedelta(minutes=12)).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                }
            ),
        ),
        (
            "forged_timestamp_delta",
            json.dumps(
                {
                    "latitude": 13.08,
                    "longitude": 80.27,
                    "accuracy_m": 12.0,
                    "location_acquired_at": (datetime.now(UTC) - timedelta(seconds=5)).isoformat(),
                    "photo_captured_at": datetime.now(UTC).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                    "timestamp_delta_ms": 99999,
                }
            ),
        ),
        (
            "extra_forbidden_field",
            json.dumps(
                {
                    "latitude": None,
                    "longitude": None,
                    "accuracy_m": None,
                    "location_acquired_at": None,
                    "photo_captured_at": None,
                    "capture_method": "EXISTING_PHOTO",
                    "location_provenance": "NONE",
                    "location_status": "SKIPPED",
                    "geofence_passed": True,
                }
            ),
        ),
    ],
)
def test_invalid_location_metadata_rejected_before_storage(
    api_client: TestClient,
    db_session: Session,
    geo02_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
    label: str,
    payload_raw: str,
) -> None:
    fx = _seed_geo02_fixture(db_session, geo02_settings)
    project: Project = fx["project"]  # type: ignore[assignment]
    wp: WorkPackage = fx["wp"]  # type: ignore[assignment]
    reqs: list[EvidenceRequirement] = fx["reqs"]  # type: ignore[assignment]
    fe1: User = fx["fe1"]  # type: ignore[assignment]
    fe1_h = _login_headers(api_client, email=fe1.email)

    r_bad = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp.id}/evidence",
        headers=fe1_h,
        data={
            "requirement_id": str(reqs[0].id),
            "location_metadata": payload_raw,
        },
        files={"file": (f"{label}.jpg", _make_jpeg_with_gps_exif(), "image/jpeg")},
    )
    assert r_bad.status_code == 422, f"{label}: {r_bad.text}"
    assert r_bad.json()["error"]["code"] == "INVALID_LOCATION_METADATA"
    assert len(mem_storage.objects) == 0
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(Evidence.work_package_id == wp.id)
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(EvidenceLocation.id)).where(
                EvidenceLocation.evidence_id.in_(
                    select(Evidence.id).where(Evidence.work_package_id == wp.id)
                )
            )
        )
        == 0
    )


def test_location_write_failure_rolls_back_evidence_and_cleans_up_storage(
    db_session: Session,
    geo02_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> None:
    fx = _seed_geo02_fixture(db_session, geo02_settings)
    project: Project = fx["project"]  # type: ignore[assignment]
    wp: WorkPackage = fx["wp"]  # type: ignore[assignment]
    reqs: list[EvidenceRequirement] = fx["reqs"]  # type: ignore[assignment]
    fe1: User = fx["fe1"]  # type: ignore[assignment]

    fe_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=fe1,
        project_id=project.id,
        required_permission=Permission.EVIDENCE_READ,
    )

    class _FailingLocationRepo(EvidenceRepository):
        def create_evidence_location(self, *args: object, **kwargs: object) -> EvidenceLocation:
            raise RuntimeError("Simulated evidence_locations DB write failure")

    svc = EvidenceService(
        storage=mem_storage,
        evidence_repo=_FailingLocationRepo(),
    )
    now = datetime.now(UTC)
    valid_meta = json.dumps(
        {
            "latitude": 13.0827,
            "longitude": 80.2707,
            "accuracy_m": 10.0,
            "location_acquired_at": (now - timedelta(seconds=2)).isoformat(),
            "photo_captured_at": now.isoformat(),
            "capture_method": "IN_APP_CAMERA",
            "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
            "location_status": "ACQUIRED",
            "timestamp_delta_ms": 2000,
        }
    )

    with pytest.raises(AppError, match="Failed to persist evidence metadata"):
        svc.upload_evidence(
            db_session,
            auth=fe_auth,
            work_package_id=wp.id,
            requirement_id=reqs[0].id,
            raw_bytes=_make_jpeg_with_gps_exif(),
            declared_content_type="image/jpeg",
            raw_filename="rollback.jpg",
            settings=geo02_settings,
            raw_location_metadata=valid_meta,
        )

    assert len(mem_storage.objects) == 0
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(Evidence.work_package_id == wp.id)
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(EvidenceLocation.id)).where(
                EvidenceLocation.evidence_id.in_(
                    select(Evidence.id).where(Evidence.work_package_id == wp.id)
                )
            )
        )
        == 0
    )
