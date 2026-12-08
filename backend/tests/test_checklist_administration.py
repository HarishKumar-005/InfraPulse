"""Tests for Task 1.2: Checklist baselines, project overrides, snapshots, RBAC, and concurrency."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Connection, create_engine, delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.evidence import ProjectEvidenceRequirementCreateRequest
from app.services.authorization_service import AuthorizationService
from app.services.checklist_admin_service import ChecklistAdminService
from app.storage.seaweedfs_s3 import StorageObjectNotFoundError
from tests.db_cleanup import delete_test_audit_events

TEST_PASSWORD = "ChecklistTest!12345"

POLY_ZONE = {
    "type": "MultiPolygon",
    "coordinates": [
        [
            [
                [80.201, 13.061],
                [80.203, 13.061],
                [80.203, 13.063],
                [80.201, 13.063],
                [80.201, 13.061],
            ]
        ]
    ],
}


class InMemoryEvidenceStorage:
    """Thread-safe in-memory replacement for SeaweedFS S3 during API tests."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.objects: dict[str, bytes] = {}

    @property
    def bucket_name(self) -> str:
        return "infrapulse-evidence"

    def ensure_bucket_exists(self) -> None:
        return None

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        with self._lock:
            self.objects[object_key] = data

    def get_object(self, *, object_key: str) -> bytes:
        with self._lock:
            if object_key not in self.objects:
                raise StorageObjectNotFoundError("Missing test object.")
            return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        with self._lock:
            self.objects.pop(object_key, None)


def _make_jpeg_bytes(width: int = 36, height: int = 24) -> bytes:
    img = Image.new("RGB", (width, height), color=(140, 80, 45))
    out = BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


@pytest.fixture(scope="module")
def task12_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="task12-checklist-admin-test-secret-key-32",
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
    task12_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> Generator[TestClient]:
    from app.api.v1.dependencies import get_db_session, get_evidence_storage

    app = create_app(task12_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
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


def _seed_project(
    session: Session,
    *,
    name: str,
    creator: User,
    status_value: str = "ACTIVE",
) -> Project:
    proj = Project(
        name=name,
        description="Task 1.2 checklist admin test project",
        status=status_value,
        created_by=creator.id,
    )
    session.add(proj)
    session.flush()
    return proj


def _seed_contractor(
    session: Session, *, project: Project, name: str, added_by: User
) -> Contractor:
    contractor = Contractor(name=name, status="ACTIVE")
    session.add(contractor)
    session.flush()
    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=contractor.id,
            is_active=True,
            added_by_user_id=added_by.id,
        )
    )
    session.flush()
    return contractor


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


def _seed_zone(session: Session, *, project: Project, creator: User, name: str) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=POLY_ZONE)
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


def _activity_by_code(session: Session, code: str) -> ActivityType:
    act = session.scalar(
        select(ActivityType).where(ActivityType.project_id.is_(None), ActivityType.code == code)
    )
    assert act is not None
    return act


def _seed_wp(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    zone: WorkZone,
    activity: ActivityType,
    creator: User,
    assigned_engineer: User,
    title: str,
    status_value: str = "EVIDENCE_PENDING",
) -> WorkPackage:
    start_at = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=activity.id,
        assigned_engineer_id=assigned_engineer.id,
        title=title,
        description=f"Test {title}",
        status=status_value,
        planned_start_at=start_at,
        planned_end_at=start_at + timedelta(hours=3),
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()
    return wp


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _upload_for_requirement(
    client: TestClient,
    *,
    headers: dict[str, str],
    project_id: uuid.UUID,
    work_package_id: uuid.UUID,
    requirement_id: str,
    filename: str = "evidence.jpg",
) -> None:
    resp = client.post(
        f"/api/v1/projects/{project_id}/work-packages/{work_package_id}/evidence",
        headers=headers,
        data={"requirement_id": requirement_id},
        files={"file": (filename, _make_jpeg_bytes(), "image/jpeg")},
    )
    assert resp.status_code == 201, resp.text


# ---------------------------------------------------------------------------
# A. Seeded Global Baseline & Road Restoration Preservation
# ---------------------------------------------------------------------------


