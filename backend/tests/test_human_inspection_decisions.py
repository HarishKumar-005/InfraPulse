"""Day 16 tests for human Quality Inspector decisions, readiness cascade, and invariants."""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session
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
from app.schemas.inspection import HumanDecisionRequest
from app.services.human_inspection_service import HumanInspectionService

POLY_ZONE_1 = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
POLY_ZONE_2 = {
    "type": "Polygon",
    "coordinates": [[[0.02, 0.02], [0.03, 0.02], [0.03, 0.03], [0.02, 0.03], [0.02, 0.02]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


@pytest.fixture(scope="module")
def day16_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day16-test-secret-key-at-least-32-chars",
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
def api_client(db_session: Session, day16_settings: Settings) -> Generator[TestClient]:
    app = create_app(day16_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _auth_header(settings: Settings, user: User) -> dict[str, str]:
    token, _ = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        settings=settings,
    )
    return {"Authorization": f"Bearer {token}"}


def _seed_user(
    session: Session,
    settings: Settings,
    *,
    email: str,
    name: str,
    is_active: bool = True,
) -> User:
    user = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=is_active,
    )
    session.add(user)
    session.flush()
    return user


def _seed_project(
    session: Session,
    *,
    name: str,
    creator: User,
    status: str = "ACTIVE",
) -> Project:
    proj = Project(
        name=name,
        description="Day 16 QA inspection fixture",
        status=status,
        created_by=creator.id,
    )
    session.add(proj)
    session.flush()
    return proj


def _seed_contractor(
    session: Session,
    *,
    project: Project,
    name: str,
    added_by: User,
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
    is_active: bool = True,
) -> UserProjectRole:
    role = session.scalar(select(Role).where(Role.code == role_code.value))
    assert role is not None
    upr = UserProjectRole(
        user_id=user.id,
        project_id=project.id,
        role_id=role.id,
        contractor_id=contractor.id if contractor else None,
        is_active=is_active,
    )
    session.add(upr)
    session.flush()
    return upr


def _seed_zone(
    session: Session,
    *,
    project: Project,
    creator: User,
    name: str,
    geojson: dict,
) -> WorkZone:
    repo = WorkZoneRepository()
    norm = repo.validate_and_normalize_geometry(session, geojson_dict=geojson)
    zone = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=norm.wkb_element,
        created_by=creator.id,
    )
    session.add(zone)
    session.flush()
    return zone


def _activity_by_code(session: Session, code: str) -> ActivityType:
    act = session.scalar(select(ActivityType).where(ActivityType.code == code))
    assert act is not None
    return act


def _seed_under_inspection_package(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    zone: WorkZone,
    activity: ActivityType,
    creator: User,
    engineer: User,
    title: str,
    start_offset_hours: int = 24,
) -> tuple[WorkPackage, EvidenceSubmission, list[Evidence]]:
    now = datetime.now(UTC)
    start_at = now + timedelta(hours=start_offset_hours)
    end_at = start_at + timedelta(hours=4)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=activity.id,
        assigned_engineer_id=engineer.id,
        title=title,
        description="Restoration package under QA inspection",
        status="UNDER_INSPECTION",
        planned_start_at=start_at,
        planned_end_at=end_at,
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()

    session.add(
        Reservation(
            project_id=project.id,
            work_package_id=wp.id,
            work_zone_id=zone.id,
            activity_type_id=activity.id,
            reserved_geometry=zone.geometry,
            start_at=start_at,
            end_at=end_at,
            status="CONFIRMED",
            created_by=creator.id,
        )
    )
    sub = EvidenceSubmission(
        work_package_id=wp.id,
        submitted_by=engineer.id,
        submission_number=1,
        status="SUBMITTED",
        submitted_at=now,
    )
    session.add(sub)
    session.flush()

    reqs = list(
        session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == activity.id,
                EvidenceRequirement.is_required.is_(True),
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    assert len(reqs) >= 1

    ev_rows: list[Evidence] = []
    for idx, req in enumerate(reqs, start=1):
        ev_id = uuid.uuid4()
        payload = f"mock-image-{title}-{idx}".encode()
        ev = Evidence(
            id=ev_id,
            submission_id=sub.id,
            work_package_id=wp.id,
            requirement_id=req.id,
            object_key=(
                f"projects/{project.id}/work-packages/{wp.id}/submissions/"
                f"{sub.id}/evidence/{ev_id}/original.jpg"
            ),
            original_filename=f"photo_{idx}.jpg",
            content_type="image/jpeg",
            size_bytes=len(payload),
            sha256=hashlib.sha256(payload).hexdigest(),
            width=640,
            height=480,
            uploaded_by=engineer.id,
            uploaded_at=now,
            status="STORED",
        )
        session.add(ev)
        ev_rows.append(ev)
    session.flush()
    return wp, sub, ev_rows


# ---------------------------------------------------------------------------
# 1. Core Decision Flows, AI Independence & Downstream Readiness Cascade
# ---------------------------------------------------------------------------


def test_quality_inspector_accept_rework_ai_independence_and_readiness_cascade(
    api_client: TestClient,
    db_session: Session,
    day16_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day16_settings, email=f"pa-{tag}@ex.com", name="PA")
    cs = _seed_user(db_session, day16_settings, email=f"cs-{tag}@ex.com", name="CS")
    fe = _seed_user(db_session, day16_settings, email=f"fe-{tag}@ex.com", name="FE")
    qi = _seed_user(
        db_session, day16_settings, email=f"qi-{tag}@ex.com", name="Inspector Elena"
    )

    project = _seed_project(db_session, name=f"InspProj-{tag}", creator=pa)
    contractor = _seed_contractor(db_session, project=project, name=f"Ctr-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Zone 1", geojson=POLY_ZONE_1)
    z2 = _seed_zone(db_session, project=project, creator=pa, name="Zone 2", geojson=POLY_ZONE_2)
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")

    # Package A: ACCEPTED -> should unlock downstream blocked successor D1
    # EVEN WITH ai_findings PENDING & FAILED!
    wp_a, sub_a, evs_a = _seed_under_inspection_package(
        db_session,
        project=project,
        contractor=contractor,
        zone=z1,
        activity=restore,
        creator=cs,
        engineer=fe,
        title=f"WP-ACC-{tag}",
        start_offset_hours=24,
    )
    # Attach explicit PENDING and FAILED ai_findings rows to prove AI never blocks QA
    db_session.add_all(
        [
            AIFinding(
                evidence_id=evs_a[0].id,
                model_name="yolox-s-pothole",
                model_version="1.0.0",
                preprocessing_version="v1",
                status="PENDING",
            ),
            AIFinding(
                evidence_id=evs_a[1].id,
                model_name="yolox-s-pothole",
                model_version="1.0.0",
                preprocessing_version="v1",
                status="FAILED",
                error_code="inference_failed",
                error_message="Model weights intentionally absent in Day 16.",
            ),
        ]
    )
    db_session.flush()

    # Dependent successor blocked solely on wp_a
    now = datetime.now(UTC)
    wp_succ_a = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=z2.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-SUCC-A-{tag}",
        status="BLOCKED",
        planned_start_at=now + timedelta(hours=36),
        planned_end_at=now + timedelta(hours=40),
        created_by=cs.id,
    )
    db_session.add(wp_succ_a)
    db_session.flush()
    db_session.add(
        Reservation(
            project_id=project.id,
            work_package_id=wp_succ_a.id,
            work_zone_id=z2.id,
            activity_type_id=restore.id,
            reserved_geometry=z2.geometry,
            start_at=wp_succ_a.planned_start_at,
            end_at=wp_succ_a.planned_end_at,
            status="CONFIRMED",
            created_by=cs.id,
        )
    )
    db_session.add(
        TaskDependency(
            predecessor_work_package_id=wp_a.id,
            successor_work_package_id=wp_succ_a.id,
            is_mandatory=True,
            created_by=pa.id,
        )
    )

    # Package B: REWORK_REQUIRED -> must keep its dependent successor D2 BLOCKED
    wp_b, sub_b, evs_b = _seed_under_inspection_package(
        db_session,
        project=project,
        contractor=contractor,
        zone=z1,
        activity=restore,
        creator=cs,
        engineer=fe,
        title=f"WP-REW-{tag}",
        start_offset_hours=50,
    )
    wp_succ_b = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=z2.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-SUCC-B-{tag}",
        status="BLOCKED",
        planned_start_at=now + timedelta(hours=60),
        planned_end_at=now + timedelta(hours=64),
        created_by=cs.id,
    )
    db_session.add(wp_succ_b)
    db_session.flush()
    db_session.add(
        Reservation(
            project_id=project.id,
            work_package_id=wp_succ_b.id,
            work_zone_id=z2.id,
            activity_type_id=restore.id,
            reserved_geometry=z2.geometry,
            start_at=wp_succ_b.planned_start_at,
            end_at=wp_succ_b.planned_end_at,
            status="CONFIRMED",
            created_by=cs.id,
        )
    )
    db_session.add(
        TaskDependency(
            predecessor_work_package_id=wp_b.id,
            successor_work_package_id=wp_succ_b.id,
            is_mandatory=True,
            created_by=pa.id,
        )
    )
    db_session.commit()

    qi_h = _auth_header(day16_settings, qi)
    fe_h = _auth_header(day16_settings, fe)
    cs_h = _auth_header(day16_settings, cs)
    pa_h = _auth_header(day16_settings, pa)

    # 1. ACCEPTED decision works cleanly even with PENDING + FAILED AI findings
    r_acc = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/inspection-decision",
        headers={**qi_h, "X-Request-ID": f"req-acc-{tag}"},
        json={
            "decision": "ACCEPTED",
            "comments": "Surface compaction and joint sealing verified on site.",
        },
    )
    assert r_acc.status_code == 200
    body_acc = r_acc.json()
    assert body_acc["previous_status"] == "UNDER_INSPECTION"
    assert body_acc["status"] == "ACCEPTED"
    assert body_acc["mutation_status"] == "DECISION_RECORDED"
    hd_acc = body_acc["human_decision"]
    assert hd_acc["work_package_id"] == str(wp_a.id)
    assert hd_acc["submission_id"] == str(sub_a.id)
    assert hd_acc["inspector_id"] == str(qi.id)
    assert hd_acc["inspector_name"] == "Inspector Elena"
    assert hd_acc["decision"] == "ACCEPTED"
    assert hd_acc["comments"] == "Surface compaction and joint sealing verified on site."
    assert set(hd_acc["evidence_ids"]) == {str(ev.id) for ev in evs_a}
    assert body_acc["downstream_readiness_updated"][0]["work_package_id"] == str(wp_succ_a.id)
    assert body_acc["downstream_readiness_updated"][0]["status"] == "READY_TO_START"

    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_a.id).status == "ACCEPTED"
    assert db_session.get(WorkPackage, wp_succ_a.id).status == "READY_TO_START"

    # Verify read-only readiness endpoint reflects unlocked successor immediately
    r_ready = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_succ_a.id}/readiness",
        headers=fe_h,
    )
    assert r_ready.status_code == 200
    assert r_ready.json()["work_package_status"] == "READY_TO_START"
    assert r_ready.json()["is_ready"] is True

    # Verify audit event captured full details
    acc_audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.entity_id == str(wp_a.id),
            AuditEvent.action == "HUMAN_INSPECTION_ACCEPTED",
        )
    )
    assert acc_audit is not None
    assert acc_audit.actor_user_id == qi.id
    assert acc_audit.actor_role_code == "QUALITY_INSPECTOR"
    assert acc_audit.request_id == f"req-acc-{tag}"
    assert set(acc_audit.details_json["evidence_ids"]) == {str(ev.id) for ev in evs_a}

    # Verify idempotent exact retry does NOT create duplicate HumanDecision or AuditEvent
    r_acc_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/inspection-decision",
        headers=qi_h,
        json={
            "decision": "ACCEPTED",
            "comments": "Surface compaction and joint sealing verified on site.",
        },
    )
    assert r_acc_repeat.status_code == 200
    assert r_acc_repeat.json()["mutation_status"] == "UNCHANGED"
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(HumanDecision.work_package_id == wp_a.id)
        )
        == 1
    )
    assert (
        db_session.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.entity_id == str(wp_a.id),
                AuditEvent.action == "HUMAN_INSPECTION_ACCEPTED",
            )
        )
        == 1
    )

    # Attempting to overwrite ACCEPTED with REWORK_REQUIRED is rejected -> 409
    r_flip = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/inspection-decision",
        headers=qi_h,
        json={"decision": "REWORK_REQUIRED", "rework_reasons": ["Late objection"]},
    )
    assert r_flip.status_code == 409
    assert r_flip.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"

    # 2. REWORK_REQUIRED decision without AI findings (0 rows) persists reasons & keeps D2 BLOCKED
    r_rew = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_b.id}/inspection-decision",
        headers={**qi_h, "X-Request-ID": f"req-rew-{tag}"},
        json={
            "decision": "REWORK_REQUIRED",
            "rework_reasons": ["Insufficient asphalt compaction along west joint"],
            "comments": "Re-compact edge and upload fresh surface photo.",
        },
    )
    assert r_rew.status_code == 200
    body_rew = r_rew.json()
    assert body_rew["status"] == "REWORK_REQUIRED"
    assert body_rew["mutation_status"] == "DECISION_RECORDED"
    assert body_rew["human_decision"]["submission_id"] == str(sub_b.id)
    assert body_rew["human_decision"]["rework_reasons"] == [
        "Insufficient asphalt compaction along west joint"
    ]
    assert set(body_rew["human_decision"]["evidence_ids"]) == {str(ev.id) for ev in evs_b}

    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_b.id).status == "REWORK_REQUIRED"
    assert db_session.get(WorkPackage, wp_succ_b.id).status == "BLOCKED"

    # Idempotent exact retry of REWORK_REQUIRED -> UNCHANGED with 0 duplicate decisions/audits
    r_rew_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_b.id}/inspection-decision",
        headers=qi_h,
        json={
            "decision": "REWORK_REQUIRED",
            "rework_reasons": ["Insufficient asphalt compaction along west joint"],
            "comments": "Re-compact edge and upload fresh surface photo.",
        },
    )
    assert r_rew_repeat.status_code == 200
    assert r_rew_repeat.json()["mutation_status"] == "UNCHANGED"
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(HumanDecision.work_package_id == wp_b.id)
        )
        == 1
    )

    # Attempting to overwrite REWORK_REQUIRED directly with ACCEPTED -> 409
    r_rew_flip = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_b.id}/inspection-decision",
        headers=qi_h,
        json={"decision": "ACCEPTED", "comments": "Bypass attempt"},
    )
    assert r_rew_flip.status_code == 409
    assert r_rew_flip.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"

    # Multi-predecessor successor stays BLOCKED when only 1 of 2 predecessors is ACCEPTED
    wp_c, _, _ = _seed_under_inspection_package(
        db_session,
        project=project,
        contractor=contractor,
        zone=z1,
        activity=restore,
        creator=cs,
        engineer=fe,
        title=f"WP-MULTIPRED-C-{tag}",
        start_offset_hours=70,
    )
    wp_d_pending = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=z2.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-MULTIPRED-D-{tag}",
        status="IN_PROGRESS",
        planned_start_at=now + timedelta(hours=80),
        planned_end_at=now + timedelta(hours=84),
        created_by=cs.id,
    )
    wp_succ_multi = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=z2.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-SUCC-MULTI-{tag}",
        status="BLOCKED",
        planned_start_at=now + timedelta(hours=90),
        planned_end_at=now + timedelta(hours=94),
        created_by=cs.id,
    )
    db_session.add_all([wp_d_pending, wp_succ_multi])
    db_session.flush()
    for pkg_res in (wp_d_pending, wp_succ_multi):
        db_session.add(
            Reservation(
                project_id=project.id,
                work_package_id=pkg_res.id,
                work_zone_id=z2.id,
                activity_type_id=restore.id,
                reserved_geometry=z2.geometry,
                start_at=pkg_res.planned_start_at,
                end_at=pkg_res.planned_end_at,
                status="CONFIRMED",
                created_by=cs.id,
            )
        )
    db_session.add_all(
        [
            TaskDependency(
                predecessor_work_package_id=wp_c.id,
                successor_work_package_id=wp_succ_multi.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
            TaskDependency(
                predecessor_work_package_id=wp_d_pending.id,
                successor_work_package_id=wp_succ_multi.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
        ]
    )
    db_session.commit()
    r_multi = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_c.id}/inspection-decision",
        headers=qi_h,
        json={"decision": "ACCEPTED", "comments": "First pred accepted"},
    )
    assert r_multi.status_code == 200
    assert r_multi.json()["downstream_readiness_updated"][0]["status"] == "BLOCKED"
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_succ_multi.id).status == "BLOCKED"

    # Cross-contractor CS and unassigned FE denied 403 on GET /inspection-decisions
    other_ctr = _seed_contractor(db_session, project=project, name=f"OtherCtr-{tag}", added_by=pa)
    cs_other = _seed_user(db_session, day16_settings, email=f"cs-other-{tag}@ex.com", name="CS-O")
    fe_other = _seed_user(db_session, day16_settings, email=f"fe-other-{tag}@ex.com", name="FE-O")
    _assign_role(
        db_session,
        user=cs_other,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=other_ctr,
    )
    _assign_role(
        db_session,
        user=fe_other,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    db_session.commit()
    for denied_user in (cs_other, fe_other):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/inspection-decisions",
                headers=_auth_header(day16_settings, denied_user),
            ).status_code
            == 403
        )

    # Decision history readable by authorized project members (PA/CS/FE/QI)
    for hdr in (qi_h, pa_h, cs_h, fe_h):
        r_hist = api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/inspection-decisions",
            headers=hdr,
        )
        assert r_hist.status_code == 200
        assert r_hist.json()["latest_decision"]["id"] == hd_acc["id"]


