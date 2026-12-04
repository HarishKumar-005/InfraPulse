"""Day 17 tests for rework reopening, submission lineage, cycle isolation, and reinspection."""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_app_settings, get_db_session, get_evidence_storage
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import create_access_token, hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.ai_finding import AIFinding
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.task_dependency import TaskDependency
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.audit_repository import AuditRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.authorization_service import AuthorizationService
from app.services.evidence_service import EvidenceService
from app.storage.seaweedfs_s3 import EvidenceObjectStorage, SeaweedFSStorageClient

POLY_1 = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
POLY_2 = {
    "type": "Polygon",
    "coordinates": [[[0.02, 0.02], [0.03, 0.02], [0.03, 0.03], [0.02, 0.03], [0.02, 0.02]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


class _MemStorage:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.objects: dict[str, bytes] = {}

    @property
    def bucket_name(self) -> str:
        return "infrapulse-evidence-test"

    def ensure_bucket_exists(self) -> None:
        return None

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        with self._lock:
            self.objects[object_key] = data

    def get_object(self, *, object_key: str) -> bytes:
        from app.storage.seaweedfs_s3 import StorageObjectNotFoundError

        with self._lock:
            if object_key not in self.objects:
                raise StorageObjectNotFoundError("Missing")
            return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        with self._lock:
            self.objects.pop(object_key, None)


@pytest.fixture(scope="module")
def day17_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day17-test-secret-key-at-least-32-chars",
        ACCESS_TOKEN_EXPIRE_MINUTES=30,
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        MAX_UPLOAD_BYTES=1_048_576,
        MAX_IMAGE_WIDTH=2000,
        MAX_IMAGE_HEIGHT=2000,
        MAX_IMAGE_PIXELS=500_000,
        VISION_ENABLED=False,
    )


@pytest.fixture
def mem_storage() -> _MemStorage:
    return _MemStorage()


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
    db_session: Session, day17_settings: Settings, mem_storage: _MemStorage
) -> Generator[TestClient]:
    app = create_app(day17_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    def _override_storage() -> EvidenceObjectStorage:
        return mem_storage

    def _override_settings() -> Settings:
        return day17_settings

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = _override_storage
    app.dependency_overrides[get_app_settings] = _override_settings
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _make_jpeg_bytes(color: tuple[int, int, int] = (140, 70, 50)) -> bytes:
    img = Image.new("RGB", (60, 40), color=color)
    out = BytesIO()
    img.save(out, format="JPEG")
    return out.getvalue()


def _make_png_bytes(color: tuple[int, int, int] = (50, 95, 130)) -> bytes:
    img = Image.new("RGBA", (50, 50), color=(*color, 220))
    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


def _auth_header(settings: Settings, user: User) -> dict[str, str]:
    token, _ = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        settings=settings,
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_user(
    session: Session, settings: Settings, *, email: str, name: str, is_active: bool = True
) -> User:
    u = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=is_active,
    )
    session.add(u)
    session.flush()
    return u


def _seed_project(session: Session, *, name: str, creator: User, status: str = "ACTIVE") -> Project:
    p = Project(name=name, description="Day 17 rework QA", status=status, created_by=creator.id)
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
            project_id=project.id, contractor_id=c.id, is_active=True, added_by_user_id=added_by.id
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


def _seed_zone(
    session: Session, *, project: Project, creator: User, name: str, geojson: dict
) -> WorkZone:
    repo = WorkZoneRepository()
    norm = repo.validate_and_normalize_geometry(session, geojson_dict=geojson)
    z = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=norm.wkb_element,
        created_by=creator.id,
    )
    session.add(z)
    session.flush()
    return z


def _activity_by_code(session: Session, code: str) -> ActivityType:
    act = session.scalar(select(ActivityType).where(ActivityType.code == code))
    assert act is not None
    return act