def test_global_baseline_seeded_for_all_three_mvp_activities(db_session: Session) -> None:
    expected = {
        "ROAD_CUTTING": [
            "TRENCH_MARKOUT",
            "ACTIVE_EXCAVATION_SAFETY",
            "TRENCH_COMPLETION",
        ],
        "UNDERGROUND_CABLE_INSTALLATION": [
            "TRENCH_BEDDING",
            "CONDUIT_PLACEMENT",
            "WARNING_TAPE_LAYER",
        ],
        "ROAD_RESTORATION": [
            "BEFORE_RESTORATION",
            "COMPLETED_SURFACE",
            "FINAL_WIDE_VIEW",
        ],
    }

    for activity_code, expected_codes in expected.items():
        act = _activity_by_code(db_session, activity_code)
        rows = list(
            db_session.scalars(
                select(EvidenceRequirement)
                .where(
                    EvidenceRequirement.project_id.is_(None),
                    EvidenceRequirement.activity_type_id == act.id,
                    EvidenceRequirement.is_active.is_(True),
                )
                .order_by(EvidenceRequirement.display_order.asc())
            )
        )
        assert [row.code for row in rows] == expected_codes
        assert all(row.is_required for row in rows)
        assert all(row.description and len(row.description.strip()) > 10 for row in rows)
        assert all(row.photo_guidance and len(row.photo_guidance.strip()) > 10 for row in rows)


# ---------------------------------------------------------------------------
# B. RBAC, Global Immutability, Validation, Project Isolation & Archived Lock
# ---------------------------------------------------------------------------