# ---------------------------------------------------------------------------
# 2. Authorization, Validation & State Machine Rejection Matrix
# ---------------------------------------------------------------------------


def test_inspection_decision_authz_validation_and_state_rejections(
    api_client: TestClient,
    db_session: Session,
    day16_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day16_settings, email=f"pa2-{tag}@ex.com", name="PA2")
    cs = _seed_user(db_session, day16_settings, email=f"cs2-{tag}@ex.com", name="CS2")
    fe = _seed_user(db_session, day16_settings, email=f"fe2-{tag}@ex.com", name="FE2")
    qi = _seed_user(db_session, day16_settings, email=f"qi2-{tag}@ex.com", name="QI2")
    qi_inactive_user = _seed_user(
        db_session,
        day16_settings,
        email=f"qi-dead-{tag}@ex.com",
        name="Inactive QI",
        is_active=False,
    )
    qi_inactive_member = _seed_user(
        db_session,
        day16_settings,
        email=f"qi-revoked-{tag}@ex.com",
        name="Revoked QI",
    )
    outsider_qi = _seed_user(
        db_session, day16_settings, email=f"qi-out-{tag}@ex.com", name="Outsider QI"
    )

    project = _seed_project(db_session, name=f"AuthzProj-{tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherProj-{tag}", creator=pa)
    archived_project = _seed_project(
        db_session, name=f"ArchProj-{tag}", creator=pa, status="ARCHIVED"
    )
    contractor = _seed_contractor(db_session, project=project, name=f"Ctr2-{tag}", added_by=pa)
    arch_ctr = _seed_contractor(
        db_session, project=archived_project, name=f"ArchCtr-{tag}", added_by=pa
    )

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=contractor,
    )
    _assign_role(
        db_session,
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=qi_inactive_user, project=project, role_code=RoleCode.QUALITY_INSPECTOR
    )
    _assign_role(
        db_session,
        user=qi_inactive_member,
        project=project,
        role_code=RoleCode.QUALITY_INSPECTOR,
        is_active=False,
    )
    _assign_role(
        db_session, user=outsider_qi, project=other_project, role_code=RoleCode.QUALITY_INSPECTOR
    )
    _assign_role(
        db_session, user=qi, project=archived_project, role_code=RoleCode.QUALITY_INSPECTOR
    )

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Z1", geojson=POLY_ZONE_1)
    z_arch = _seed_zone(
        db_session, project=archived_project, creator=pa, name="ZArch", geojson=POLY_ZONE_1
    )
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")

    wp_ui, _, _ = _seed_under_inspection_package(
        db_session,
        project=project,
        contractor=contractor,
        zone=z1,
        activity=restore,
        creator=cs,
        engineer=fe,
        title=f"WP-UI-{tag}",
    )
    wp_arch, _, _ = _seed_under_inspection_package(
        db_session,
        project=archived_project,
        contractor=arch_ctr,
        zone=z_arch,
        activity=restore,
        creator=pa,
        engineer=fe,
        title=f"WP-ARCH-{tag}",
    )

    # Non-UNDER_INSPECTION work packages (EVIDENCE_PENDING & CANCELLED)
    now = datetime.now(UTC)
    for idx, bad_status in enumerate(("READY_TO_START", "EVIDENCE_PENDING", "CANCELLED"), start=1):
        bad_wp = WorkPackage(
            project_id=project.id,
            contractor_id=contractor.id,
            work_zone_id=z1.id,
            activity_type_id=restore.id,
            assigned_engineer_id=fe.id,
            title=f"WP-{bad_status}-{tag}",
            status=bad_status,
            planned_start_at=now + timedelta(hours=100 + idx * 6),
            planned_end_at=now + timedelta(hours=104 + idx * 6),
            created_by=cs.id,
        )
        db_session.add(bad_wp)
        db_session.flush()
        db_session.commit()
        r_bad_state = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{bad_wp.id}/inspection-decision",
            headers=_auth_header(day16_settings, qi),
            json={"decision": "ACCEPTED", "comments": "Should fail."},
        )
        assert r_bad_state.status_code == 409
        assert r_bad_state.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"

    db_session.commit()
    qi_h = _auth_header(day16_settings, qi)

    # Unauthenticated -> 401
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ui.id}/inspection-decision",
            json={"decision": "ACCEPTED"},
        ).status_code
        == 401
    )

    # Non-QI roles & inactive membership -> 403; inactive user -> 401
    for forbidden_user in (pa, cs, fe, qi_inactive_member):
        r_forb = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ui.id}/inspection-decision",
            headers=_auth_header(day16_settings, forbidden_user),
            json={"decision": "ACCEPTED"},
        )
        assert r_forb.status_code == 403
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ui.id}/inspection-decision",
            headers=_auth_header(day16_settings, qi_inactive_user),
            json={"decision": "ACCEPTED"},
        ).status_code
        == 401
    )

    # Cross-project isolation: outsider QI accessing wp_ui on project -> 403;
    # outsider QI requesting wp_ui under other_project -> 404
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ui.id}/inspection-decision",
            headers=_auth_header(day16_settings, outsider_qi),
            json={"decision": "ACCEPTED"},
        ).status_code
        == 403
    )
    r_xproj = api_client.post(
        f"/api/v1/projects/{other_project.id}/work-packages/{wp_ui.id}/inspection-decision",
        headers=_auth_header(day16_settings, outsider_qi),
        json={"decision": "ACCEPTED"},
    )
    assert r_xproj.status_code == 404
    assert r_xproj.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"
    assert (
        api_client.get(
            f"/api/v1/projects/{other_project.id}/work-packages/{wp_ui.id}/inspection-decisions",
            headers=_auth_header(day16_settings, outsider_qi),
        ).status_code
        == 404
    )

    # Archived project -> 409 PROJECT_ARCHIVED
    r_arch = api_client.post(
        f"/api/v1/projects/{archived_project.id}/work-packages/{wp_arch.id}/inspection-decision",
        headers=qi_h,
        json={"decision": "ACCEPTED"},
    )
    assert r_arch.status_code == 409
    assert r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Invalid outcomes & missing/short rework reason -> 422
    invalid_payloads = [
        {"decision": "IN_PROGRESS"},
        {"decision": "READY_TO_START"},
        {"decision": "REWORK_REQUIRED"},
        {"decision": "REWORK_REQUIRED", "comments": "   ", "rework_reasons": []},
        {"decision": "REWORK_REQUIRED", "comments": "bad"},
        {"decision": "ACCEPTED", "rework_reasons": ["Should not be allowed on ACCEPTED"]},
    ]
    for bad_payload in invalid_payloads:
        r_val = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ui.id}/inspection-decision",
            headers=qi_h,
            json=bad_payload,
        )
        assert r_val.status_code == 422

    # Ensure zero HumanDecision rows were persisted by rejected attempts
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(HumanDecision.work_package_id == wp_ui.id)
        )
        == 0
    )
    assert db_session.get(WorkPackage, wp_ui.id).status == "UNDER_INSPECTION"


