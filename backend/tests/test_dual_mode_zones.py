"""Dual-Mode Zone Management integration, DB constraint, trigger, and concurrency tests."""

from __future__ import annotations

import hashlib
import json
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.static_zone import StaticZone
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.project import ZoneModeSwitchRequest
from app.schemas.static_zone import StaticZoneCreateRequest
from app.schemas.work_package import WorkPackageCreateRequest
from app.services.activity_compatibility_service import canonicalize_activity_pair
from app.services.authorization_service import AuthorizationService
from app.services.project_service import ProjectService
from app.services.static_zone_service import StaticZoneService
from app.services.work_request_service import WorkRequestService
from tests.db_cleanup import delete_test_audit_events
from tests.test_evidence_storage_and_checklist import InMemoryEvidenceStorage

TEST_PASSWORD = "InfraPulse#DualZone2026!"

# Square in Chennai (~550 m x ~550 m)
POLY_BASE = {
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

# Shares exact eastern boundary (x = 80.273) -> edge contact allowed, zero interior overlap
POLY_TOUCHING_EAST = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.273, 13.080],
            [80.278, 13.080],
            [80.278, 13.085],
            [80.273, 13.085],
            [80.273, 13.080],
        ]
    ],
}

# Overlaps interior of POLY_BASE (80.270..80.275, 13.082..13.086)
POLY_INTERIOR_OVERLAP = {
    "type": "Polygon",
    "coordinates": [
        [
            [80.270, 13.082],
            [80.275, 13.082],
            [80.275, 13.086],
            [80.270, 13.086],
            [80.270, 13.082],
        ]
    ],
}