def test_checklist_admin_rbac_global_immutability_and_validation(
    api_client: TestClient,
    db_session: Session,
    task12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, task12_settings, email=f"pa-{tag}@example.com", name="PA")
    cs = _seed_user(db_session, task12_settings, email=f"cs-{tag}@example.com", name="CS")
    fe = _seed_user(db_session, task12_settings, email=f"fe-{tag}@example.com", name="FE")
    qi = _seed_user(db_session, task12_settings, email=f"qi-{tag}@example.com", name="QI")
    outsider = _seed_user(db_session, task12_settings, email=f"out-{tag}@example.com", name="Out")

    proj_a = _seed_project(session=db_session, name=f"Proj A {tag}", creator=pa)
    proj_b = _seed_project(session=db_session, name=f"Proj B {tag}", creator=pa)
    proj_arch = _seed_project(
        session=db_session, name=f"Proj Arch {tag}", creator=pa, status_value="ARCHIVED"
    )
    c_a = _seed_contractor(db_session, project=proj_a, name=f"CA {tag}", added_by=pa)

    for u, r, c in [
        (pa, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs, RoleCode.CONTRACTOR_SUPERVISOR, c_a),
        (fe, RoleCode.FIELD_ENGINEER, c_a),
        (qi, RoleCode.QUALITY_INSPECTOR, None),
    ]:
        _assign_role(db_session, user=u, project=proj_a, role_code=r, contractor=c)
    _assign_role(db_session, user=pa, project=proj_b, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=pa, project=proj_arch, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    # Project B custom activity should not be configurable inside Project A.
    act_proj_b = ActivityType(
        project_id=proj_b.id,
        code=f"PRJB_{tag[:6].upper()}",
        name="Project B Only Activity",
        is_active=True,
    )
    # Inactive project A activity should reject checklist writes.
    act_inactive = ActivityType(
        project_id=proj_a.id,
        code=f"INACT_{tag[:6].upper()}",
        name="Inactive Activity",
        is_active=False,
    )
    db_session.add_all([act_proj_b, act_inactive])
    db_session.commit()

    act_cut = _activity_by_code(db_session, "ROAD_CUTTING")
    pa_headers = _login_headers(api_client, email=pa.email)
    cs_headers = _login_headers(api_client, email=cs.email)
    fe_headers = _login_headers(api_client, email=fe.email)
    qi_headers = _login_headers(api_client, email=qi.email)
    out_headers = _login_headers(api_client, email=outsider.email)

    # Read config succeeds for PA, CS, FE, QI; denied for outsider
    for h in (pa_headers, cs_headers, fe_headers, qi_headers):
        res = api_client.get(
            f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
            headers=h,
        )
        assert res.status_code == 200
        data = res.json()
        assert [i["code"] for i in data["inherited_global_items"]] == [
            "TRENCH_MARKOUT",
            "ACTIVE_EXCAVATION_SAFETY",
            "TRENCH_COMPLETION",
        ]
        assert data["project_items"] == []
        assert len(data["effective_items"]) == 3

    assert (
        api_client.get(
            f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
            headers=out_headers,
        ).status_code
        in (403, 404)
    )

    # Non-PA roles cannot create/edit/deactivate
    for h in (cs_headers, fe_headers, qi_headers):
        r = api_client.post(
            f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
            headers=h,
            json={
                "code": "CUSTOM_DENIED",
                "label": "Denied Item",
                "is_required": True,
                "display_order": 40,
            },
        )
        assert r.status_code == 403

    # Global baseline requirements cannot be edited or deactivated directly
    global_req_id = api_client.get(
        f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
    ).json()["inherited_global_items"][0]["id"]

    patch_global = api_client.patch(
        f"/api/v1/projects/{proj_a.id}/evidence-requirements/{global_req_id}",
        headers=pa_headers,
        json={"label": "Mutate Global"},
    )
    assert patch_global.status_code == 403
    assert patch_global.json()["error"]["code"] == "GLOBAL_BASELINE_IMMUTABLE"

    del_global = api_client.delete(
        f"/api/v1/projects/{proj_a.id}/evidence-requirements/{global_req_id}",
        headers=pa_headers,
    )
    assert del_global.status_code == 403
    assert del_global.json()["error"]["code"] == "GLOBAL_BASELINE_IMMUTABLE"

    # Cross-project activity & unknown activity fail cleanly
    assert (
        api_client.post(
            f"/api/v1/projects/{proj_a.id}/activities/{act_proj_b.id}/evidence-requirements",
            headers=pa_headers,
            json={
                "code": "CROSS_ACT",
                "label": "Cross Project",
                "is_required": True,
                "display_order": 40,
            },
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{proj_a.id}/activities/{uuid.uuid4()}/evidence-requirements",
            headers=pa_headers,
            json={
                "code": "MISSING_ACT",
                "label": "Missing Activity",
                "is_required": True,
                "display_order": 40,
            },
        ).status_code
        == 404
    )
    # Inactive activity fails with 409
    r_inact = api_client.post(
        f"/api/v1/projects/{proj_a.id}/activities/{act_inactive.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "INACTIVE_ACT_ITEM",
            "label": "Should Fail",
            "is_required": True,
            "display_order": 40,
        },
    )
    assert r_inact.status_code == 409
    assert r_inact.json()["error"]["code"] == "ACTIVITY_INACTIVE"

    # Archived project fails with 409
    r_arch = api_client.post(
        f"/api/v1/projects/{proj_arch.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "ARCH_ITEM",
            "label": "Archived Fail",
            "is_required": True,
            "display_order": 40,
        },
    )
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Creating a code matching a global baseline without override_global fails 409
    r_dup_global = api_client.post(
        f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "TRENCH_MARKOUT",
            "label": "Dup Without Override",
            "is_required": True,
            "display_order": 10,
            "override_global": False,
        },
    )
    assert r_dup_global.status_code == 409
    assert r_dup_global.json()["error"]["code"] == "DUPLICATE_REQUIREMENT_CODE"

    # Create project custom requirement -> visible only in Project A, not Project B
    r_create = api_client.post(
        f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "TRAFFIC_MARSHAL_SIGNAGE",
            "label": "Traffic Marshal & Diversion Signage",
            "description": "Verify lane diversion cones and marshal vest visibility.",
            "photo_guidance": "Capture 10m wide street view showing cones and signboards.",
            "is_required": False,
            "display_order": 40,
        },
    )
    assert r_create.status_code == 201
    created_req = r_create.json()["requirement"]
    assert created_req["scope"] == "PROJECT"

    # Duplicate project code fails 409
    r_dup_proj = api_client.post(
        f"/api/v1/projects/{proj_a.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "TRAFFIC_MARSHAL_SIGNAGE",
            "label": "Dup",
            "is_required": True,
            "display_order": 45,
        },
    )
    assert r_dup_proj.status_code == 409
    assert r_dup_proj.json()["error"]["code"] == "DUPLICATE_REQUIREMENT_CODE"

    # Project B remains untouched (3 baseline items only)
    b_cfg = api_client.get(
        f"/api/v1/projects/{proj_b.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
    ).json()
    assert b_cfg["project_items"] == []
    assert [i["code"] for i in b_cfg["effective_items"]] == [
        "TRENCH_MARKOUT",
        "ACTIVE_EXCAVATION_SAFETY",
        "TRENCH_COMPLETION",
    ]


# ---------------------------------------------------------------------------
# C. Project Overrides, Deactivation/Reactivation & Audit Atomicity
# ---------------------------------------------------------------------------