def _restore_requirements(session: Session, activity_id: uuid.UUID) -> list[EvidenceRequirement]:
    reqs = list(
        session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == activity_id,
                EvidenceRequirement.is_required.is_(True),
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    assert len(reqs) == 3
    return reqs


def _upload_all_requirements(
    api_client: TestClient,
    *,
    project_id: uuid.UUID,
    wp_id: uuid.UUID,
    headers: dict[str, str],
    reqs: list[EvidenceRequirement],
    tag_prefix: str,
    color_seed: int = 0,
) -> list[dict]:
    items: list[dict] = []
    for idx, req in enumerate(reqs, start=1):
        raw = (
            _make_jpeg_bytes((120 + color_seed * 15, 60 + idx * 10, 40))
            if idx != 2
            else _make_png_bytes((40, 80 + color_seed * 15, 110))
        )
        ext = "jpg" if idx != 2 else "png"
        mime = "image/jpeg" if idx != 2 else "image/png"
        resp = api_client.post(
            f"/api/v1/projects/{project_id}/work-packages/{wp_id}/evidence",
            headers=headers,
            data={"requirement_id": str(req.id)},
            files={"file": (f"{tag_prefix}_req{idx}.{ext}", raw, mime)},
        )
        assert resp.status_code == 201
        items.append(resp.json()["evidence"])
    return items


# ---------------------------------------------------------------------------
# 1. Full Multi-Cycle Rework, Lineage, Isolation & Downstream Readiness
# ---------------------------------------------------------------------------


def test_full_rework_resubmission_multi_cycle_and_downstream_readiness(
    api_client: TestClient,
    db_session: Session,
    day17_settings: Settings,
    mem_storage: _MemStorage,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day17_settings, email=f"pa-{tag}@ex.com", name="PA")
    cs = _seed_user(db_session, day17_settings, email=f"cs-{tag}@ex.com", name="CS")
    fe = _seed_user(db_session, day17_settings, email=f"fe-{tag}@ex.com", name="FE")
    qi = _seed_user(db_session, day17_settings, email=f"qi-{tag}@ex.com", name="QI Elena")

    proj = _seed_project(db_session, name=f"ReworkFull-{tag}", creator=pa)
    ctr = _seed_contractor(db_session, project=proj, name=f"Ctr-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=ctr
    )
    _assign_role(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=proj, creator=pa, name="Zone 1", geojson=POLY_1)
    z2 = _seed_zone(db_session, project=proj, creator=pa, name="Zone 2", geojson=POLY_2)
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")
    reqs = _restore_requirements(db_session, restore.id)

    now = datetime.now(UTC)
    wp = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-REWORK-{tag}",
        status="EVIDENCE_PENDING",
        planned_start_at=now + timedelta(hours=10),
        planned_end_at=now + timedelta(hours=14),
        created_by=cs.id,
    )
    wp_succ = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z2.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-SUCC-{tag}",
        status="BLOCKED",
        planned_start_at=now + timedelta(hours=20),
        planned_end_at=now + timedelta(hours=24),
        created_by=cs.id,
    )
    db_session.add_all([wp, wp_succ])
    db_session.flush()
    for p_item, z_item in ((wp, z1), (wp_succ, z2)):
        db_session.add(
            Reservation(
                project_id=proj.id,
                work_package_id=p_item.id,
                work_zone_id=z_item.id,
                activity_type_id=restore.id,
                reserved_geometry=z_item.geometry,
                start_at=p_item.planned_start_at,
                end_at=p_item.planned_end_at,
                status="CONFIRMED",
                created_by=cs.id,
            )
        )
    db_session.add(
        TaskDependency(
            predecessor_work_package_id=wp.id,
            successor_work_package_id=wp_succ.id,
            is_mandatory=True,
            created_by=pa.id,
        )
    )
    db_session.commit()

    fe_h = _auth_header(day17_settings, fe)
    qi_h = _auth_header(day17_settings, qi)

    # Cannot reopen initial EVIDENCE_PENDING (never arrived from rework)
    r_init_reopen = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework",
        headers=fe_h,
    )
    assert r_init_reopen.status_code == 409

    # Cycle 1: Upload 3 photos -> Submit -> REWORK_REQUIRED
    c1_evs = _upload_all_requirements(
        api_client,
        project_id=proj.id,
        wp_id=wp.id,
        headers=fe_h,
        reqs=reqs,
        tag_prefix="c1",
        color_seed=1,
    )
    sub1_id = c1_evs[0]["submission_id"]
    # Attach FAILED AI finding on cycle 1 evidence to verify Day 15 deferral never blocks rework
    db_session.add(
        AIFinding(
            evidence_id=uuid.UUID(c1_evs[0]["id"]),
            model_name="yolox-s-pothole",
            model_version="1.0.0",
            preprocessing_version="v1",
            status="FAILED",
            error_code="inference_failed",
            error_message="AI disabled",
        )
    )
    db_session.commit()

    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_h,
        ).status_code
        == 200
    )

    r_dec1 = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/inspection-decision",
        headers=qi_h,
        json={
            "decision": "REWORK_REQUIRED",
            "rework_reasons": ["Joint seal incomplete along east curb"],
            "comments": "Reseal and upload updated surface photos.",
        },
    )
    assert r_dec1.status_code == 200
    dec1_id = r_dec1.json()["human_decision"]["id"]
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_succ.id).status == "BLOCKED"

    # Reopen for Rework (Cycle 1 -> Cycle 2 DRAFT)
    r_reopen1 = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework",
        headers={**fe_h, "X-Request-ID": f"reopen1-{tag}"},
        json={"reviewed_rework_reasons": True, "notes": "Reviewed joint defect."},
    )
    assert r_reopen1.status_code == 200
    ro1 = r_reopen1.json()
    assert ro1["previous_status"] == "REWORK_REQUIRED"
    assert ro1["status"] == "EVIDENCE_PENDING"
    assert ro1["mutation_status"] == "REOPENED_FOR_REWORK"
    assert ro1["previous_submission_id"] == sub1_id
    assert ro1["previous_submission_number"] == 1
    assert ro1["previous_submission_status"] == "SUPERSEDED"
    sub2_id = ro1["new_submission_id"]
    assert sub2_id != sub1_id
    assert ro1["new_submission_number"] == 2
    assert ro1["new_submission_status"] == "DRAFT"
    assert ro1["supersedes_submission_id"] == sub1_id
    assert ro1["rework_decision_id"] == dec1_id
    assert ro1["checklist"]["completeness_percent"] == 0
    assert ro1["checklist"]["mandatory_satisfied"] == 0
    assert ro1["checklist"]["is_complete"] is False

    # Idempotent retry of reopen returns UNCHANGED with ZERO duplicates
    r_reopen1_retry = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework",
        headers=fe_h,
    )
    assert r_reopen1_retry.status_code == 200
    assert r_reopen1_retry.json()["mutation_status"] == "UNCHANGED"
    assert r_reopen1_retry.json()["new_submission_id"] == sub2_id
    assert (
        db_session.scalar(
            select(func.count(EvidenceSubmission.id)).where(
                EvidenceSubmission.work_package_id == wp.id
            )
        )
        == 2
    )
    reopen_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(wp.id),
            AuditEvent.action == "WORK_PACKAGE_REOPENED_FOR_REWORK",
        )
    )
    assert reopen_audit is not None
    assert reopen_audit.actor_user_id == fe.id
    assert reopen_audit.actor_role_code == "FIELD_ENGINEER"
    assert reopen_audit.occurred_at.tzinfo is not None
    assert reopen_audit.request_id == f"reopen1-{tag}"
    assert reopen_audit.details_json is not None
    assert reopen_audit.details_json["previous_submission_id"] == sub1_id
    assert reopen_audit.details_json["new_submission_id"] == sub2_id
    assert reopen_audit.details_json["engineer_note"] == "Reviewed joint defect."

    # DB partial unique index forbids a 2nd concurrent DRAFT on same WorkPackage
    with pytest.raises(IntegrityError):
        db_session.add(
            EvidenceSubmission(
                work_package_id=wp.id,
                submitted_by=fe.id,
                submission_number=99,
                status="DRAFT",
            )
        )
        db_session.flush()
    db_session.rollback()

    # DB unique constraint enforces strictly linear 1-to-1 supersedes chain
    with pytest.raises(IntegrityError):
        db_session.add(
            EvidenceSubmission(
                work_package_id=wp.id,
                submitted_by=fe.id,
                submission_number=98,
                status="SUBMITTED",
                supersedes_submission_id=uuid.UUID(sub1_id),
            )
        )
        db_session.flush()
    db_session.rollback()

    # DB check constraint forbids self-superseding submission
    self_sub_id = uuid.uuid4()
    with pytest.raises(IntegrityError):
        db_session.add(
            EvidenceSubmission(
                id=self_sub_id,
                work_package_id=wp.id,
                submitted_by=fe.id,
                submission_number=97,
                status="SUBMITTED",
                supersedes_submission_id=self_sub_id,
            )
        )
        db_session.flush()
    db_session.rollback()

    # Cycle 1 evidence remains intact, in S3, downloadable, and NEVER satisfies Cycle 2 checklist
    r_chk2 = api_client.get(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/checklist",
        headers=fe_h,
    )
    assert r_chk2.status_code == 200
    assert r_chk2.json()["active_submission_id"] == sub2_id
    assert r_chk2.json()["completeness_percent"] == 0
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_h,
        ).status_code
        == 409
    )
    for old_ev in c1_evs:
        assert old_ev["object_key"] in mem_storage.objects
        assert (
            api_client.get(
                f"/api/v1/projects/{proj.id}/evidence/{old_ev['id']}/content",
                headers=qi_h,
            ).status_code
            == 200
        )

    # Cycle 2 partial upload (1/3 -> 33%) stays incomplete (409 on submit) until 3/3 completes
    c2_first = _upload_all_requirements(
        api_client,
        project_id=proj.id,
        wp_id=wp.id,
        headers=fe_h,
        reqs=reqs[:1],
        tag_prefix="c2-p1",
        color_seed=2,
    )
    r_chk2_partial = api_client.get(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/checklist",
        headers=fe_h,
    )
    assert r_chk2_partial.status_code == 200
    assert r_chk2_partial.json()["mandatory_satisfied"] == 1
    assert r_chk2_partial.json()["completeness_percent"] == 33
    assert r_chk2_partial.json()["is_complete"] is False
    r_submit_partial = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert r_submit_partial.status_code == 409
    assert r_submit_partial.json()["error"]["code"] == "EVIDENCE_CHECKLIST_INCOMPLETE"

    c2_rest = _upload_all_requirements(
        api_client,
        project_id=proj.id,
        wp_id=wp.id,
        headers=fe_h,
        reqs=reqs[1:],
        tag_prefix="c2-p2",
        color_seed=20,
    )
    c2_evs = c2_first + c2_rest
    assert all(ev["submission_id"] == sub2_id for ev in c2_evs)
    assert {ev["object_key"] for ev in c1_evs}.isdisjoint({ev["object_key"] for ev in c2_evs})
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_h,
        ).status_code
        == 200
    )

    # Second REWORK_REQUIRED on Cycle 2 -> Reopen creates Cycle 3 (repeated rework cycles!)
    r_dec2 = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/inspection-decision",
        headers=qi_h,
        json={
            "decision": "REWORK_REQUIRED",
            "rework_reasons": ["Minor edge depression still visible"],
        },
    )
    assert r_dec2.status_code == 200
    dec2_id = r_dec2.json()["human_decision"]["id"]
    assert dec2_id != dec1_id

    r_reopen2 = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework",
        headers=fe_h,
    )
    assert r_reopen2.status_code == 200
    ro2 = r_reopen2.json()
    sub3_id = ro2["new_submission_id"]
    assert ro2["new_submission_number"] == 3
    assert ro2["supersedes_submission_id"] == sub2_id
    assert ro2["checklist"]["completeness_percent"] == 0

    # Cycle 3 fresh uploads -> missing object blocks submit -> restore -> submit -> ACCEPTED!
    c3_evs = _upload_all_requirements(
        api_client,
        project_id=proj.id,
        wp_id=wp.id,
        headers=fe_h,
        reqs=reqs,
        tag_prefix="c3",
        color_seed=3,
    )
    assert all(ev["submission_id"] == sub3_id for ev in c3_evs)

    saved_c3_obj = mem_storage.objects.pop(c3_evs[0]["object_key"])
    r_missing = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert (
        r_missing.status_code == 409
        and r_missing.json()["error"]["code"] == "EVIDENCE_OBJECT_MISSING"
    )
    mem_storage.objects[c3_evs[0]["object_key"]] = saved_c3_obj

    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_h,
        ).status_code
        == 200
    )

    r_dec3 = api_client.post(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/inspection-decision",
        headers=qi_h,
        json={"decision": "ACCEPTED", "comments": "All corrections verified."},
    )
    assert r_dec3.status_code == 200
    assert r_dec3.json()["status"] == "ACCEPTED"
    assert r_dec3.json()["human_decision"]["submission_id"] == sub3_id
    assert r_dec3.json()["downstream_readiness_updated"][0]["status"] == "READY_TO_START"

    # Cannot reopen ACCEPTED package -> 409
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework",
            headers=fe_h,
        ).status_code
        == 409
    )

    # Full chronological submission & decision lineage preserved verbatim
    r_hist = api_client.get(
        f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/history",
        headers=qi_h,
    )
    assert r_hist.status_code == 200
    cycles = r_hist.json()["submissions"]
    assert [c["submission_number"] for c in cycles] == [1, 2, 3]
    assert [c["status"] for c in cycles] == ["SUPERSEDED", "SUPERSEDED", "SUBMITTED"]
    assert [c["supersedes_submission_id"] for c in cycles] == [None, sub1_id, sub2_id]
    assert [c["human_decision"]["decision"] for c in cycles] == [
        "REWORK_REQUIRED",
        "REWORK_REQUIRED",
        "ACCEPTED",
    ]
    assert all(len(c["evidence_items"]) == 3 for c in cycles)