# ---------------------------------------------------------------------------
# 3. Atomic Rollback on Audit Persistence Failure
# ---------------------------------------------------------------------------


def test_audit_failure_rolls_back_human_decision_and_status_mutation(
    db_session: Session,
    day16_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day16_settings, email=f"pa-rb-{tag}@ex.com", name="PA-RB")
    fe = _seed_user(db_session, day16_settings, email=f"fe-rb-{tag}@ex.com", name="FE-RB")
    qi = _seed_user(db_session, day16_settings, email=f"qi-rb-{tag}@ex.com", name="QI-RB")

    project = _seed_project(db_session, name=f"RollbackProj-{tag}", creator=pa)
    contractor = _seed_contractor(db_session, project=project, name=f"CtrRB-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=contractor,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Z-RB", geojson=POLY_ZONE_1)
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")
    wp, _, _ = _seed_under_inspection_package(
        db_session,
        project=project,
        contractor=contractor,
        zone=z1,
        activity=restore,
        creator=pa,
        engineer=fe,
        title=f"WP-RB-{tag}",
    )
    db_session.commit()

    class _FailingAuditRepo(AuditRepository):
        def create_event(self, session: Session, **kwargs: object) -> AuditEvent:
            raise RuntimeError("Simulated audit write failure")

    from app.services.authorization_service import AuthorizationService

    auth_ctx = AuthorizationService().resolve_project_context(
        db_session, user=qi, project_id=project.id
    )
    service = HumanInspectionService(audit_repo=_FailingAuditRepo())

    with pytest.raises(RuntimeError, match="Simulated audit write failure"):
        service.record_decision(
            db_session,
            auth=auth_ctx,
            work_package_id=wp.id,
            payload=HumanDecisionRequest(decision="ACCEPTED", comments="Should roll back."),
            request_id="rb-req",
        )
    db_session.rollback()
    db_session.expire_all()

    assert db_session.get(WorkPackage, wp.id).status == "UNDER_INSPECTION"
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(HumanDecision.work_package_id == wp.id)
        )
        == 0
    )