def test_project_override_lifecycle_reactivation_and_audit(
    api_client: TestClient,
    db_session: Session,
    task12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, task12_settings, email=f"pa-ovr-{tag}@example.com", name="PA Ovr")
    proj = _seed_project(session=db_session, name=f"Proj Ovr {tag}", creator=pa)
    _assign_role(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    db_session.commit()

    act_cable = _activity_by_code(db_session, "UNDERGROUND_CABLE_INSTALLATION")
    pa_headers = _login_headers(api_client, email=pa.email)

    # Override global CONDUIT_PLACEMENT cleanly without touching global row
    r_ovr = api_client.post(
        f"/api/v1/projects/{proj.id}/activities/{act_cable.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "CONDUIT_PLACEMENT",
            "label": "HDPE Conduit Placement with Spacer Clamps",
            "description": "Project requires dual-duct spacer clamps every 1.5m.",
            "photo_guidance": "Shoot directly down into trench with ruler visible.",
            "is_required": True,
            "display_order": 2,
            "override_global": True,
        },
    )
    assert r_ovr.status_code == 201
    ovr_id = r_ovr.json()["requirement"]["id"]
    cfg = r_ovr.json()["config"]
    effective_conduit = next(i for i in cfg["effective_items"] if i["code"] == "CONDUIT_PLACEMENT")
    assert effective_conduit["scope"] == "PROJECT"
    assert effective_conduit["overrides_global"] is True
    assert effective_conduit["label"] == "HDPE Conduit Placement with Spacer Clamps"

    # Global baseline label stays untouched
    global_conduit = next(
        i for i in cfg["inherited_global_items"] if i["code"] == "CONDUIT_PLACEMENT"
    )
    assert global_conduit["is_overridden_by_project"] is True
    assert global_conduit["project_override_active"] is True
    assert global_conduit["label"] != "HDPE Conduit Placement with Spacer Clamps"

    # Deactivate the project override -> suppresses CONDUIT_PLACEMENT from effective items
    r_del = api_client.delete(
        f"/api/v1/projects/{proj.id}/evidence-requirements/{ovr_id}",
        headers=pa_headers,
    )
    assert r_del.status_code == 200
    assert r_del.json()["mutation_status"] == "DEACTIVATED"
    assert [i["code"] for i in r_del.json()["config"]["effective_items"]] == [
        "TRENCH_BEDDING",
        "WARNING_TAPE_LAYER",
    ]

    # Reactivate and update label via PATCH
    r_patch = api_client.patch(
        f"/api/v1/projects/{proj.id}/evidence-requirements/{ovr_id}",
        headers=pa_headers,
        json={"is_active": True, "label": "HDPE Conduit Placement (Reactivated)"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["mutation_status"] == "REACTIVATED"
    assert [i["code"] for i in r_patch.json()["config"]["effective_items"]] == [
        "TRENCH_BEDDING",
        "CONDUIT_PLACEMENT",
        "WARNING_TAPE_LAYER",
    ]

    # Verify audit events recorded atomically
    audits = list(
        db_session.scalars(
            select(AuditEvent)
            .where(AuditEvent.project_id == proj.id, AuditEvent.entity_id == ovr_id)
            .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
        )
    )
    assert [a.action for a in audits] == [
        "EVIDENCE_REQUIREMENT_CREATED",
        "EVIDENCE_REQUIREMENT_DEACTIVATED",
        "EVIDENCE_REQUIREMENT_REACTIVATED",
    ]


# ---------------------------------------------------------------------------
# D. Historical Snapshot Freeze & Rework Cycle #2 Re-Evaluation
# ---------------------------------------------------------------------------


def test_submitted_and_historical_snapshots_freeze_while_rework_cycle2_updates(
    api_client: TestClient,
    db_session: Session,
    task12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, task12_settings, email=f"pa-snap-{tag}@example.com", name="PA Snap")
    cs = _seed_user(db_session, task12_settings, email=f"cs-snap-{tag}@example.com", name="CS Snap")
    fe = _seed_user(db_session, task12_settings, email=f"fe-snap-{tag}@example.com", name="FE Snap")
    qi = _seed_user(db_session, task12_settings, email=f"qi-snap-{tag}@example.com", name="QI Snap")

    proj = _seed_project(session=db_session, name=f"Proj Snap {tag}", creator=pa)
    contractor = _seed_contractor(db_session, project=proj, name=f"C Snap {tag}", added_by=pa)
    for u, r, c in [
        (pa, RoleCode.PROJECT_ADMINISTRATOR, None),
        (cs, RoleCode.CONTRACTOR_SUPERVISOR, contractor),
        (fe, RoleCode.FIELD_ENGINEER, contractor),
        (qi, RoleCode.QUALITY_INSPECTOR, None),
    ]:
        _assign_role(db_session, user=u, project=proj, role_code=r, contractor=c)
    zone = _seed_zone(db_session, project=proj, creator=pa, name=f"Z {tag}")
    act_cut = _activity_by_code(db_session, "ROAD_CUTTING")

    wp_accepted = _seed_wp(
        db_session,
        project=proj,
        contractor=contractor,
        zone=zone,
        activity=act_cut,
        creator=cs,
        assigned_engineer=fe,
        title=f"WP Accepted {tag}",
    )
    wp_inflight = _seed_wp(
        db_session,
        project=proj,
        contractor=contractor,
        zone=zone,
        activity=act_cut,
        creator=cs,
        assigned_engineer=fe,
        title=f"WP InFlight {tag}",
    )
    db_session.commit()

    pa_headers = _login_headers(api_client, email=pa.email)
    fe_headers = _login_headers(api_client, email=fe.email)
    qi_headers = _login_headers(api_client, email=qi.email)

    # Complete & submit both work packages under original 3 baseline requirements
    for wp in (wp_accepted, wp_inflight):
        chk = api_client.get(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/checklist",
            headers=fe_headers,
        ).json()
        assert chk["is_snapshot"] is False
        for item in chk["items"]:
            _upload_for_requirement(
                api_client,
                headers=fe_headers,
                project_id=proj.id,
                work_package_id=wp.id,
                requirement_id=item["requirement_id"],
            )
        sub_res = api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_headers,
        )
        assert sub_res.status_code == 200

    # Accept wp_accepted before PA changes checklist
    acc_res = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_accepted.id}/inspection-decision",
        headers=qi_headers,
        json={"decision": "ACCEPTED", "comments": "All 3 baseline photos verified."},
    )
    assert acc_res.status_code == 200

    # PA adds a mandatory project requirement to ROAD_CUTTING while wp_inflight is UNDER_INSPECTION
    r_add = api_client.post(
        f"/api/v1/projects/{proj.id}/activities/{act_cut.id}/evidence-requirements",
        headers=pa_headers,
        json={
            "code": "POST_CUT_UTILITY_CLEARANCE",
            "label": "Post-Cut Utility Clearance Sheet",
            "description": "Mandatory signoff photo added after submission.",
            "photo_guidance": "Hold utility clearance sheet clearly in frame.",
            "is_required": True,
            "display_order": 50,
        },
    )
    assert r_add.status_code == 201
    new_req_id = r_add.json()["requirement"]["id"]

    # Both wp_accepted and wp_inflight checklists stay frozen as snapshots with original 3 items!
    for wp in (wp_accepted, wp_inflight):
        snap_chk = api_client.get(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/checklist",
            headers=qi_headers,
        ).json()
        assert snap_chk["is_snapshot"] is True
        assert [i["code"] for i in snap_chk["items"]] == [
            "TRENCH_MARKOUT",
            "ACTIVE_EXCAVATION_SAFETY",
            "TRENCH_COMPLETION",
        ]
        assert snap_chk["is_complete"] is True
        assert all(i["is_satisfied"] for i in snap_chk["items"])

    # Verify DB snapshot exists cleanly
    sub_row = db_session.scalar(
        select(EvidenceSubmission).where(
            EvidenceSubmission.work_package_id == wp_inflight.id,
            EvidenceSubmission.submission_number == 1,
        )
    )
    assert sub_row is not None
    assert sub_row.checklist_snapshot_json is not None
    assert len(sub_row.checklist_snapshot_json) == 3

    # QI sends wp_inflight to REWORK_REQUIRED
    rew_res = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/inspection-decision",
        headers=qi_headers,
        json={
            "decision": "REWORK_REQUIRED",
            "rework_reasons": ["TRENCH_COMPLETION photo out of focus"],
            "comments": "Retake completion shot clearly.",
        },
    )
    assert rew_res.status_code == 200

    # Reopen for rework -> Cycle #2 DRAFT uses updated live checklist (4 items including new_req_id)
    reopen_res = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/reopen-for-rework",
        headers=fe_headers,
        json={"notes": "Fixing focus and capturing added clearance sheet"},
    )
    assert reopen_res.status_code == 200

    c2_chk = api_client.get(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/evidence/checklist",
        headers=fe_headers,
    ).json()
    assert c2_chk["is_snapshot"] is False
    assert c2_chk["active_submission_number"] == 2
    assert [i["code"] for i in c2_chk["items"]] == [
        "TRENCH_MARKOUT",
        "ACTIVE_EXCAVATION_SAFETY",
        "TRENCH_COMPLETION",
        "POST_CUT_UTILITY_CLEARANCE",
    ]
    assert c2_chk["is_complete"] is False

    # FE cannot submit Cycle #2 until all 4 updated requirements are uploaded
    fail_sub = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/submit-for-inspection",
        headers=fe_headers,
    )
    assert fail_sub.status_code == 409

    for item in c2_chk["items"]:
        _upload_for_requirement(
            api_client,
            headers=fe_headers,
            project_id=proj.id,
            work_package_id=wp_inflight.id,
            requirement_id=item["requirement_id"],
            filename=f"{item['code'].lower()}.jpg",
        )
    ok_sub = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/submit-for-inspection",
        headers=fe_headers,
    )
    assert ok_sub.status_code == 200
    assert new_req_id is not None

    # Submission history preserves Cycle #1's 3-item snapshot & Cycle #2's 4-item snapshot
    hist = api_client.get(
        f"/api/v1/projects/{proj.id}/work-packages/{wp_inflight.id}/evidence/history",
        headers=qi_headers,
    ).json()
    subs_by_num = {sub["submission_number"]: sub for sub in hist["submissions"]}
    assert sorted(subs_by_num.keys()) == [1, 2]
    assert len(subs_by_num[1]["evidence_items"]) == 3
    assert len(subs_by_num[2]["evidence_items"]) == 4