# ---------------------------------------------------------------------------
# 2. Reopen Authorization, Validation & Rollback Atomicity
# ---------------------------------------------------------------------------


def test_reopen_authz_validation_state_guards_and_audit_rollback(
    api_client: TestClient,
    db_session: Session,
    day17_settings: Settings,
    mem_storage: _MemStorage,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day17_settings, email=f"pa2-{tag}@ex.com", name="PA2")
    cs = _seed_user(db_session, day17_settings, email=f"cs2-{tag}@ex.com", name="CS2")
    fe = _seed_user(db_session, day17_settings, email=f"fe2-{tag}@ex.com", name="FE2")
    fe_unassigned = _seed_user(db_session, day17_settings, email=f"fe-un-{tag}@ex.com", name="FE-U")
    fe_dead = _seed_user(
        db_session, day17_settings, email=f"fe-dead-{tag}@ex.com", name="FE-Dead", is_active=False
    )
    fe_revoked = _seed_user(db_session, day17_settings, email=f"fe-rev-{tag}@ex.com", name="FE-Rev")
    qi = _seed_user(db_session, day17_settings, email=f"qi2-{tag}@ex.com", name="QI2")

    proj = _seed_project(db_session, name=f"ReopenAuth-{tag}", creator=pa)
    other_proj = _seed_project(db_session, name=f"ReopenOther-{tag}", creator=pa)
    ctr = _seed_contractor(db_session, project=proj, name=f"Ctr2-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=ctr
    )
    _assign_role(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(
        db_session,
        user=fe_unassigned,
        project=proj,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=ctr,
    )
    _assign_role(
        db_session, user=fe_dead, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(
        db_session,
        user=fe_revoked,
        project=proj,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=ctr,
        is_active=False,
    )
    _assign_role(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    db_session.add(
        ProjectContractor(
            project_id=other_proj.id,
            contractor_id=ctr.id,
            is_active=True,
            added_by_user_id=pa.id,
        )
    )
    _assign_role(
        db_session, user=fe, project=other_proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )

    other_ctr = _seed_contractor(db_session, project=proj, name=f"OtherCtr2-{tag}", added_by=pa)
    cs_other_ctr = _seed_user(
        db_session, day17_settings, email=f"cs-octr-{tag}@ex.com", name="CS-OtherCtr"
    )
    fe_other_ctr = _seed_user(
        db_session, day17_settings, email=f"fe-octr-{tag}@ex.com", name="FE-OtherCtr"
    )
    _assign_role(
        db_session,
        user=cs_other_ctr,
        project=proj,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=other_ctr,
    )
    _assign_role(
        db_session,
        user=fe_other_ctr,
        project=proj,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=other_ctr,
    )

    z1 = _seed_zone(db_session, project=proj, creator=pa, name="Z1", geojson=POLY_1)
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")
    reqs = _restore_requirements(db_session, restore.id)

    now = datetime.now(UTC)
    wp = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-AUTH-{tag}",
        status="EVIDENCE_PENDING",
        planned_start_at=now + timedelta(hours=10),
        planned_end_at=now + timedelta(hours=14),
        created_by=cs.id,
    )
    db_session.add(wp)
    db_session.flush()
    db_session.commit()

    fe_h = _auth_header(day17_settings, fe)
    qi_h = _auth_header(day17_settings, qi)

    _upload_all_requirements(
        api_client, project_id=proj.id, wp_id=wp.id, headers=fe_h, reqs=reqs, tag_prefix="auth"
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection", headers=fe_h
        ).status_code
        == 200
    )

    # Cannot reopen while UNDER_INSPECTION
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework", headers=fe_h
        ).status_code
        == 409
    )

    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/inspection-decision",
            headers=qi_h,
            json={"decision": "REWORK_REQUIRED", "rework_reasons": ["Defect"]},
        ).status_code
        == 200
    )

    url = f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/reopen-for-rework"
    assert api_client.post(url).status_code == 401
    assert api_client.post(url, headers=_auth_header(day17_settings, fe_dead)).status_code == 401
    for denied in (pa, cs, qi, fe_unassigned, fe_revoked, fe_other_ctr):
        assert api_client.post(url, headers=_auth_header(day17_settings, denied)).status_code == 403

    # Cross-project concealed 404
    assert (
        api_client.post(
            f"/api/v1/projects/{other_proj.id}/work-packages/{wp.id}/reopen-for-rework",
            headers=fe_h,
        ).status_code
        == 404
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{other_proj.id}/work-packages/{wp.id}/evidence/history",
            headers=fe_h,
        ).status_code
        == 404
    )

    # Explicit confirmation false -> 422
    assert (
        api_client.post(url, headers=fe_h, json={"reviewed_rework_reasons": False}).status_code
        == 422
    )

    history_url = f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/evidence/history"
    assert api_client.get(history_url).status_code == 401
    for denied_hist in (fe_unassigned, fe_revoked, fe_other_ctr, cs_other_ctr):
        assert (
            api_client.get(
                history_url, headers=_auth_header(day17_settings, denied_hist)
            ).status_code
            == 403
        )
    for allowed_hist in (pa, cs, fe, qi):
        r_hist_ok = api_client.get(
            history_url, headers=_auth_header(day17_settings, allowed_hist)
        )
        assert r_hist_ok.status_code == 200
        assert len(r_hist_ok.json()["submissions"]) == 1

    # Archived project blocks reopen with 409 PROJECT_ARCHIVED
    proj.status = "ARCHIVED"
    db_session.commit()
    r_arch = api_client.post(url, headers=fe_h)
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"
    proj.status = "ACTIVE"
    db_session.commit()

    # Missing old Cycle 1 object in storage must NOT break Cycle 2 fresh upload & submission gate
    mem_storage.objects.clear()
    assert api_client.post(url, headers=fe_h).status_code == 200
    _upload_all_requirements(
        api_client,
        project_id=proj.id,
        wp_id=wp.id,
        headers=fe_h,
        reqs=reqs,
        tag_prefix="c2-ok",
        color_seed=9,
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/submit-for-inspection",
            headers=fe_h,
        ).status_code
        == 200
    )

    # Restore REWORK_REQUIRED state cleanly to test rollback guard
    assert (
        api_client.post(
            f"/api/v1/projects/{proj.id}/work-packages/{wp.id}/inspection-decision",
            headers=qi_h,
            json={"decision": "REWORK_REQUIRED", "rework_reasons": ["Cycle 2 test"]},
        ).status_code
        == 200
    )

    # Audit persistence failure rolls back reopen (Submission #2 stays SUBMITTED)
    class _FailingAuditRepo(AuditRepository):
        def create_event(self, session: Session, **kwargs: object) -> AuditEvent:
            raise RuntimeError("Audit failure")

    auth_ctx = AuthorizationService().resolve_project_context(
        db_session, user=fe, project_id=proj.id
    )
    failing_service = EvidenceService(storage=mem_storage, audit_repo=_FailingAuditRepo())
    with pytest.raises(RuntimeError, match="Audit failure"):
        failing_service.reopen_for_rework(
            db_session, auth=auth_ctx, work_package_id=wp.id, request_id="fail-reopen"
        )
    db_session.rollback()
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp.id).status == "REWORK_REQUIRED"
    assert (
        db_session.scalar(
            select(func.count(EvidenceSubmission.id)).where(
                EvidenceSubmission.work_package_id == wp.id
            )
        )
        == 2
    )