POLY_DISJOINT = {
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


def _make_jpeg_bytes() -> bytes:
    img = Image.new("RGB", (64, 48), color=(35, 110, 175))
    out = BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture(scope="module")
def dual_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="dual-zone-test-secret-key-at-least-32-chars",
        JWT_ALGORITHM="HS256",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        MAX_UPLOAD_BYTES=2 * 1024 * 1024,
        MAX_IMAGE_WIDTH=1024,
        MAX_IMAGE_HEIGHT=1024,
        MAX_IMAGE_PIXELS=500_000,
        VISION_ENABLED=False,
        AI_INSPECTION_ENABLED=False,
        GEOFENCE_MAX_ACCURACY_M=100.0,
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
    session = Session(bind=db_connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def mem_storage() -> InMemoryEvidenceStorage:
    return InMemoryEvidenceStorage()


@pytest.fixture()
def api_client(
    db_session: Session,
    dual_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> Generator[TestClient]:
    app = create_app(dual_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_bundle(session: Session, settings: Settings) -> dict[str, Any]:
    tag = uuid.uuid4().hex[:8]
    pa = User(
        email=normalize_email(f"pa-dm-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="DualMode PA",
        is_active=True,
    )
    cs = User(
        email=normalize_email(f"cs-dm-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="DualMode CS",
        is_active=True,
    )
    fe = User(
        email=normalize_email(f"fe-dm-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="DualMode FE",
        is_active=True,
    )
    qi = User(
        email=normalize_email(f"qi-dm-{tag}@example.com"),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name="DualMode QI",
        is_active=True,
    )
    session.add_all([pa, cs, fe, qi])
    session.flush()

    project = Project(
        name=f"DualMode Project {tag}",
        description="Dual-mode integration suite",
        status="ACTIVE",
        created_by=pa.id,
    )
    session.add(project)
    session.flush()

    contractor = Contractor(name=f"DualMode Civil {tag}", status="ACTIVE")
    session.add(contractor)
    session.flush()

    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=contractor.id,
            is_active=True,
            added_by_user_id=pa.id,
        )
    )
    roles_by_code = {r.code: r for r in session.scalars(select(Role))}
    for usr, rcode, contr_id in [
        (pa, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs, RoleCode.CONTRACTOR_SUPERVISOR, contractor.id),
        (fe, RoleCode.FIELD_ENGINEER, contractor.id),
        (qi, RoleCode.QUALITY_INSPECTOR, None),
    ]:
        session.add(
            UserProjectRole(
                user_id=usr.id,
                project_id=project.id,
                role_id=roles_by_code[rcode.value].id,
                contractor_id=contr_id,
                is_active=True,
            )
        )

    wz_repo = WorkZoneRepository()
    geo_base = wz_repo.validate_and_normalize_geometry(session, geojson_dict=POLY_BASE)
    dyn_zone = WorkZone(
        project_id=project.id,
        name=f"Dynamic Corridor {tag}",
        status="ACTIVE",
        geometry=geo_base.wkb_element,
        created_by=pa.id,
    )
    session.add(dyn_zone)

    activities = {
        a.code: a
        for a in session.scalars(select(ActivityType).where(ActivityType.project_id.is_(None)))
    }
    cut = activities["ROAD_CUTTING"]
    restore = activities["ROAD_RESTORATION"]
    pair_cut_cut = canonicalize_activity_pair(cut.id, cut.id)
    pair_cut_restore = canonicalize_activity_pair(cut.id, restore.id)
    session.add_all(
        [
            ActivityCompatibility(
                project_id=project.id,
                activity_a_id=pair_cut_cut[0],
                activity_b_id=pair_cut_cut[1],
                rule="INCOMPATIBLE",
                reason="Same corridor conflict",
                updated_by=pa.id,
            ),
            ActivityCompatibility(
                project_id=project.id,
                activity_a_id=pair_cut_restore[0],
                activity_b_id=pair_cut_restore[1],
                rule="COMPATIBLE",
                reason="Sequential stages permitted in test",
                updated_by=pa.id,
            ),
            ActivityCompatibility(
                project_id=project.id,
                activity_a_id=restore.id,
                activity_b_id=restore.id,
                rule="INCOMPATIBLE",
                reason="Concurrent resurfacing blocked",
                updated_by=pa.id,
            ),
        ]
    )
    session.flush()

    restore_reqs = list(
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
    cut_reqs = list(
        session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == cut.id,
                EvidenceRequirement.project_id.is_(None),
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    session.commit()

    return {
        "project": project,
        "pa": pa,
        "cs": cs,
        "fe": fe,
        "qi": qi,
        "contractor": contractor,
        "dyn_zone": dyn_zone,
        "cut": cut,
        "restore": restore,
        "cut_reqs": cut_reqs,
        "restore_reqs": restore_reqs,
    }


def test_default_dynamic_mode_and_preconfiguration_rbac_overlap_and_adjacency(
    api_client: TestClient,
    db_session: Session,
    dual_settings: Settings,
) -> None:
    bundle = _seed_bundle(db_session, dual_settings)
    project: Project = bundle["project"]
    assert project.zone_mode == "DYNAMIC"

    pa_headers = _login_headers(api_client, email=bundle["pa"].email)
    fe_headers = _login_headers(api_client, email=bundle["fe"].email)

    # Project detail exposes DYNAMIC default
    detail_resp = api_client.get(f"/api/v1/projects/{project.id}", headers=pa_headers)
    assert detail_resp.status_code == 200
    assert detail_resp.json()["zone_mode"] == "DYNAMIC"

    # Switching to STATIC fails closed when no active static zones exist
    block_resp = api_client.patch(
        f"/api/v1/projects/{project.id}/zone-mode",
        headers=pa_headers,
        json={"zone_mode": "STATIC", "confirm_active_allocations": False},
    )
    assert block_resp.status_code == 409
    assert block_resp.json()["error"]["code"] == "STATIC_ZONES_NOT_CONFIGURED"

    # Non-admin cannot register, toggle activation, or switch mode
    forbidden_reg = api_client.post(
        f"/api/v1/projects/{project.id}/static-zones",
        headers=fe_headers,
        json={
            "zone_code": "WARD-DENY",
            "name": "Unauthorized Static",
            "geometry": POLY_BASE,
        },
    )
    assert forbidden_reg.status_code == 403

    forbidden_switch = api_client.patch(
        f"/api/v1/projects/{project.id}/zone-mode",
        headers=fe_headers,
        json={"zone_mode": "STATIC"},
    )
    assert forbidden_switch.status_code == 403

    # Pre-configure Static Zone overlapping Dynamic geometry while remaining DYNAMIC
    reg_a = api_client.post(
        f"/api/v1/projects/{project.id}/static-zones",
        headers=pa_headers,
        json={
            "zone_code": "WARD-01-W",
            "name": "Static Ward West",
            "pincode": "600001",
            "locality_name": "George Town",
            "boundary_source": "DEMO_PLACEHOLDER_CHENNAI_GRID",
            "is_demo_placeholder": True,
            "is_active": True,
            "geometry": POLY_BASE,
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    sz_a = reg_a.json()
    assert sz_a["zone_mode"] == "STATIC"
    assert sz_a["is_boundary_locked"] is True
    assert sz_a["geometry"]["type"] == "MultiPolygon"
    assert len(sz_a["geometry_sha256"]) == 64

    # Verify project stayed DYNAMIC after static pre-configuration
    assert (
        api_client.get(f"/api/v1/projects/{project.id}", headers=pa_headers).json()["zone_mode"]
        == "DYNAMIC"
    )

    # Interior overlap against static WARD-01-W is rejected (409 STATIC_ZONE_OVERLAP)
    overlap_resp = api_client.post(
        f"/api/v1/projects/{project.id}/static-zones",
        headers=pa_headers,
        json={
            "zone_code": "WARD-BAD",
            "name": "Overlapping Sector",
            "geometry": POLY_INTERIOR_OVERLAP,
        },
    )
    assert overlap_resp.status_code == 409
    assert overlap_resp.json()["error"]["code"] == "STATIC_ZONE_OVERLAP"

    # Adjacent edge-touching Static Zone is permitted (boundary contact != interior overlap)
    reg_b = api_client.post(
        f"/api/v1/projects/{project.id}/static-zones",
        headers=pa_headers,
        json={
            "zone_code": "WARD-02-E",
            "name": "Static Ward East Adjacent",
            "geometry": POLY_TOUCHING_EAST,
        },
    )
    assert reg_b.status_code == 201, reg_b.text

    # Non-admin user can inspect static zones read-only
    fe_list = api_client.get(f"/api/v1/projects/{project.id}/static-zones", headers=fe_headers)
    assert fe_list.status_code == 200
    assert fe_list.json()["total"] == 2
    assert fe_list.json()["project_zone_mode"] == "DYNAMIC"

    # Definition overlap with DYNAMIC work_zones does NOT block validation/mode switch!
    validate_resp = api_client.get(
        f"/api/v1/projects/{project.id}/zone-mode/validate",
        headers=pa_headers,
        params={"target_mode": "STATIC"},
    )
    assert validate_resp.status_code == 200
    assert validate_resp.json()["can_switch"] is True
    assert validate_resp.json()["requires_confirmation"] is False


def test_db_static_zone_immutability_trigger_and_check_constraints(
    db_session: Session,
    dual_settings: Settings,
) -> None:
    bundle = _seed_bundle(db_session, dual_settings)
    project: Project = bundle["project"]
    pa: User = bundle["pa"]
    cs: User = bundle["cs"]
    contractor: Contractor = bundle["contractor"]
    dyn_zone: WorkZone = bundle["dyn_zone"]
    cut: ActivityType = bundle["cut"]

    static_svc = StaticZoneService()
    wz_repo = WorkZoneRepository()
    geo_base = wz_repo.validate_and_normalize_geometry(db_session, geojson_dict=POLY_BASE)
    geo_disjoint = wz_repo.validate_and_normalize_geometry(db_session, geojson_dict=POLY_DISJOINT)

    sz = StaticZone(
        project_id=project.id,
        zone_code="TRIG-01",
        name="Trigger Guarded Sector",
        boundary_source="TEST",
        is_demo_placeholder=False,
        is_active=True,
        geometry=geo_base.wkb_element,
        geometry_sha256=static_svc.canonical_geometry_sha256(geo_base.normalized_geojson),
        created_by=pa.id,
    )
    db_session.add(sz)
    db_session.commit()
    db_session.refresh(sz)

    # Operational activation toggle MUST succeed
    sz.is_active = False
    db_session.commit()
    sz.is_active = True
    db_session.commit()

    # Mutating geometry via raw SQL triggers BEFORE UPDATE immutability safeguard
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(
            text("UPDATE static_zones SET geometry = ST_GeomFromGeoJSON(:geojson) WHERE id = :id"),
            {"geojson": json.dumps(geo_disjoint.normalized_geojson), "id": sz.id},
        )

    # Mutating geometry_sha256 directly also triggers immutability safeguard
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.execute(
            text("UPDATE static_zones SET geometry_sha256 = :sha WHERE id = :id"),
            {"sha": hashlib.sha256(b"tamper").hexdigest(), "id": sz.id},
        )

    # Exclusive FK check constraint on work_packages: setting both FKs must fail
    now = datetime.now(UTC)
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(
            WorkPackage(
                project_id=project.id,
                contractor_id=contractor.id,
                assigned_zone_mode="STATIC",
                work_zone_id=dyn_zone.id,
                static_zone_id=sz.id,
                activity_type_id=cut.id,
                title="Invalid Both FKs",
                status="REQUESTED",
                planned_start_at=now,
                planned_end_at=now + timedelta(hours=2),
                created_by=cs.id,
            )
        )

    # EvidenceGeofenceCheck permits ZONE_UNAVAILABLE fallback with neither zone reference
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        assigned_zone_mode="STATIC",
        work_zone_id=None,
        static_zone_id=sz.id,
        activity_type_id=cut.id,
        title="Valid Static WP",
        status="EVIDENCE_PENDING",
        planned_start_at=now,
        planned_end_at=now + timedelta(hours=2),
        created_by=cs.id,
    )
    db_session.add(wp)
    db_session.flush()
    sub = EvidenceSubmission(
        work_package_id=wp.id,
        submitted_by=bundle["fe"].id,
        submission_number=1,
    )
    db_session.add(sub)
    db_session.flush()
    ev = Evidence(
        submission_id=sub.id,
        work_package_id=wp.id,
        requirement_id=bundle["cut_reqs"][0].id,
        object_key=f"test/{uuid.uuid4()}/fallback.jpg",
        original_filename="fallback.jpg",
        content_type="image/jpeg",
        size_bytes=1024,
        sha256="b" * 64,
        width=64,
        height=48,
        uploaded_by=bundle["fe"].id,
    )
    db_session.add(ev)
    db_session.flush()
    fallback_check = EvidenceGeofenceCheck(
        evidence_id=ev.id,
        assigned_zone_mode="STATIC",
        work_zone_id=None,
        static_zone_id=None,
        evaluation_sequence=1,
        geofence_status="ZONE_UNAVAILABLE",
        max_accuracy_threshold_m=100.0,
        distance_to_boundary_m=None,
        trigger_source="UPLOAD",
        reason="Zone lookup unavailable during fallback check",
    )
    db_session.add(fallback_check)
    db_session.commit()


def test_composite_zone_disambiguation_and_cross_mode_continuity(
    api_client: TestClient,
    db_session: Session,
    dual_settings: Settings,
) -> None:
    bundle = _seed_bundle(db_session, dual_settings)
    project: Project = bundle["project"]
    pa: User = bundle["pa"]
    dyn_zone: WorkZone = bundle["dyn_zone"]
    cut: ActivityType = bundle["cut"]
    restore: ActivityType = bundle["restore"]

    pa_headers = _login_headers(api_client, email=bundle["pa"].email)
    cs_headers = _login_headers(api_client, email=bundle["cs"].email)
    fe_headers = _login_headers(api_client, email=bundle["fe"].email)
    qi_headers = _login_headers(api_client, email=bundle["qi"].email)

    # Insert a static zone sharing dyn_zone's UUID to verify composite key safety
    wz_repo = WorkZoneRepository()
    geo_disjoint = wz_repo.validate_and_normalize_geometry(db_session, geojson_dict=POLY_DISJOINT)
    colliding_static = StaticZone(
        id=dyn_zone.id,
        project_id=project.id,
        zone_code="COLLIDE-S1",
        name="Colliding UUID Static Zone",
        boundary_source="TEST_COLLISION",
        is_demo_placeholder=False,
        is_active=True,
        geometry=geo_disjoint.wkb_element,
        geometry_sha256=StaticZoneService.canonical_geometry_sha256(
            geo_disjoint.normalized_geojson
        ),
        created_by=pa.id,
    )
    # Register overlapping static zone on POLY_BASE for cross-mode conflict tests
    geo_base = wz_repo.validate_and_normalize_geometry(db_session, geojson_dict=POLY_BASE)
    overlapping_static = StaticZone(
        project_id=project.id,
        zone_code="SECTOR-BASE-S2",
        name="Static Base Corridor",
        boundary_source="TEST",
        is_demo_placeholder=False,
        is_active=True,
        geometry=geo_base.wkb_element,
        geometry_sha256=StaticZoneService.canonical_geometry_sha256(geo_base.normalized_geojson),
        created_by=pa.id,
    )
    db_session.add_all([colliding_static, overlapping_static])
    db_session.commit()

    # Unqualified lookup on colliding UUID returns 409 AMBIGUOUS_ZONE_REFERENCE
    ambig_resp = api_client.get(
        f"/api/v1/projects/{project.id}/work-zones/{dyn_zone.id}",
        headers=pa_headers,
    )
    assert ambig_resp.status_code == 409
    assert ambig_resp.json()["error"]["code"] == "AMBIGUOUS_ZONE_REFERENCE"

    # Qualified ?mode= lookups resolve cleanly to their exact distinct records
    dyn_lookup = api_client.get(
        f"/api/v1/projects/{project.id}/work-zones/{dyn_zone.id}",
        headers=pa_headers,
        params={"mode": "DYNAMIC"},
    )
    assert dyn_lookup.status_code == 200
    assert dyn_lookup.json()["properties"]["zone_mode"] == "DYNAMIC"
    assert dyn_lookup.json()["properties"]["name"] == dyn_zone.name

    static_lookup = api_client.get(
        f"/api/v1/projects/{project.id}/work-zones/{dyn_zone.id}",
        headers=pa_headers,
        params={"mode": "STATIC"},
    )
    assert static_lookup.status_code == 200
    assert static_lookup.json()["properties"]["zone_mode"] == "STATIC"
    assert static_lookup.json()["properties"]["zone_code"] == "COLLIDE-S1"

    # 1. Create a Dynamic work package using legacy work_zone_id payload in DYNAMIC mode
    start_iso = "2026-12-10T08:00:00Z"
    end_iso = "2026-12-10T12:00:00Z"
    dyn_wp_resp = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "WP-DYNAMIC-LEGACY",
            "work_zone_id": str(dyn_zone.id),
            "activity_type_id": str(cut.id),
            "assigned_engineer_id": str(bundle["fe"].id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert dyn_wp_resp.status_code == 201, dyn_wp_resp.text
    dyn_wp_id = dyn_wp_resp.json()["work_package"]["id"]
    assert dyn_wp_resp.json()["work_package"]["assigned_zone_mode"] == "DYNAMIC"
    assert dyn_wp_resp.json()["work_package"]["status"] == "READY_TO_START"

    # 2. Switching without confirm_active_allocations=True fails with confirmation error
    unconfirmed_switch = api_client.patch(
        f"/api/v1/projects/{project.id}/zone-mode",
        headers=pa_headers,
        json={"zone_mode": "STATIC", "confirm_active_allocations": False},
    )
    assert unconfirmed_switch.status_code == 409
    assert unconfirmed_switch.json()["error"]["code"] == "ZONE_MODE_SWITCH_CONFLICT"

    # Confirm switch to STATIC
    confirm_switch = api_client.patch(
        f"/api/v1/projects/{project.id}/zone-mode",
        headers=pa_headers,
        json={"zone_mode": "STATIC", "confirm_active_allocations": True},
    )
    assert confirm_switch.status_code == 200, confirm_switch.text
    assert confirm_switch.json()["current_mode"] == "STATIC"
    assert confirm_switch.json()["preserved_cross_mode_packages"] == 1

    # 3. Verify inactive mode allocation guard fails 409 ZONE_INACTIVE_MODE_MISMATCH
    mismatch_resp = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "WP-BLOCK-DYN-WHILE-STATIC",
            "zone_id": str(dyn_zone.id),
            "zone_mode": "DYNAMIC",
            "activity_type_id": str(restore.id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert mismatch_resp.status_code == 409
    assert mismatch_resp.json()["error"]["code"] == "ZONE_INACTIVE_MODE_MISMATCH"

    # 4. Cross-mode 3D spatial conflict: confirmed DYNAMIC reservation blocks STATIC request
    conflict_static_resp = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "WP-STATIC-CROSS-CONFLICT",
            "zone_id": str(overlapping_static.id),
            "zone_mode": "STATIC",
            "activity_type_id": str(cut.id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert conflict_static_resp.status_code == 201, conflict_static_resp.text
    assert conflict_static_resp.json()["conflict_check"]["outcome"] == "BLOCKED"
    assert conflict_static_resp.json()["reservation"] is None

    # Compatible/disjoint STATIC allocation using composite (zone_id, zone_mode=STATIC) succeeds
    static_wp_resp = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "WP-STATIC-ACTIVE",
            "zone_id": str(colliding_static.id),
            "zone_mode": "STATIC",
            "activity_type_id": str(restore.id),
            "assigned_engineer_id": str(bundle["fe"].id),
            "planned_start_at": start_iso,
            "planned_end_at": end_iso,
        },
    )
    assert static_wp_resp.status_code == 201, static_wp_resp.text
    static_wp_id = static_wp_resp.json()["work_package"]["id"]
    assert static_wp_resp.json()["work_package"]["assigned_zone_mode"] == "STATIC"
    assert static_wp_resp.json()["work_package"]["zone_code"] == "COLLIDE-S1"

    # 5. Execute pre-switch DYNAMIC package AFTER switch and geofence inside POLY_BASE
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{dyn_wp_id}/start", headers=fe_headers
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{dyn_wp_id}/submit-for-evidence",
            headers=fe_headers,
        ).status_code
        == 200
    )

    now_cam = datetime.now(UTC)
    upload_dyn = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{dyn_wp_id}/evidence",
        headers=fe_headers,
        data={
            "requirement_id": str(bundle["cut_reqs"][0].id),
            "location_metadata": json.dumps(
                {
                    "latitude": 13.0825,
                    "longitude": 80.2705,
                    "accuracy_m": 6.0,
                    "location_acquired_at": (now_cam - timedelta(seconds=3)).isoformat(),
                    "photo_captured_at": (now_cam - timedelta(seconds=1)).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                    "timestamp_delta_ms": 2000,
                }
            ),
        },
        files={"file": ("dyn_proof.jpg", _make_jpeg_bytes(), "image/jpeg")},
    )
    assert upload_dyn.status_code == 201, upload_dyn.text
    dyn_gf = upload_dyn.json()["evidence"]["geofence"]
    assert dyn_gf["geofence_status"] == "WITHIN_ZONE"
    assert dyn_gf["work_zone_id"] == str(dyn_zone.id)

    # Switch back to DYNAMIC and verify STATIC package geofences inside POLY_DISJOINT
    switch_back = api_client.patch(
        f"/api/v1/projects/{project.id}/zone-mode",
        headers=pa_headers,
        json={"zone_mode": "DYNAMIC", "confirm_active_allocations": True},
    )
    assert switch_back.status_code == 200
    assert switch_back.json()["current_mode"] == "DYNAMIC"
    assert switch_back.json()["preserved_cross_mode_packages"] == 2

    # Pre-configured static zones remain preserved and untouched after switching back to DYNAMIC
    sz_after = api_client.get(
        f"/api/v1/projects/{project.id}/static-zones", headers=pa_headers
    ).json()
    assert sz_after["total"] == 2
    by_code = {item["zone_code"]: item for item in sz_after["items"]}
    assert by_code["COLLIDE-S1"]["geometry_sha256"] == colliding_static.geometry_sha256

    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{static_wp_id}/start", headers=fe_headers
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{static_wp_id}/submit-for-evidence",
            headers=fe_headers,
        ).status_code
        == 200
    )

    # Upload evidence inside POLY_DISJOINT (the STATIC zone, outside POLY_BASE!)
    now_cam2 = datetime.now(UTC)
    upload_static = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{static_wp_id}/evidence",
        headers=fe_headers,
        data={
            "requirement_id": str(bundle["restore_reqs"][0].id),
            "location_metadata": json.dumps(
                {
                    "latitude": 13.0825,
                    "longitude": 80.2875,
                    "accuracy_m": 5.0,
                    "location_acquired_at": (now_cam2 - timedelta(seconds=3)).isoformat(),
                    "photo_captured_at": (now_cam2 - timedelta(seconds=1)).isoformat(),
                    "capture_method": "IN_APP_CAMERA",
                    "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                    "location_status": "ACQUIRED",
                    "timestamp_delta_ms": 2000,
                }
            ),
        },
        files={"file": ("static_proof.jpg", _make_jpeg_bytes(), "image/jpeg")},
    )
    assert upload_static.status_code == 201, upload_static.text
    static_gf = upload_static.json()["evidence"]["geofence"]
    assert static_gf["geofence_status"] == "WITHIN_ZONE"
    assert static_gf["work_zone_id"] == str(colliding_static.id)

    # Deactivating static zone blocks NEW allocations without deleting existing allocations
    deact = api_client.patch(
        f"/api/v1/projects/{project.id}/static-zones/{overlapping_static.id}/activation",
        headers=pa_headers,
        json={"is_active": False},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Confirm QI can read inspection decisions for the dynamic package across switches
    insp_read = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{dyn_wp_id}/inspection-decisions",
        headers=qi_headers,
    )
    assert insp_read.status_code == 200


def test_concurrency_mode_switch_vs_reservation_and_overlapping_static_registration(
    dual_settings: Settings,
) -> None:
    """Real multi-threaded PostgreSQL tests verifying lock serialization without deadlocks."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )

    created_project_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []
    created_contractor_id: uuid.UUID | None = None
    try:
        tag = uuid.uuid4().hex[:8]
        with SessionLocal() as seed_session:
            pa = User(
                email=normalize_email(f"pa-conc-{tag}@example.com"),
                password_hash=hash_password(TEST_PASSWORD, dual_settings),
                display_name="Conc PA",
                is_active=True,
            )
            cs = User(
                email=normalize_email(f"cs-conc-{tag}@example.com"),
                password_hash=hash_password(TEST_PASSWORD, dual_settings),
                display_name="Conc CS",
                is_active=True,
            )
            seed_session.add_all([pa, cs])
            seed_session.flush()
            created_user_ids = [pa.id, cs.id]

            project = Project(
                name=f"Concurrent DualZone {tag}",
                description="Concurrency lock test",
                status="ACTIVE",
                created_by=pa.id,
            )
            contractor = Contractor(name=f"Conc Civil {tag}", status="ACTIVE")
            seed_session.add_all([project, contractor])
            seed_session.flush()
            created_project_id = project.id
            created_contractor_id = contractor.id

            seed_session.add(
                ProjectContractor(
                    project_id=project.id,
                    contractor_id=contractor.id,
                    is_active=True,
                    added_by_user_id=pa.id,
                )
            )
            roles = {r.code: r for r in seed_session.scalars(select(Role))}
            seed_session.add_all(
                [
                    UserProjectRole(
                        user_id=pa.id,
                        project_id=project.id,
                        role_id=roles[RoleCode.PROJECT_ADMINISTRATOR.value].id,
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=cs.id,
                        project_id=project.id,
                        role_id=roles[RoleCode.CONTRACTOR_SUPERVISOR.value].id,
                        contractor_id=contractor.id,
                        is_active=True,
                    ),
                ]
            )
            wz_repo = WorkZoneRepository()
            geo_base = wz_repo.validate_and_normalize_geometry(seed_session, geojson_dict=POLY_BASE)
            dyn_zone = WorkZone(
                project_id=project.id,
                name="Conc Dyn Zone",
                status="ACTIVE",
                geometry=geo_base.wkb_element,
                created_by=pa.id,
            )
            sz_base = StaticZone(
                project_id=project.id,
                zone_code="CONC-S1",
                name="Conc Static Zone",
                boundary_source="TEST",
                is_demo_placeholder=False,
                is_active=True,
                geometry=geo_base.wkb_element,
                geometry_sha256=StaticZoneService.canonical_geometry_sha256(
                    geo_base.normalized_geojson
                ),
                created_by=pa.id,
            )
            cut = seed_session.scalar(
                select(ActivityType).where(
                    ActivityType.code == "ROAD_CUTTING",
                    ActivityType.project_id.is_(None),
                )
            )
            assert cut is not None
            seed_session.add_all(
                [
                    dyn_zone,
                    sz_base,
                    ActivityCompatibility(
                        project_id=project.id,
                        activity_a_id=cut.id,
                        activity_b_id=cut.id,
                        rule="INCOMPATIBLE",
                        reason="Conc test",
                        updated_by=pa.id,
                    ),
                ]
            )
            seed_session.commit()
            dyn_zone_id = dyn_zone.id
            cut_id = cut.id

        # Race 1: PA switches DYNAMIC -> STATIC while CS submits DYNAMIC reservation
        barrier = threading.Barrier(2)

        def _switch_worker() -> str:
            svc = ProjectService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, created_user_ids[0])
                assert user is not None
                auth = authz.resolve_project_context(
                    s,
                    user=user,
                    project_id=created_project_id,
                    required_roles=(RoleCode.PROJECT_ADMINISTRATOR,),  # type: ignore[arg-type]
                )
                barrier.wait(timeout=5)
                try:
                    resp = svc.switch_zone_mode(
                        s,
                        auth=auth,
                        payload=ZoneModeSwitchRequest(
                            zone_mode="STATIC", confirm_active_allocations=True
                        ),
                    )
                    return f"SWITCHED:{resp.current_mode}"
                except AppError as exc:
                    return f"ERR:{exc.code}"

        def _submit_worker() -> str:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, created_user_ids[1])
                assert user is not None
                auth = authz.resolve_project_context(
                    s,
                    user=user,
                    project_id=created_project_id,
                    required_roles=(RoleCode.CONTRACTOR_SUPERVISOR,),  # type: ignore[arg-type]
                )
                payload = WorkPackageCreateRequest.model_validate(
                    {
                        "title": "WP-RACE-DYN",
                        "zone_id": dyn_zone_id,
                        "zone_mode": "DYNAMIC",
                        "activity_type_id": cut_id,
                        "planned_start_at": "2026-12-12T08:00:00Z",
                        "planned_end_at": "2026-12-12T10:00:00Z",
                    }
                )
                barrier.wait(timeout=5)
                try:
                    res = svc.submit_work_request(s, auth=auth, payload=payload)
                    return f"ALLOC:{res.work_package.assigned_zone_mode}"
                except AppError as exc:
                    return f"ERR:{exc.code}"

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_switch = pool.submit(_switch_worker)
            f_submit = pool.submit(_submit_worker)
            switch_outcome = f_switch.result(timeout=15)
            submit_outcome = f_submit.result(timeout=15)

        assert switch_outcome == "SWITCHED:STATIC"
        assert submit_outcome in {"ALLOC:DYNAMIC", "ERR:ZONE_INACTIVE_MODE_MISMATCH"}

        # Race 2: Concurrent overlapping register_static_zone -> 1 succeeds, 1 overlaps
        overlap_barrier = threading.Barrier(2)

        def _reg_worker(idx: int) -> str:
            svc = StaticZoneService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, created_user_ids[0])
                assert user is not None
                auth = authz.resolve_project_context(
                    s,
                    user=user,
                    project_id=created_project_id,
                    required_roles=(RoleCode.PROJECT_ADMINISTRATOR,),  # type: ignore[arg-type]
                )
                req = StaticZoneCreateRequest.model_validate(
                    {
                        "zone_code": f"RACE-OV-{idx}",
                        "name": f"Race Disjoint Overlay {idx}",
                        "geometry": POLY_DISJOINT,
                    }
                )
                overlap_barrier.wait(timeout=5)
                try:
                    created = svc.register_static_zone(s, auth=auth, payload=req)
                    return f"CREATED:{created.zone_code}"
                except AppError as exc:
                    return f"ERR:{exc.code}"

        with ThreadPoolExecutor(max_workers=2) as pool:
            g1 = pool.submit(_reg_worker, 1)
            g2 = pool.submit(_reg_worker, 2)
            reg_outcomes = sorted([g1.result(timeout=15), g2.result(timeout=15)])

        assert sum(1 for o in reg_outcomes if o.startswith("CREATED:")) == 1
        assert "ERR:STATIC_ZONE_OVERLAP" in reg_outcomes
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.execute(
                    delete(EvidenceGeofenceCheck).where(
                        EvidenceGeofenceCheck.evidence_id.in_(
                            select(Evidence.id).where(
                                Evidence.work_package_id.in_(
                                    select(WorkPackage.id).where(
                                        WorkPackage.project_id == created_project_id
                                    )
                                )
                            )
                        )
                    )
                )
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
                    delete(StaticZone).where(StaticZone.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkZone).where(WorkZone.project_id == created_project_id)
                )
                cleanup_session.commit()
                delete_test_audit_events(project_id=created_project_id)
                cleanup_session.execute(
                    delete(UserProjectRole).where(UserProjectRole.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup_session.execute(delete(Project).where(Project.id == created_project_id))
            if created_contractor_id is not None:
                cleanup_session.execute(
                    delete(Contractor).where(Contractor.id == created_contractor_id)
                )
            if created_user_ids:
                cleanup_session.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup_session.commit()
        engine.dispose()