# ---------------------------------------------------------------------------
# 4. Concurrent Inspector Decisions Under PostgreSQL Advisory Locks
# ---------------------------------------------------------------------------


def test_concurrent_inspectors_cannot_create_conflicting_decisions(
    day16_settings: Settings,
) -> None:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)
    tag = uuid.uuid4().hex[:8]
    cleanup_ids: dict[str, uuid.UUID | list[uuid.UUID]] = {}

    try:
        with SessionLocal() as seed_s:
            pa = _seed_user(seed_s, day16_settings, email=f"pa-conc-{tag}@ex.com", name="PA-C")
            fe = _seed_user(seed_s, day16_settings, email=f"fe-conc-{tag}@ex.com", name="FE-C")
            qi1 = _seed_user(seed_s, day16_settings, email=f"qi1-conc-{tag}@ex.com", name="QI-1")
            qi2 = _seed_user(seed_s, day16_settings, email=f"qi2-conc-{tag}@ex.com", name="QI-2")

            proj = _seed_project(seed_s, name=f"ConcInsp-{tag}", creator=pa)
            ctr = _seed_contractor(seed_s, project=proj, name=f"CtrC-{tag}", added_by=pa)
            _assign_role(
                seed_s, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR
            )
            _assign_role(
                seed_s,
                user=fe,
                project=proj,
                role_code=RoleCode.FIELD_ENGINEER,
                contractor=ctr,
            )
            _assign_role(seed_s, user=qi1, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
            _assign_role(seed_s, user=qi2, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)

            z1 = _seed_zone(seed_s, project=proj, creator=pa, name="Z-C", geojson=POLY_ZONE_1)
            restore = _activity_by_code(seed_s, "ROAD_RESTORATION")
            wp, sub, _ = _seed_under_inspection_package(
                seed_s,
                project=proj,
                contractor=ctr,
                zone=z1,
                activity=restore,
                creator=pa,
                engineer=fe,
                title=f"WP-CONC-{tag}",
            )
            seed_s.commit()

            cleanup_ids = {
                "project_id": proj.id,
                "contractor_id": ctr.id,
                "wp_id": wp.id,
                "sub_id": sub.id,
                "user_ids": [pa.id, fe.id, qi1.id, qi2.id],
            }
            qi1_h = _auth_header(day16_settings, qi1)
            qi2_h = _auth_header(day16_settings, qi2)
            wp_id = wp.id
            proj_id = proj.id

        app = create_app(day16_settings)

        def _override_session() -> Generator[Session]:
            with SessionLocal() as s:
                yield s

        app.dependency_overrides[get_db_session] = _override_session
        barrier = threading.Barrier(2)

        def _post_decision(headers: dict[str, str], body: dict[str, object]) -> int:
            barrier.wait(timeout=10)
            with TestClient(app) as client:
                resp = client.post(
                    f"/api/v1/projects/{proj_id}/work-packages/{wp_id}/inspection-decision",
                    headers=headers,
                    json=body,
                )
                return resp.status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_post_decision, qi1_h, {"decision": "ACCEPTED", "comments": "OK"})
            f2 = pool.submit(
                _post_decision,
                qi2_h,
                {"decision": "REWORK_REQUIRED", "rework_reasons": ["Edge defect"]},
            )
            statuses = sorted([f1.result(timeout=20), f2.result(timeout=20)])

        assert statuses == [200, 409]

        with SessionLocal() as verify_s:
            decisions = list(
                verify_s.scalars(
                    select(HumanDecision).where(HumanDecision.work_package_id == wp_id)
                )
            )
            assert len(decisions) == 1
            wp_row = verify_s.get(WorkPackage, wp_id)
            assert wp_row is not None
            assert wp_row.status == decisions[0].decision
            audits = list(
                verify_s.scalars(
                    select(AuditEvent).where(
                        AuditEvent.entity_id == str(wp_id),
                        AuditEvent.action.in_(
                            ["HUMAN_INSPECTION_ACCEPTED", "HUMAN_INSPECTION_REWORK_REQUIRED"]
                        ),
                    )
                )
            )
            assert len(audits) == 1
    finally:
        if cleanup_ids:
            with SessionLocal() as clean_s:
                pid = cleanup_ids["project_id"]
                cid = cleanup_ids["contractor_id"]
                wp_id_c = cleanup_ids["wp_id"]
                uids = cleanup_ids["user_ids"]
                clean_s.execute(
                    delete(HumanDecision).where(HumanDecision.work_package_id == wp_id_c)
                )
                clean_s.execute(delete(Evidence).where(Evidence.work_package_id == wp_id_c))
                clean_s.execute(
                    delete(EvidenceSubmission).where(
                        EvidenceSubmission.work_package_id == wp_id_c
                    )
                )
                clean_s.execute(delete(Reservation).where(Reservation.project_id == pid))
                clean_s.execute(delete(WorkPackage).where(WorkPackage.project_id == pid))
                clean_s.execute(delete(WorkZone).where(WorkZone.project_id == pid))
                clean_s.info["allow_test_audit_cleanup"] = True
                clean_s.execute(text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'"))
                clean_s.execute(delete(AuditEvent).where(AuditEvent.project_id == pid))
                clean_s.execute(
                    delete(UserProjectRole).where(UserProjectRole.project_id == pid)
                )
                clean_s.execute(
                    delete(ProjectContractor).where(ProjectContractor.project_id == pid)
                )
                clean_s.execute(delete(Project).where(Project.id == pid))
                clean_s.execute(delete(Contractor).where(Contractor.id == cid))
                clean_s.execute(delete(User).where(User.id.in_(uids)))
                clean_s.commit()
        engine.dispose()
