"""Phase 1 Task 1.5 end-to-end integration sign-off test across Scenarios A-E, RBAC, and Audit."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Connection, create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings, get_settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.base import utc_now
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.evidence import Evidence
from app.models.project_invitation import ProjectInvitation
from app.models.user import User
from app.services.platform_admin_service import PlatformAdminService
from app.storage.seaweedfs_s3 import SeaweedFSStorageClient

TEST_PASSWORD = "Phase1SignOff!2026"

ZONE_NORTH = {
    "type": "Polygon",
    "coordinates": [
        [[80.240, 13.070], [80.245, 13.070], [80.245, 13.075], [80.240, 13.075], [80.240, 13.070]]
    ],
}
ZONE_SOUTH = {
    "type": "Polygon",
    "coordinates": [
        [[80.260, 13.090], [80.265, 13.090], [80.265, 13.095], [80.260, 13.095], [80.260, 13.090]]
    ],
}


def _make_exif_jpeg_bytes(*, color: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (64, 48), color=color)
    for x in range(0, 32):
        for y in range(0, 24):
            img.putpixel((x, y), (25, 85, 150))
    exif = img.getexif()
    exif[274] = 6  # Orientation tag
    exif[315] = "QA EXIF Leak Check"  # Artist tag (must be stripped before persistence)
    buf = BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    return buf.getvalue()


def _make_png_bytes() -> bytes:
    img = Image.new("RGBA", (48, 36), color=(35, 110, 140, 200))
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def signoff_settings() -> Settings:
    base = get_settings()
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="phase1-task15-signoff-secret-key-32",
        ACCESS_TOKEN_EXPIRE_MINUTES=60,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        S3_ENDPOINT_URL=base.S3_ENDPOINT_URL,
        S3_REGION=base.S3_REGION,
        S3_BUCKET=base.S3_BUCKET,
        S3_ACCESS_KEY_ID=base.S3_ACCESS_KEY_ID,
        S3_SECRET_ACCESS_KEY=base.S3_SECRET_ACCESS_KEY,
        VISION_ENABLED=False,
        SMTP_ENABLED=False,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=100,
        INVITATION_RATE_LIMIT_MAX_ATTEMPTS=100,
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
def api_client(db_session: Session, signoff_settings: Settings) -> Generator[TestClient]:
    app = create_app(signoff_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client


def _seed_user(session: Session, settings: Settings, *, email: str, name: str) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=True,
    )
    session.add(user)
    session.flush()
    return user


def _headers_for(
    client: TestClient, *, email: str, password: str = TEST_PASSWORD
) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_phase1_full_e2e_signoff_scenarios_a_through_e(
    api_client: TestClient,
    db_session: Session,
    signoff_settings: Settings,
) -> None:
    """Exercise Scenarios A-E, cross-role RBAC, SeaweedFS EXIF/SHA-256, and audit immutability."""
    storage = SeaweedFSStorageClient(signoff_settings)
    storage.ensure_bucket_exists()
    uploaded_s3_keys: list[str] = []

    try:
        tag = uuid.uuid4().hex[:8]

        # ------------------------------------------------------------------
        # Scenario A: Platform Admin bootstrap lock, project creation, invite
        # ------------------------------------------------------------------
        plat_admin, created = PlatformAdminService().bootstrap_platform_admin_cli(
            db_session,
            email=f"p1.plat.{tag}@example.com",
            display_name="P1 SignOff Platform Admin",
            password=TEST_PASSWORD,
            settings=signoff_settings,
        )
        assert created is True

        # Second bootstrap attempt fails closed once >=1 active Platform Admin exists
        with pytest.raises(ValueError, match="bootstrap is locked"):
            PlatformAdminService().bootstrap_platform_admin_cli(
                db_session,
                email=f"p1.plat2.{tag}@example.com",
                display_name="Second Plat",
                password=TEST_PASSWORD,
                settings=signoff_settings,
            )

        pa_user = _seed_user(
            db_session, signoff_settings, email=f"p1.pa.{tag}@example.com", name="P1 PA"
        )
        cs_user = _seed_user(
            db_session, signoff_settings, email=f"p1.cs.{tag}@example.com", name="P1 CS Alpha"
        )
        cs_bravo = _seed_user(
            db_session, signoff_settings, email=f"p1.cs.b.{tag}@example.com", name="P1 CS Bravo"
        )
        fe1_user = _seed_user(
            db_session, signoff_settings, email=f"p1.fe1.{tag}@example.com", name="P1 FE One"
        )
        fe2_user = _seed_user(
            db_session, signoff_settings, email=f"p1.fe2.{tag}@example.com", name="P1 FE Two"
        )
        qi_user = _seed_user(
            db_session, signoff_settings, email=f"p1.qi.{tag}@example.com", name="P1 QI"
        )
        db_session.commit()

        plat_headers = _headers_for(api_client, email=plat_admin.email)

        # Unauthenticated check returns 401
        assert api_client.get("/api/v1/platform-admin/projects").status_code == 401

        # Create primary isolated QA project (Direct existing PA)
        create_a = api_client.post(
            "/api/v1/platform-admin/projects",
            headers=plat_headers,
            json={
                "name": f"P1 SignOff Corridor A {tag}",
                "description": "Isolated Phase 1 integration QA corridor",
                "initial_admin_user_id": str(pa_user.id),
                "send_invitation": False,
            },
        )
        assert create_a.status_code == 201, create_a.text
        proj_a_id = create_a.json()["project"]["project"]["id"]

        # Create second isolated QA project via invitation path (NOT_CONFIGURED fallback)
        invited_email = f"p1.invited.pa.{tag}@example.com"
        create_b = api_client.post(
            "/api/v1/platform-admin/projects",
            headers=plat_headers,
            json={
                "name": f"P1 SignOff Corridor B {tag}",
                "description": "Invitation isolation project",
                "initial_admin_email": invited_email,
                "send_invitation": True,
            },
        )
        assert create_b.status_code == 201, create_b.text
        proj_b_id = create_b.json()["project"]["project"]["id"]
        assert create_b.json()["invitation_delivery_status"] == "NOT_CONFIGURED"
        invite_url = create_b.json()["one_time_invitation_url"]
        assert "#token=" in invite_url
        assert "?token=" not in invite_url
        raw_token = invite_url.split("#token=", 1)[1]

        inv_row = db_session.scalar(
            select(ProjectInvitation).where(ProjectInvitation.project_id == uuid.UUID(proj_b_id))
        )
        assert inv_row is not None
        assert inv_row.token_hash == hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert inv_row.token_hash != raw_token

        # Email mismatch on authenticated accept fails cleanly (400 INVITATION_UNAVAILABLE)
        pa_headers = _headers_for(api_client, email=pa_user.email)
        mismatch_res = api_client.post(
            "/api/v1/invitations/accept", headers=pa_headers, json={"token": raw_token}
        )
        assert mismatch_res.status_code == 400
        assert mismatch_res.json()["error"]["code"] == "INVITATION_UNAVAILABLE"

        # Invitation-only registration for invited_email creates user locked to Project B PA
        reg_res = api_client.post(
            "/api/v1/invitations/register-and-accept",
            json={
                "token": raw_token,
                "display_name": "Invited Corridor B PA",
                "password": TEST_PASSWORD,
            },
        )
        assert reg_res.status_code == 201, reg_res.text
        assert reg_res.json()["user"]["email"] == invited_email
        assert reg_res.json()["user"]["is_platform_admin"] is False
        assert reg_res.json()["role_code"] == RoleCode.PROJECT_ADMINISTRATOR.value

        # Single-use replay rejection
        replay_res = api_client.post("/api/v1/invitations/preview", json={"token": raw_token})
        assert replay_res.status_code == 400

        # Expiry test on a second invitation on Project B
        exp_issue = api_client.post(
            f"/api/v1/platform-admin/projects/{proj_b_id}/invitations",
            headers=plat_headers,
            json={"email": f"p1.exp.{tag}@example.com"},
        )
        assert exp_issue.status_code == 201
        exp_token = exp_issue.json()["one_time_invitation_url"].split("#token=", 1)[1]
        exp_row = db_session.get(ProjectInvitation, uuid.UUID(exp_issue.json()["invitation"]["id"]))
        assert exp_row is not None
        exp_row.expires_at = utc_now() - timedelta(minutes=2)
        db_session.flush()
        assert (
            api_client.post("/api/v1/invitations/preview", json={"token": exp_token}).status_code
            == 400
        )

        # Ordinary project list omits Project B from Project A admin; deny non-platform roles
        pa_projs = api_client.get("/api/v1/projects", headers=pa_headers).json()["items"]
        assert {p["id"] for p in pa_projs} == {proj_a_id}
        assert (
            api_client.get("/api/v1/platform-admin/projects", headers=pa_headers).status_code == 403
        )
        # Platform Admin without membership on Project A is denied project operations
        assert (
            api_client.get(
                f"/api/v1/projects/{proj_a_id}/work-zones", headers=plat_headers
            ).status_code
            == 403
        )

        # ------------------------------------------------------------------
        # Scenario B: PA Configures Contractors, Users, Zones, Compatibility, Checklists
        # ------------------------------------------------------------------
        alpha_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/contractors/create-and-associate",
            headers=pa_headers,
            json={"name": f"P1 Alpha Civil {tag}"},
        )
        assert alpha_res.status_code == 201, alpha_res.text
        alpha_id = alpha_res.json()["contractor_id"]

        bravo_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/contractors/create-and-associate",
            headers=pa_headers,
            json={"name": f"P1 Bravo Builders {tag}"},
        )
        assert bravo_res.status_code == 201, bravo_res.text
        bravo_id = bravo_res.json()["contractor_id"]

        for u_id, r_code, c_id in [
            (cs_user.id, "CONTRACTOR_SUPERVISOR", alpha_id),
            (cs_bravo.id, "CONTRACTOR_SUPERVISOR", bravo_id),
            (fe1_user.id, "FIELD_ENGINEER", alpha_id),
            (fe2_user.id, "FIELD_ENGINEER", alpha_id),
            (qi_user.id, "QUALITY_INSPECTOR", None),
        ]:
            m_res = api_client.post(
                f"/api/v1/projects/{proj_a_id}/memberships",
                headers=pa_headers,
                json={"user_id": str(u_id), "role_code": r_code, "contractor_id": c_id},
            )
            assert m_res.status_code == 201, m_res.text

        # Create and activate two non-intersecting zones on Project A
        zn_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-zones",
            headers=pa_headers,
            json={"name": f"Zone North {tag}", "geometry": ZONE_NORTH},
        )
        assert zn_res.status_code == 201
        zone_north_id = zn_res.json()["id"]
        assert (
            api_client.patch(
                f"/api/v1/projects/{proj_a_id}/work-zones/{zone_north_id}/status",
                headers=pa_headers,
                json={"status": "ACTIVE"},
            ).status_code
            == 200
        )

        zs_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-zones",
            headers=pa_headers,
            json={"name": f"Zone South {tag}", "geometry": ZONE_SOUTH},
        )
        assert zs_res.status_code == 201
        zone_south_id = zs_res.json()["id"]
        assert (
            api_client.patch(
                f"/api/v1/projects/{proj_a_id}/work-zones/{zone_south_id}/status",
                headers=pa_headers,
                json={"status": "ACTIVE"},
            ).status_code
            == 200
        )

        # Activity catalog verification
        acts = api_client.get(
            f"/api/v1/projects/{proj_a_id}/activities", headers=pa_headers
        ).json()["items"]
        act_by_code = {a["code"]: a["id"] for a in acts}
        assert {"ROAD_CUTTING", "UNDERGROUND_CABLE_INSTALLATION", "ROAD_RESTORATION"} <= set(
            act_by_code
        )

        cut_id = act_by_code["ROAD_CUTTING"]
        cable_id = act_by_code["UNDERGROUND_CABLE_INSTALLATION"]
        rest_id = act_by_code["ROAD_RESTORATION"]

        # Compatibility rules: self-pairs, CUT+REST INCOMPATIBLE, CABLE+REST COMPATIBLE
        # Keep CUT+CABLE unconfigured to verify fail-closed behaviour
        for a_id, b_id, rule, reason in [
            (cut_id, cut_id, "COMPATIBLE", "Sequential crew cuts permitted"),
            (cut_id, rest_id, "INCOMPATIBLE", "Open trench blocks asphalt restoration"),
            (cable_id, rest_id, "COMPATIBLE", "Bedding coordination allowed"),
        ]:
            put_res = api_client.put(
                f"/api/v1/projects/{proj_a_id}/activity-compatibility/{a_id}/{b_id}",
                headers=pa_headers,
                json={"rule": rule, "reason": reason},
            )
            assert put_res.status_code in (200, 201), put_res.text

        # Verify A-B / B-A symmetry via impact preview for both orderings
        sym_ab = api_client.get(
            f"/api/v1/projects/{proj_a_id}/activity-compatibility/{cut_id}/{rest_id}/impact",
            headers=pa_headers,
        )
        sym_ba = api_client.get(
            f"/api/v1/projects/{proj_a_id}/activity-compatibility/{rest_id}/{cut_id}/impact",
            headers=pa_headers,
        )
        assert sym_ab.status_code == 200 and sym_ba.status_code == 200
        assert (
            sym_ab.json()["current_rule"] == "INCOMPATIBLE"
            and sym_ba.json()["current_rule"] == "INCOMPATIBLE"
        )

        # Checklists: verify 3 global items across all activities + add custom Project A item
        for act_code in ("ROAD_CUTTING", "UNDERGROUND_CABLE_INSTALLATION", "ROAD_RESTORATION"):
            cfg = api_client.get(
                f"/api/v1/projects/{proj_a_id}/activities/{act_by_code[act_code]}/evidence-requirements",
                headers=pa_headers,
            ).json()
            assert len(cfg["inherited_global_items"]) == 3
            assert len(cfg["effective_items"]) == 3

        cut_cfg = api_client.get(
            f"/api/v1/projects/{proj_a_id}/activities/{cut_id}/evidence-requirements",
            headers=pa_headers,
        ).json()
        global_req_id = cut_cfg["inherited_global_items"][0]["id"]
        # Global row cannot be mutated directly
        assert api_client.patch(
            f"/api/v1/projects/{proj_a_id}/evidence-requirements/{global_req_id}",
            headers=pa_headers,
            json={"label": "Mutate global"},
        ).status_code in (403, 404, 409)

        # Add project-specific mandatory photo requirement on Project A -> Project B unaffected
        custom_req_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/activities/{cut_id}/evidence-requirements",
            headers=pa_headers,
            json={
                "code": f"QA_BARRICADE_{tag.upper()}",
                "label": "Night Barricade Lighting Check",
                "photo_guidance": "Capture reflective cones and perimeter lighting.",
                "is_required": True,
                "display_order": 40,
            },
        )
        assert custom_req_res.status_code == 201, custom_req_res.text
        proj_a_cut_effective = custom_req_res.json()["config"]["effective_items"]
        assert len(proj_a_cut_effective) == 4

        proj_b_headers = _headers_for(api_client, email=invited_email)
        proj_b_cut_cfg = api_client.get(
            f"/api/v1/projects/{proj_b_id}/activities/{cut_id}/evidence-requirements",
            headers=proj_b_headers,
        ).json()
        assert len(proj_b_cut_cfg["effective_items"]) == 3

        # ------------------------------------------------------------------
        # Scenario C: Contractor Supervisor workflow & 3D conflict engine
        # ------------------------------------------------------------------
        cs_headers = _headers_for(api_client, email=cs_user.email)
        cs_bravo_headers = _headers_for(api_client, email=cs_bravo.email)
        fe1_headers = _headers_for(api_client, email=fe1_user.email)
        fe2_headers = _headers_for(api_client, email=fe2_user.email)
        qi_headers = _headers_for(api_client, email=qi_user.email)

        # Non-PA denied on checklist & compatibility admin
        for h in (cs_headers, fe1_headers, qi_headers):
            assert api_client.get("/api/v1/platform-admin/projects", headers=h).status_code == 403
            assert (
                api_client.put(
                    f"/api/v1/projects/{proj_a_id}/activity-compatibility/{cut_id}/{cable_id}",
                    headers=h,
                    json={"rule": "COMPATIBLE", "reason": "Unauthorized"},
                ).status_code
                == 403
            )
            assert (
                api_client.post(
                    f"/api/v1/projects/{proj_a_id}/activities/{cut_id}/evidence-requirements",
                    headers=h,
                    json={"code": "DENIED_REQ", "label": "Denied", "is_required": True},
                ).status_code
                == 403
            )

        # Cross-project denial on Project B
        assert (
            api_client.get(
                f"/api/v1/projects/{proj_b_id}/work-packages", headers=cs_headers
            ).status_code
            == 403
        )

        # IST date-boundary UTC window:
        # 2026-12-20T18:29:00Z = 2026-12-20 23:59 IST -> 18:31Z = 2026-12-21 00:01 IST
        win_start = "2026-12-20T18:29:00Z"
        win_end = "2026-12-20T20:00:00Z"

        # Primary QA Work Package: ROAD_CUTTING on Zone North, assigned to FE #1
        wp_main_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA Primary Road Cutting {tag}",
                "description": "IST midnight boundary work package",
                "work_zone_id": zone_north_id,
                "activity_type_id": cut_id,
                "assigned_engineer_id": str(fe1_user.id),
                "planned_start_at": win_start,
                "planned_end_at": win_end,
            },
        )
        assert wp_main_res.status_code == 201, wp_main_res.text
        wp_main_body = wp_main_res.json()
        assert wp_main_body["conflict_check"]["outcome"] == "CLEAR"
        wp_main_id = wp_main_body["work_package"]["id"]
        assert wp_main_body["work_package"]["status"] == "READY_TO_START"
        assert wp_main_body["work_package"]["assigned_engineer_id"] == str(fe1_user.id)

        # Cross-contractor supervisor (Bravo) cannot reassign Alpha's work package
        assert (
            api_client.patch(
                f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/assign",
                headers=cs_bravo_headers,
                json={"assigned_engineer_id": str(fe2_user.id)},
            ).status_code
            == 403
        )

        # Conflict Test 1: Same Zone + Overlapping UTC + INCOMPATIBLE -> BLOCKS
        c1_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA Blocked Restoration {tag}",
                "work_zone_id": zone_north_id,
                "activity_type_id": rest_id,
                "planned_start_at": "2026-12-20T19:00:00Z",
                "planned_end_at": "2026-12-20T21:00:00Z",
            },
        )
        assert c1_res.status_code == 201
        assert c1_res.json()["conflict_check"]["outcome"] == "BLOCKED"
        assert (
            c1_res.json()["conflict_check"]["conflicts"][0]["reason_code"]
            == "ACTIVITY_INCOMPATIBILITY"
        )

        # Conflict Test 2: Unconfigured pair (CABLE vs CUTTING) -> FAILS CLOSED
        c2_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA FailClosed Cable {tag}",
                "work_zone_id": zone_north_id,
                "activity_type_id": cable_id,
                "planned_start_at": "2026-12-20T19:00:00Z",
                "planned_end_at": "2026-12-20T21:00:00Z",
            },
        )
        assert c2_res.status_code == 201
        assert c2_res.json()["conflict_check"]["outcome"] == "BLOCKED"
        assert (
            c2_res.json()["conflict_check"]["conflicts"][0]["reason_code"]
            == "ACTIVITY_RULE_UNCONFIGURED"
        )

        # Conflict Engine Test 3: Same Zone + Adjacent/Non-Overlapping UTC [20:00Z, 22:00Z) -> CLEAR
        c3_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA Adjacent Window Rest {tag}",
                "work_zone_id": zone_north_id,
                "activity_type_id": rest_id,
                "planned_start_at": "2026-12-20T20:00:00Z",
                "planned_end_at": "2026-12-20T22:00:00Z",
            },
        )
        assert c3_res.status_code == 201
        assert c3_res.json()["conflict_check"]["outcome"] == "CLEAR"
        c3_res_id = c3_res.json()["reservation"]["id"]

        # Conflict Test 4: Compatible pair (CABLE vs RESTORATION on [20:00Z, 22:00Z)) -> CLEAR
        c4_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA Compatible Cable {tag}",
                "work_zone_id": zone_north_id,
                "activity_type_id": cable_id,
                "planned_start_at": "2026-12-20T20:15:00Z",
                "planned_end_at": "2026-12-20T21:45:00Z",
            },
        )
        assert c4_res.status_code == 201
        assert c4_res.json()["conflict_check"]["outcome"] == "CLEAR"

        # Conflict Engine Test 5: Disjoint Zone South + Overlapping UTC + INCOMPATIBLE -> CLEAR
        c5_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages",
            headers=cs_headers,
            json={
                "title": f"QA Disjoint Zone Rest {tag}",
                "work_zone_id": zone_south_id,
                "activity_type_id": rest_id,
                "planned_start_at": win_start,
                "planned_end_at": win_end,
            },
        )
        assert c5_res.status_code == 201
        assert c5_res.json()["conflict_check"]["outcome"] == "CLEAR"
        # Cancel c3 reservation cleanly using reservation cancel endpoint
        assert (
            api_client.post(
                f"/api/v1/projects/{proj_a_id}/reservations/{c3_res_id}/cancel",
                headers=cs_headers,
                json={"reason": "QA conflict matrix cleanup"},
            ).status_code
            == 200
        )

        # ------------------------------------------------------------------
        # Scenario D: Field Engineer Execution, Real SeaweedFS Storage, EXIF/SHA-256
        # ------------------------------------------------------------------
        # Unrelated FE #2 cannot start or submit FE #1's assigned package
        assert (
            api_client.post(
                f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/start",
                headers=fe2_headers,
            ).status_code
            == 403
        )

        # Assigned FE #1: READY_TO_START -> IN_PROGRESS -> EVIDENCE_PENDING
        start_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/start",
            headers=fe1_headers,
        )
        assert start_res.status_code == 200
        assert start_res.json()["status"] == "IN_PROGRESS"

        ev_pending_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/submit-for-evidence",
            headers=fe1_headers,
        )
        assert ev_pending_res.status_code == 200
        assert ev_pending_res.json()["status"] == "EVIDENCE_PENDING"

        # Upload real EXIF-tagged JPEGs + PNG for all 4 mandatory checklist items
        checklist = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence/checklist",
            headers=fe1_headers,
        ).json()
        assert len(checklist["items"]) == 4

        cycle1_evidence_ids: list[str] = []
        raw_exif_bytes = _make_exif_jpeg_bytes(color=(180, 40, 20))
        assert b"QA EXIF Leak Check" in raw_exif_bytes

        for idx, item in enumerate(checklist["items"]):
            file_bytes = _make_png_bytes() if idx == 3 else raw_exif_bytes
            fname = f"qa_c1_{idx}.png" if idx == 3 else f"qa_c1_{idx}.jpg"
            ctype = "image/png" if idx == 3 else "image/jpeg"
            up = api_client.post(
                f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence",
                headers=fe1_headers,
                data={"requirement_id": item["requirement_id"]},
                files={"file": (fname, file_bytes, ctype)},
            )
            assert up.status_code == 201, up.text
            ev_meta = up.json()["evidence"]
            uploaded_s3_keys.append(ev_meta["object_key"])
            cycle1_evidence_ids.append(ev_meta["id"])

        # Verify DB stores metadata only and SeaweedFS stores EXIF-stripped bytes
        for ev_id in cycle1_evidence_ids:
            ev_row = db_session.get(Evidence, uuid.UUID(ev_id))
            assert ev_row is not None
            dl = api_client.get(
                f"/api/v1/projects/{proj_a_id}/evidence/{ev_id}/content", headers=qi_headers
            )
            assert dl.status_code == 200
            assert hashlib.sha256(dl.content).hexdigest() == ev_row.sha256
            assert b"QA EXIF Leak Check" not in dl.content
            loaded_img = Image.open(BytesIO(dl.content))
            assert len(loaded_img.getexif()) == 0

        # Submit Cycle #1 for inspection
        sub1 = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/submit-for-inspection",
            headers=fe1_headers,
        )
        assert sub1.status_code == 200
        assert sub1.json()["status"] == "UNDER_INSPECTION"
        assert sub1.json()["submission_number"] == 1

        snap1 = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence/checklist",
            headers=qi_headers,
        ).json()
        assert snap1["is_snapshot"] is True
        assert snap1["completeness_percent"] == 100

        # ------------------------------------------------------------------
        # Scenario E: Quality Inspector Rework Decision -> Reopen -> Cycle 2 -> Accepted
        # ------------------------------------------------------------------
        # Unauthorized roles blocked on inspection decision (403)
        for h in (pa_headers, cs_headers, fe1_headers):
            assert (
                api_client.post(
                    f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/inspection-decision",
                    headers=h,
                    json={"decision": "ACCEPTED", "comments": "Bypass attempt"},
                ).status_code
                == 403
            )

        rework_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/inspection-decision",
            headers=qi_headers,
            json={
                "decision": "REWORK_REQUIRED",
                "comments": (
                    "Night barricade lighting reflector obscured; retake all mandatory views."
                ),
                "rework_reasons": ["Insufficient lighting reflection visibility"],
            },
        )
        assert rework_res.status_code == 200, rework_res.text
        assert rework_res.json()["status"] == "REWORK_REQUIRED"

        # Assigned FE reopens Cycle #2 and uploads fresh photos
        reopen_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/reopen-for-rework",
            headers=fe1_headers,
            json={"reviewed_rework_reasons": True},
        )
        assert reopen_res.status_code == 200
        assert reopen_res.json()["status"] == "EVIDENCE_PENDING"
        assert reopen_res.json()["new_submission_number"] == 2

        checklist_c2 = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence/checklist",
            headers=fe1_headers,
        ).json()
        for idx, item in enumerate(checklist_c2["items"]):
            up2 = api_client.post(
                f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence",
                headers=fe1_headers,
                data={"requirement_id": item["requirement_id"]},
                files={
                    "file": (
                        f"qa_c2_{idx}.jpg",
                        _make_exif_jpeg_bytes(color=(30, 140, 60)),
                        "image/jpeg",
                    )
                },
            )
            assert up2.status_code == 201, up2.text
            uploaded_s3_keys.append(up2.json()["evidence"]["object_key"])

        sub2 = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/submit-for-inspection",
            headers=fe1_headers,
        )
        assert sub2.status_code == 200
        assert sub2.json()["submission_number"] == 2

        # QI records final ACCEPTED decision
        acc_res = api_client.post(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/inspection-decision",
            headers=qi_headers,
            json={
                "decision": "ACCEPTED",
                "comments": "Fresh Cycle 2 photos satisfy trench & night barricade checklist.",
            },
        )
        assert acc_res.status_code == 200, acc_res.text
        assert acc_res.json()["status"] == "ACCEPTED"

        # Historical Cycle #1 + REWORK_REQUIRED decision and Cycle #2 + ACCEPTED remain preserved
        history = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/evidence/history",
            headers=qi_headers,
        ).json()
        assert len(history["submissions"]) == 2
        assert history["submissions"][0]["submission_number"] == 1
        assert history["submissions"][0]["status"] == "SUPERSEDED"
        assert history["submissions"][1]["submission_number"] == 2
        assert history["submissions"][1]["status"] == "SUBMITTED"

        decisions = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}/inspection-decisions",
            headers=qi_headers,
        ).json()["decisions"]
        assert [d["decision"] for d in decisions] == ["ACCEPTED", "REWORK_REQUIRED"]

        # ------------------------------------------------------------------
        # Section 7: Audit Trail, IST Boundary Date Verification & Immutability
        # ------------------------------------------------------------------
        proj_audit = api_client.get(
            f"/api/v1/projects/{proj_a_id}/audit-events?limit=200", headers=pa_headers
        )
        assert proj_audit.status_code == 200
        actions = {ev["action"] for ev in proj_audit.json()["items"]}
        assert {
            "PROJECT_CREATED",
            "PROJECT_ADMIN_BOOTSTRAPPED",
            "EVIDENCE_REQUIREMENT_CREATED",
            "ACTIVITY_COMPATIBILITY_CREATED",
            "WORK_PACKAGE_REQUESTED",
            "RESERVATION_BLOCKED",
            "WORK_PACKAGE_STARTED",
            "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE",
            "EVIDENCE_UPLOADED",
            "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            "HUMAN_INSPECTION_REWORK_REQUIRED",
            "WORK_PACKAGE_REOPENED_FOR_REWORK",
            "HUMAN_INSPECTION_ACCEPTED",
        } <= actions

        # Verify zero secrets or invitation raw tokens in any audit payload
        plat_audit = api_client.get(
            "/api/v1/platform-admin/audit-events?limit=200", headers=plat_headers
        ).json()["items"]
        for ev in plat_audit:
            assert raw_token not in str(ev["details"])
            assert "password" not in str(ev["details"]).lower()

        # Verify UTC persistence (+00:00 / Z) near IST midnight boundary (18:29 UTC == 23:59 IST)
        wp_persisted = api_client.get(
            f"/api/v1/projects/{proj_a_id}/work-packages/{wp_main_id}", headers=pa_headers
        ).json()
        parsed_start = datetime.fromisoformat(
            wp_persisted["planned_start_at"].replace("Z", "+00:00")
        )
        assert parsed_start == datetime(2026, 12, 20, 18, 29, 0, tzinfo=UTC)

        # Confirm trg_audit_events_immutable blocks DELETE in DB
        with pytest.raises(DBAPIError):
            db_session.execute(text("SAVEPOINT sp_immutable_check"))
            try:
                db_session.execute(
                    text("DELETE FROM audit_events WHERE project_id = :pid"),
                    {"pid": uuid.UUID(proj_a_id)},
                )
            except DBAPIError:
                db_session.execute(text("ROLLBACK TO SAVEPOINT sp_immutable_check"))
                raise

    finally:
        for obj_key in uploaded_s3_keys:
            storage.delete_object(object_key=obj_key)


def test_archive_completed_project_with_accepted_package_confirmed_reservation(
    api_client: TestClient,
    db_session: Session,
    signoff_settings: Settings,
) -> None:
    """Regression: terminal ACCEPTED packages with CONFIRMED reservations allow archive."""
    from app.models.activity_type import ActivityType
    from app.models.contractor import Contractor
    from app.models.project_contractor import ProjectContractor
    from app.models.reservation import Reservation
    from app.models.work_package import WorkPackage
    from app.models.work_zone import WorkZone

    tag = uuid.uuid4().hex[:8]
    plat_admin, _ = PlatformAdminService().bootstrap_platform_admin_cli(
        db_session,
        email=f"p1.arch.plat.{tag}@example.com",
        display_name="Arch Plat Admin",
        password=TEST_PASSWORD,
        settings=signoff_settings,
    )
    pa_user = _seed_user(
        db_session, signoff_settings, email=f"p1.arch.pa.{tag}@example.com", name="Arch PA"
    )
    db_session.commit()

    plat_headers = _headers_for(api_client, email=plat_admin.email)
    pa_headers = _headers_for(api_client, email=pa_user.email)

    proj_res = api_client.post(
        "/api/v1/platform-admin/projects",
        headers=plat_headers,
        json={
            "name": f"Archive Regression Project {tag}",
            "initial_admin_user_id": str(pa_user.id),
            "send_invitation": False,
        },
    )
    assert proj_res.status_code == 201
    proj_id = uuid.UUID(proj_res.json()["project"]["project"]["id"])

    contractor = Contractor(name=f"Arch Contractor {tag}", status="ACTIVE")
    db_session.add(contractor)
    db_session.flush()
    db_session.add(
        ProjectContractor(
            project_id=proj_id,
            contractor_id=contractor.id,
            is_active=True,
            added_by_user_id=pa_user.id,
        )
    )
    act_type = db_session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_CUTTING"))
    assert act_type is not None
    zone_res = api_client.post(
        f"/api/v1/projects/{proj_id}/work-zones",
        headers=pa_headers,
        json={"name": f"Archive Zone {tag}", "geometry": ZONE_NORTH},
    )
    assert zone_res.status_code == 201
    zone = db_session.get(WorkZone, uuid.UUID(zone_res.json()["id"]))
    assert zone is not None
    now = datetime.now(UTC)
    wp = WorkPackage(
        project_id=proj_id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=act_type.id,
        title="WP Archive Regression",
        status="READY_TO_START",
        planned_start_at=now,
        planned_end_at=now + timedelta(hours=2),
        created_by=pa_user.id,
    )
    db_session.add(wp)
    db_session.flush()
    res_row = Reservation(
        project_id=proj_id,
        work_package_id=wp.id,
        work_zone_id=zone.id,
        activity_type_id=act_type.id,
        reserved_geometry=zone.geometry,
        start_at=now,
        end_at=now + timedelta(hours=2),
        status="CONFIRMED",
        created_by=pa_user.id,
    )
    db_session.add(res_row)
    db_session.commit()

    # Open package + CONFIRMED reservation must block archival (409)
    blocked = api_client.post(
        f"/api/v1/platform-admin/projects/{proj_id}/archive", headers=plat_headers
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "PROJECT_HAS_ACTIVE_WORK"

    # Once work package reaches terminal ACCEPTED (even with CONFIRMED reservation), archive passes
    wp.status = "ACCEPTED"
    db_session.commit()

    detail = api_client.get(
        f"/api/v1/platform-admin/projects/{proj_id}", headers=plat_headers
    ).json()
    assert detail["active_work_package_count"] == 0
    assert detail["confirmed_reservation_count"] == 0

    archived = api_client.post(
        f"/api/v1/projects/{proj_id}/archive",
        headers=pa_headers,
    )
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "ARCHIVED"