# ---------------------------------------------------------------------------
# E. Concurrency Safety Under Project Advisory Lock
# ---------------------------------------------------------------------------


def test_concurrent_duplicate_requirement_creation_under_project_advisory_lock(
    task12_settings: Settings,
) -> None:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    created_project_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []

    try:
        tag = uuid.uuid4().hex[:8]
        with SessionLocal() as setup:
            pa1 = _seed_user(setup, task12_settings, email=f"pa1-c-{tag}@example.com", name="PA 1")
            pa2 = _seed_user(setup, task12_settings, email=f"pa2-c-{tag}@example.com", name="PA 2")
            proj = _seed_project(session=setup, name=f"Conc Checklist {tag}", creator=pa1)
            created_project_id = proj.id
            created_user_ids.extend([pa1.id, pa2.id])
            _assign_role(setup, user=pa1, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(setup, user=pa2, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            act = _activity_by_code(setup, "ROAD_CUTTING")
            setup.commit()
            proj_id, pa1_id, pa2_id, act_id = proj.id, pa1.id, pa2.id, act.id

        barrier = threading.Barrier(2)

        def _create_same_code(actor_id: uuid.UUID) -> tuple[str, int]:
            svc = ChecklistAdminService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                actor = s.get(User, actor_id)
                assert actor is not None
                ctx = authz.resolve_project_context(s, user=actor, project_id=proj_id)
                barrier.wait()
                try:
                    svc.create_project_requirement(
                        s,
                        auth=ctx,
                        activity_type_id=act_id,
                        payload=ProjectEvidenceRequirementCreateRequest(
                            code="CONCURRENT_DUPLICATE_CHECK",
                            label="Concurrent Requirement",
                            is_required=True,
                            display_order=60,
                        ),
                    )
                    s.commit()
                    return ("CREATED", 201)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    code = getattr(exc, "code", type(exc).__name__)
                    status_code = getattr(exc, "status_code", 500)
                    return (str(code), int(status_code))

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_create_same_code, pa1_id)
            f2 = pool.submit(_create_same_code, pa2_id)
            r1 = f1.result(timeout=20)
            r2 = f2.result(timeout=20)

        outcomes = sorted([r1, r2])
        assert outcomes == [("CREATED", 201), ("DUPLICATE_REQUIREMENT_CODE", 409)]
    finally:
        with SessionLocal() as cleanup:
            if created_project_id is not None:
                cleanup.execute(
                    delete(EvidenceRequirement).where(
                        EvidenceRequirement.project_id == created_project_id
                    )
                )
                cleanup.commit()
                delete_test_audit_events(project_id=created_project_id, user_ids=created_user_ids)
                cleanup.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup.execute(delete(Project).where(Project.id == created_project_id))
            if created_user_ids:
                cleanup.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup.commit()
        engine.dispose()