# ---------------------------------------------------------------------------
# 3. Live SeaweedFS Concurrent Reopen & Fresh Upload Isolation
# ---------------------------------------------------------------------------


def test_concurrent_reopen_for_rework_with_live_seaweedfs(
    day17_settings: Settings,
) -> None:
    storage = SeaweedFSStorageClient(day17_settings)
    storage.ensure_bucket_exists()
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    tag = uuid.uuid4().hex[:8]
    cleanup_ids: dict[str, uuid.UUID | list[uuid.UUID]] = {}
    obj_keys_to_clean: list[str] = []

    try:
        with SessionLocal() as s:
            pa = _seed_user(s, day17_settings, email=f"pa-c17-{tag}@ex.com", name="PA")
            fe = _seed_user(s, day17_settings, email=f"fe-c17-{tag}@ex.com", name="FE")
            qi = _seed_user(s, day17_settings, email=f"qi-c17-{tag}@ex.com", name="QI")
            proj = _seed_project(s, name=f"Conc17-{tag}", creator=pa)
            ctr = _seed_contractor(s, project=proj, name=f"Ctr17-{tag}", added_by=pa)
            _assign_role(s, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(
                s, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
            )
            _assign_role(s, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
            z1 = _seed_zone(s, project=proj, creator=pa, name="Z-17", geojson=POLY_1)
            restore = _activity_by_code(s, "ROAD_RESTORATION")
            reqs = _restore_requirements(s, restore.id)

            now = datetime.now(UTC)
            wp = WorkPackage(
                project_id=proj.id,
                contractor_id=ctr.id,
                work_zone_id=z1.id,
                activity_type_id=restore.id,
                assigned_engineer_id=fe.id,
                title=f"WP-C17-{tag}",
                status="REWORK_REQUIRED",
                planned_start_at=now + timedelta(hours=10),
                planned_end_at=now + timedelta(hours=14),
                created_by=pa.id,
            )
            s.add(wp)
            s.flush()
            sub1 = EvidenceSubmission(
                work_package_id=wp.id,
                submitted_by=fe.id,
                submission_number=1,
                status="SUBMITTED",
                submitted_at=now,
            )
            s.add(sub1)
            s.flush()
            ev_ids: list[str] = []
            for req in reqs:
                raw = _make_jpeg_bytes((150, 80, 40))
                ev_id = uuid.uuid4()
                key = (
                    f"projects/{proj.id}/work-packages/{wp.id}/submissions/"
                    f"{sub1.id}/evidence/{ev_id}/original.jpg"
                )
                storage.put_object(object_key=key, data=raw, content_type="image/jpeg")
                obj_keys_to_clean.append(key)
                s.add(
                    Evidence(
                        id=ev_id,
                        submission_id=sub1.id,
                        work_package_id=wp.id,
                        requirement_id=req.id,
                        object_key=key,
                        original_filename="c1.jpg",
                        content_type="image/jpeg",
                        size_bytes=len(raw),
                        sha256=hashlib.sha256(raw).hexdigest(),
                        width=60,
                        height=40,
                        uploaded_by=fe.id,
                        uploaded_at=now,
                        status="STORED",
                    )
                )
                ev_ids.append(str(ev_id))
            s.flush()
            s.add(
                HumanDecision(
                    work_package_id=wp.id,
                    submission_id=sub1.id,
                    inspector_id=qi.id,
                    decision="REWORK_REQUIRED",
                    rework_reasons_json=["Surface crack"],
                    evidence_ids_json=ev_ids,
                    decided_at=now,
                )
            )
            s.commit()
            cleanup_ids = {
                "pid": proj.id,
                "cid": ctr.id,
                "wp_id": wp.id,
                "uids": [pa.id, fe.id, qi.id],
            }
            fe_h = _auth_header(day17_settings, fe)
            proj_id, wp_id = proj.id, wp.id

        app = create_app(day17_settings)

        def _override_session() -> Generator[Session]:
            with SessionLocal() as s:
                yield s

        def _override_storage() -> EvidenceObjectStorage:
            return storage

        def _override_settings() -> Settings:
            return day17_settings

        app.dependency_overrides[get_db_session] = _override_session
        app.dependency_overrides[get_evidence_storage] = _override_storage
        app.dependency_overrides[get_app_settings] = _override_settings

        barrier = threading.Barrier(2)

        def _call_reopen() -> tuple[int, str]:
            barrier.wait(timeout=10)
            with TestClient(app) as client:
                r = client.post(
                    f"/api/v1/projects/{proj_id}/work-packages/{wp_id}/reopen-for-rework",
                    headers=fe_h,
                )
                return r.status_code, r.json()["mutation_status"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_call_reopen)
            f2 = pool.submit(_call_reopen)
            outcomes = sorted([f1.result(timeout=20), f2.result(timeout=20)])

        assert outcomes == [(200, "REOPENED_FOR_REWORK"), (200, "UNCHANGED")]

        with SessionLocal() as verify_s:
            subs = list(
                verify_s.scalars(
                    select(EvidenceSubmission)
                    .where(EvidenceSubmission.work_package_id == wp_id)
                    .order_by(EvidenceSubmission.submission_number.asc())
                )
            )
            assert len(subs) == 2
            assert subs[0].status == "SUPERSEDED"
            assert subs[1].status == "DRAFT"
            assert subs[1].supersedes_submission_id == subs[0].id
            for key in obj_keys_to_clean:
                assert storage.head_object(object_key=key) > 0
    finally:
        for key in obj_keys_to_clean:
            storage.delete_object(object_key=key)
        if cleanup_ids:
            with SessionLocal() as cs:
                pid = cleanup_ids["pid"]
                cid = cleanup_ids["cid"]
                wp_c = cleanup_ids["wp_id"]
                uids = cleanup_ids["uids"]
                cs.execute(delete(HumanDecision).where(HumanDecision.work_package_id == wp_c))
                cs.execute(delete(Evidence).where(Evidence.work_package_id == wp_c))
                cs.execute(
                    delete(EvidenceSubmission).where(EvidenceSubmission.work_package_id == wp_c)
                )
                cs.execute(delete(Reservation).where(Reservation.project_id == pid))
                cs.execute(delete(WorkPackage).where(WorkPackage.project_id == pid))
                cs.execute(delete(WorkZone).where(WorkZone.project_id == pid))
                cs.info["allow_test_audit_cleanup"] = True
                cs.execute(text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'"))
                cs.execute(delete(AuditEvent).where(AuditEvent.project_id == pid))
                cs.execute(delete(UserProjectRole).where(UserProjectRole.project_id == pid))
                cs.execute(delete(ProjectContractor).where(ProjectContractor.project_id == pid))
                cs.execute(delete(Project).where(Project.id == pid))
                cs.execute(delete(Contractor).where(Contractor.id == cid))
                cs.execute(delete(User).where(User.id.in_(uids)))
                cs.commit()
        engine.dispose()
