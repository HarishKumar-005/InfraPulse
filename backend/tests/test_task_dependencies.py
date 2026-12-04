"""Day 10 tests for task dependency DAG validation, readiness engine, RBAC, and concurrency."""
from __future__ import annotations

import threading
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session
from app.core.config import Settings
from app.core.permissions import Permission, RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.ai_finding import AIFinding
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.task_dependency import TaskDependency
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.dependency import TaskDependencyCreateRequest
from app.schemas.work_package import WorkPackageCreateRequest
from app.services.authorization_service import AuthorizationService
from app.services.dependency_service import DependencyService
from app.services.work_request_service import WorkRequestService

POLY_ZONE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}


@pytest.fixture()
def day10_settings() -> Settings:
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
def api_client(day10_settings: Settings, db_session: Session) -> Generator[TestClient]:
    app = create_app(settings=day10_settings)
    app.dependency_overrides[get_db_session] = lambda: db_session
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


def _seed_user(session: Session, settings: Settings, *, email: str, display_name: str) -> User:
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


def _seed_project(
    session: Session, *, name: str, creator: User, status_value: str = "ACTIVE"
) -> Project:
    project = Project(
        name=name,
        description="Day 10 dependency test project",
        status=status_value,
        created_by=creator.id,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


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
    session.commit()
    session.refresh(contractor)
    return contractor


def _assign_role(
    session: Session,
    *,
    user: User,
    project: Project,
    role_code: RoleCode,
    contractor: Contractor | None = None,
) -> UserProjectRole:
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


def _seed_zone(session: Session, *, project: Project, creator: User, name: str) -> WorkZone:
    validated = WorkZoneRepository().validate_and_normalize_geometry(
        session, geojson_dict=POLY_ZONE
    )
    zone = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=validated.wkb_element,
        created_by=creator.id,
    )
    session.add(zone)
    session.commit()
    session.refresh(zone)
    return zone


def _seed_wp(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    zone: WorkZone,
    activity: ActivityType,
    creator: User,
    title: str,
    status_value: str = "READY_TO_START",
    with_confirmed_reservation: bool = True,
    assigned_engineer: User | None = None,
    hour_offset: int = 0,
) -> WorkPackage:
    start_at = datetime(2026, 12, 10, 9, 0, tzinfo=UTC) + timedelta(hours=hour_offset)
    end_at = start_at + timedelta(hours=2)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=activity.id,
        assigned_engineer_id=assigned_engineer.id if assigned_engineer else None,
        title=title,
        status=status_value,
        planned_start_at=start_at,
        planned_end_at=end_at,
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()
    if with_confirmed_reservation:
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
    session.commit()
    session.refresh(wp)
    return wp


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "ValidPassphrase!2026"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _activities(session: Session) -> dict[str, ActivityType]:
    rows = list(session.scalars(select(ActivityType).where(ActivityType.project_id.is_(None))))
    return {r.code: r for r in rows}


# ---------------------------------------------------------------------------
# Graph validation: DAG, diamond, cycles, self/duplicate, cross-project
# ---------------------------------------------------------------------------


def test_dag_validation_cycles_duplicates_and_cross_project(
    api_client: TestClient,
    db_session: Session,
    day10_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(
        db_session, day10_settings, email=f"pa-dag-{tag}@example.com", display_name="PA"
    )
    project = _seed_project(db_session, name=f"DAG Proj {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"DAG Ext {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"DC1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=other_project, name=f"DC2 {tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Z1")
    z2 = _seed_zone(db_session, project=other_project, creator=pa, name="Z2")
    acts = _activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    restore = acts["ROAD_RESTORATION"]

    wp_a = _seed_wp(
        db_session, project=project, contractor=c1, zone=z1, activity=cut, creator=pa, title="WP-A"
    )
    wp_b = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cable,
        creator=pa,
        title="WP-B",
    )
    wp_c = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cable,
        creator=pa,
        title="WP-C",
    )
    wp_d = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=restore,
        creator=pa,
        title="WP-D",
    )
    wp_ext = _seed_wp(
        db_session,
        project=other_project,
        contractor=c2,
        zone=z2,
        activity=cut,
        creator=pa,
        title="WP-EXT",
    )

    headers = _login_headers(api_client, email=pa.email)

    # 1. Valid multi-level diamond DAG: A->B, A->C, B->D, C->D
    for pred, succ in ((wp_a, wp_b), (wp_a, wp_c), (wp_b, wp_d), (wp_c, wp_d)):
        r = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{succ.id}/dependencies",
            headers={**headers, "X-Request-ID": f"dag-{tag}"},
            json={"predecessor_work_package_id": str(pred.id)},
        )
        assert r.status_code == 201
        assert r.json()["readiness"]["status"] == "BLOCKED"

    # WP-D now has 2 direct predecessors (WP-B and WP-C)
    r_d = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_d.id}/dependencies",
        headers=headers,
    )
    assert r_d.status_code == 200
    assert r_d.json()["readiness"]["total_predecessors"] == 2
    assert {p["related_work_package_id"] for p in r_d.json()["predecessors"]} == {
        str(wp_b.id),
        str(wp_c.id),
    }

    # 2. Self-dependency -> 422 SELF_DEPENDENCY_NOT_ALLOWED
    r_self = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(wp_a.id)},
    )
    assert r_self.status_code == 422
    assert r_self.json()["error"]["code"] == "SELF_DEPENDENCY_NOT_ALLOWED"

    # 3. Duplicate edge -> 409 DUPLICATE_DEPENDENCY
    r_dup = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_b.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(wp_a.id)},
    )
    assert r_dup.status_code == 409
    assert r_dup.json()["error"]["code"] == "DUPLICATE_DEPENDENCY"

    # 4. Two-node cycle (B -> A when A -> B exists) -> 409 DEPENDENCY_CYCLE_DETECTED
    r_cyc2 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(wp_b.id)},
    )
    assert r_cyc2.status_code == 409
    assert r_cyc2.json()["error"]["code"] == "DEPENDENCY_CYCLE_DETECTED"

    # 5. Multi-hop cycle (D -> A when A -> B -> D exists) -> 409 DEPENDENCY_CYCLE_DETECTED
    r_cycn = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_a.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(wp_d.id)},
    )
    assert r_cycn.status_code == 409
    assert r_cycn.json()["error"]["code"] == "DEPENDENCY_CYCLE_DETECTED"

    # 6. Missing or cross-project predecessor/successor -> 404 WORK_PACKAGE_NOT_FOUND
    for pred_id, succ_id in (
        (wp_ext.id, wp_a.id),
        (wp_a.id, wp_ext.id),
        (wp_ext.id, wp_ext.id),
        (uuid.uuid4(), wp_a.id),
        (wp_a.id, uuid.uuid4()),
    ):
        r_404 = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{succ_id}/dependencies",
            headers=headers,
            json={"predecessor_work_package_id": str(pred_id)},
        )
        assert r_404.status_code == 404
        assert r_404.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"

    # Cross-project GET and DELETE also conceal existence cleanly with 404 WORK_PACKAGE_NOT_FOUND
    r_get_404 = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ext.id}/dependencies",
        headers=headers,
    )
    assert r_get_404.status_code == 404
    assert r_get_404.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"

    r_del_404 = api_client.delete(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ext.id}/dependencies/{wp_a.id}",
        headers=headers,
    )
    assert r_del_404.status_code == 404
    assert r_del_404.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"


# ---------------------------------------------------------------------------
# Readiness lifecycle, downstream recomputation, Day 9 integration, AI!=accept
# ---------------------------------------------------------------------------


def test_readiness_lifecycle_downstream_recompute_day9_integration_and_ai_isolation(
    api_client: TestClient,
    db_session: Session,
    day10_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day10_settings, email=f"pa-rd-{tag}@example.com", display_name="PA")
    cs = _seed_user(db_session, day10_settings, email=f"cs-rd-{tag}@example.com", display_name="CS")
    project = _seed_project(db_session, name=f"Readiness {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"RC1 {tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )

    zone = _seed_zone(db_session, project=project, creator=pa, name="Zone R")
    acts = _activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    restore = acts["ROAD_RESTORATION"]

    # Create WP1 (ACCEPTED), WP2 (UNDER_INSPECTION with COMPLETED AI finding — NOT accepted!),
    # WP3 (REWORK_REQUIRED), WP4 (CANCELLED), WP_DRAFT (no reservation), WP_PROG (IN_PROGRESS).
    wp1 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="WP1 Accepted",
        status_value="ACCEPTED",
        hour_offset=0,
    )
    wp2 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cable,
        creator=pa,
        title="WP2 Screening Done Not Accepted",
        status_value="UNDER_INSPECTION",
        hour_offset=3,
    )
    wp3 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="WP3 Rework",
        status_value="REWORK_REQUIRED",
        hour_offset=6,
    )
    wp4 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="WP4 Cancelled",
        status_value="CANCELLED",
        with_confirmed_reservation=False,
        hour_offset=9,
    )
    wp_draft = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=restore,
        creator=pa,
        title="WP Draft No Res",
        status_value="DRAFT",
        with_confirmed_reservation=False,
        hour_offset=12,
    )
    wp_in_prog = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=restore,
        creator=pa,
        title="WP In Progress",
        status_value="IN_PROGRESS",
        hour_offset=15,
    )

    # Attach COMPLETED zero-detection AI finding to WP2 -> must NEVER count as ACCEPTED!
    req = db_session.scalar(select(EvidenceRequirement).limit(1))
    assert req is not None
    sub = EvidenceSubmission(
        work_package_id=wp2.id, submitted_by=cs.id, submission_number=1, status="SUBMITTED"
    )
    db_session.add(sub)
    db_session.flush()
    ev = Evidence(
        submission_id=sub.id,
        work_package_id=wp2.id,
        requirement_id=req.id,
        object_key=f"projects/{project.id}/wp/{wp2.id}/sub/{sub.id}/ev.jpg",
        original_filename="photo.jpg",
        content_type="image/jpeg",
        size_bytes=1024,
        sha256="b" * 64,
        width=800,
        height=600,
        uploaded_by=cs.id,
    )
    db_session.add(ev)
    db_session.flush()
    db_session.add(
        AIFinding(
            evidence_id=ev.id,
            model_name="yolox-s-pothole",
            model_version="1.0",
            preprocessing_version="1",
            status="COMPLETED",
            detections_json=[],
        )
    )
    db_session.commit()

    pa_headers = _login_headers(api_client, email=pa.email)
    cs_headers = _login_headers(api_client, email=cs.email)

    # 1. Day 9 submission with 0 prerequisites -> READY_TO_START + CONFIRMED
    r_clear = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages",
        headers=cs_headers,
        json={
            "title": "WP Target",
            "work_zone_id": str(zone.id),
            "activity_type_id": str(restore.id),
            "planned_start_at": "2026-12-12T09:00:00Z",
            "planned_end_at": "2026-12-12T11:00:00Z",
        },
    )
    assert r_clear.status_code == 201
    target_id = uuid.UUID(r_clear.json()["work_package"]["id"])
    assert r_clear.json()["work_package"]["status"] == "READY_TO_START"
    assert r_clear.json()["reservation"]["status"] == "CONFIRMED"

    # 2. Add ACCEPTED predecessor WP1 -> Target stays READY_TO_START (no duplicate READY event)
    r_add_acc = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{target_id}/dependencies",
        headers=pa_headers,
        json={"predecessor_work_package_id": str(wp1.id)},
    )
    assert r_add_acc.status_code == 201
    assert r_add_acc.json()["readiness"]["status"] == "READY_TO_START"
    ready_events_before = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(target_id),
                AuditEvent.action == "WORK_PACKAGE_READY_TO_START",
            )
        )
    )
    assert len(ready_events_before) == 1

    # 3. Add WP2 (AI COMPLETED, still UNDER_INSPECTION) -> Target recomputed to BLOCKED!
    r_add_ai = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{target_id}/dependencies",
        headers=pa_headers,
        json={"predecessor_work_package_id": str(wp2.id)},
    )
    assert r_add_ai.status_code == 201
    assert r_add_ai.json()["readiness"]["status"] == "BLOCKED"
    assert r_add_ai.json()["readiness"]["is_ready"] is False
    assert r_add_ai.json()["readiness"]["accepted_predecessors"] == 1

    # 4. Also add WP3 (REWORK_REQUIRED) and WP4 (CANCELLED) -> stays BLOCKED (1 BLOCKED event)
    for pred in (wp3, wp4):
        r_p = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{target_id}/dependencies",
            headers=pa_headers,
            json={"predecessor_work_package_id": str(pred.id)},
        )
        assert r_p.status_code == 201
        assert r_p.json()["readiness"]["status"] == "BLOCKED"

    blocked_events = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(target_id),
                AuditEvent.action == "WORK_PACKAGE_READINESS_BLOCKED",
            )
        )
    )
    assert len(blocked_events) == 1

    # 5. Wire transitive downstream package WP_DOWN depending on target -> remains BLOCKED
    wp_down = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=restore,
        creator=pa,
        title="WP Downstream",
        status_value="READY_TO_START",
        hour_offset=20,
    )
    r_down = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_down.id}/dependencies",
        headers=pa_headers,
        json={"predecessor_work_package_id": str(target_id)},
    )
    assert r_down.status_code == 201
    assert r_down.json()["readiness"]["status"] == "BLOCKED"

    # 6. Packages without CONFIRMED reservation (WP_DRAFT) cannot become READY_TO_START
    r_draft_dep = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_draft.id}/dependencies",
        headers=pa_headers,
        json={"predecessor_work_package_id": str(wp1.id)},
    )
    assert r_draft_dep.status_code == 201
    assert r_draft_dep.json()["readiness"]["status"] == "DRAFT"
    assert r_draft_dep.json()["readiness"]["is_ready"] is False
    assert r_draft_dep.json()["readiness"]["has_confirmed_reservation"] is False

    # 7. IN_PROGRESS package never moves backwards even with unsatisfied predecessor
    r_prog_dep = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_in_prog.id}/dependencies",
        headers=pa_headers,
        json={"predecessor_work_package_id": str(wp2.id)},
    )
    assert r_prog_dep.status_code == 201
    assert r_prog_dep.json()["readiness"]["status"] == "IN_PROGRESS"

    # 8. Delete WP3 and WP4 dependencies while WP2 still pending -> Target stays BLOCKED
    for pred in (wp3, wp4):
        r_del = api_client.delete(
            f"/api/v1/projects/{project.id}/work-packages/{target_id}/dependencies/{pred.id}",
            headers=pa_headers,
        )
        assert r_del.status_code == 200
        assert r_del.json()["readiness"]["status"] == "BLOCKED"

    # 9. Predecessor WP2 becomes ACCEPTED -> unlocks Target (READY_TO_START),
    # while transitive WP_DOWN remains BLOCKED because Target is READY_TO_START (not ACCEPTED)!
    wp2_row = db_session.get(WorkPackage, wp2.id)
    assert wp2_row is not None
    wp2_row.status = "ACCEPTED"
    dep_svc = DependencyService()
    recomputed = dep_svc.reevaluate_downstream_readiness(
        db_session,
        project_id=project.id,
        predecessor_work_package_id=wp2.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.QUALITY_INSPECTOR.value,
        request_id=f"accept-{tag}",
        trigger="HUMAN_DECISION_ACCEPTED",
        commit=True,
    )
    recomputed_by_id = {item.work_package_id: item.status for item in recomputed}
    assert recomputed_by_id == {
        target_id: "READY_TO_START",
        wp_in_prog.id: "IN_PROGRESS",
    }
    refreshed_down = db_session.get(WorkPackage, wp_down.id)
    assert refreshed_down is not None and refreshed_down.status == "BLOCKED"

    # 10. Deleting final dependency from a BLOCKED package re-evaluates to READY_TO_START
    r_del_down = api_client.delete(
        f"/api/v1/projects/{project.id}/work-packages/{wp_down.id}/dependencies/{target_id}",
        headers=pa_headers,
    )
    assert r_del_down.status_code == 200
    assert r_del_down.json()["readiness"]["status"] == "READY_TO_START"
    assert r_del_down.json()["readiness"]["is_ready"] is True


# ---------------------------------------------------------------------------
# Authorization, scope isolation, archived project & rollback atomicity
# ---------------------------------------------------------------------------


def test_dependency_rbac_scope_archived_and_audit_rollback(
    api_client: TestClient,
    db_connection: Connection,
    db_session: Session,
    day10_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(
        db_session, day10_settings, email=f"pa-sec-{tag}@example.com", display_name="PA"
    )
    cs1 = _seed_user(
        db_session, day10_settings, email=f"cs1-sec-{tag}@example.com", display_name="CS1"
    )
    cs2 = _seed_user(
        db_session, day10_settings, email=f"cs2-sec-{tag}@example.com", display_name="CS2"
    )
    fe_assigned = _seed_user(
        db_session, day10_settings, email=f"fe1-sec-{tag}@example.com", display_name="FE1"
    )
    fe_other = _seed_user(
        db_session, day10_settings, email=f"fe2-sec-{tag}@example.com", display_name="FE2"
    )
    qi = _seed_user(
        db_session, day10_settings, email=f"qi-sec-{tag}@example.com", display_name="QI"
    )
    outsider = _seed_user(
        db_session, day10_settings, email=f"out-sec-{tag}@example.com", display_name="Out"
    )

    project = _seed_project(db_session, name=f"Dep RBAC {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"Dep Other {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"SC1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"SC2 {tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=cs2,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c2,
    )
    _assign_role(
        db_session,
        user=fe_assigned,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe_other, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    zone = _seed_zone(db_session, project=project, creator=pa, name="Sec Zone")
    cut = _activities(db_session)["ROAD_CUTTING"]
    wp1 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="Sec WP1",
    )
    wp2 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="Sec WP2",
        assigned_engineer=fe_assigned,
        hour_offset=3,
    )

    # Unauthenticated -> 401 across GET, POST, and DELETE
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies"
        ).status_code
        == 401
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies",
            json={"predecessor_work_package_id": str(wp1.id)},
        ).status_code
        == 401
    )
    assert (
        api_client.delete(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies/{wp1.id}"
        ).status_code
        == 401
    )

    pa_h = _login_headers(api_client, email=pa.email)
    cs1_h = _login_headers(api_client, email=cs1.email)
    cs2_h = _login_headers(api_client, email=cs2.email)
    fe_ok_h = _login_headers(api_client, email=fe_assigned.email)
    fe_no_h = _login_headers(api_client, email=fe_other.email)
    qi_h = _login_headers(api_client, email=qi.email)
    out_h = _login_headers(api_client, email=outsider.email)

    # Non-member -> 403 PROJECT_ACCESS_DENIED
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies", headers=out_h
        ).status_code
        == 403
    )

    # CS, FE, QI cannot POST or DELETE dependencies -> 403 PERMISSION_DENIED
    for h in (cs1_h, fe_ok_h, qi_h):
        r_post = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies",
            headers=h,
            json={"predecessor_work_package_id": str(wp1.id)},
        )
        assert r_post.status_code == 403
        assert r_post.json()["error"]["code"] == "PERMISSION_DENIED"

    # PA adds wp1 -> wp2
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies",
            headers=pa_h,
            json={"predecessor_work_package_id": str(wp1.id)},
        ).status_code
        == 201
    )

    # DELETE forbidden for outsider and non-PA roles (CS, FE, QI)
    assert (
        api_client.delete(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies/{wp1.id}",
            headers=out_h,
        ).status_code
        == 403
    )
    for h in (cs1_h, fe_ok_h, qi_h):
        r_del = api_client.delete(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies/{wp1.id}",
            headers=h,
        )
        assert r_del.status_code == 403
        assert r_del.json()["error"]["code"] == "PERMISSION_DENIED"

    # Read scope: PA, QI, owning CS1, assigned FE -> 200; CS2 & unassigned FE -> 403
    for h in (pa_h, qi_h, cs1_h, fe_ok_h):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies", headers=h
            ).status_code
            == 200
        )
    for h in (cs2_h, fe_no_h):
        assert (
            api_client.get(
                f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies", headers=h
            ).status_code
            == 403
        )

    # Audit failure rolls back edge creation and WP readiness change atomically
    wp3 = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="Rollback WP3",
        hour_offset=6,
    )

    class _FailingAudit:
        def create_event(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Audit DB error")

    pa_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=pa,
        project_id=project.id,
        required_permission=Permission.PROJECT_MANAGE,
    )
    sp = db_connection.begin_nested()
    with pytest.raises(RuntimeError, match="Audit DB error"):
        DependencyService(audit_repo=_FailingAudit()).add_dependency(  # type: ignore[arg-type]
            db_session,
            auth=pa_auth,
            successor_id=wp3.id,
            payload=TaskDependencyCreateRequest(predecessor_work_package_id=wp1.id),
        )
    sp.rollback()

    assert (
        db_session.scalar(
            select(TaskDependency).where(TaskDependency.successor_work_package_id == wp3.id)
        )
        is None
    )
    wp3_refreshed = db_session.get(WorkPackage, wp3.id)
    assert wp3_refreshed is not None and wp3_refreshed.status == "READY_TO_START"

    # Archived project: read allowed (200), POST & DELETE rejected (409 PROJECT_ARCHIVED)
    project.status = "ARCHIVED"
    db_session.commit()
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies", headers=pa_h
        ).status_code
        == 200
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp3.id}/dependencies",
            headers=pa_h,
            json={"predecessor_work_package_id": str(wp1.id)},
        ).status_code
        == 409
    )
    assert (
        api_client.delete(
            f"/api/v1/projects/{project.id}/work-packages/{wp2.id}/dependencies/{wp1.id}",
            headers=pa_h,
        ).status_code
        == 409
    )


# ---------------------------------------------------------------------------
# Concurrent PostgreSQL cycle protection test (independent sessions)
# ---------------------------------------------------------------------------


def test_concurrent_reverse_dependency_insertions_cannot_create_cycle(
    day10_settings: Settings,
) -> None:
    """Two concurrent sessions attempting A->B and B->A must allow strictly one edge."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_id: uuid.UUID | None = None

    try:
        with SessionLocal() as seed_session:
            pa = _seed_user(
                seed_session, day10_settings, email=f"pa-crace-{tag}@example.com", display_name="PA"
            )
            created_user_id = pa.id
            project = _seed_project(seed_session, name=f"Cycle Race {tag}", creator=pa)
            created_project_id = project.id
            c1 = _seed_contractor(seed_session, project=project, name=f"CR {tag}", added_by=pa)
            created_contractor_id = c1.id
            _assign_role(
                seed_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR
            )
            zone = _seed_zone(seed_session, project=project, creator=pa, name="Race Z")
            cut = _activities(seed_session)["ROAD_CUTTING"]
            wp_a = _seed_wp(
                seed_session,
                project=project,
                contractor=c1,
                zone=zone,
                activity=cut,
                creator=pa,
                title="Race A",
                hour_offset=0,
            )
            wp_b = _seed_wp(
                seed_session,
                project=project,
                contractor=c1,
                zone=zone,
                activity=cut,
                creator=pa,
                title="Race B",
                hour_offset=3,
            )
            wp_a_id, wp_b_id = wp_a.id, wp_b.id

        barrier = threading.Barrier(2)

        def _worker(pred_id: uuid.UUID, succ_id: uuid.UUID) -> str:
            svc = DependencyService()
            authz = AuthorizationService()
            with SessionLocal() as worker_session:
                actor = worker_session.get(User, created_user_id)
                assert actor is not None
                auth = authz.resolve_project_context(
                    worker_session,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.PROJECT_MANAGE,
                )
                barrier.wait(timeout=5)
                try:
                    svc.add_dependency(
                        worker_session,
                        auth=auth,
                        successor_id=succ_id,
                        payload=TaskDependencyCreateRequest(predecessor_work_package_id=pred_id),
                    )
                    return "CREATED"
                except Exception as exc:
                    worker_session.rollback()
                    return getattr(exc, "code", type(exc).__name__)

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_worker, wp_a_id, wp_b_id)
            f2 = pool.submit(_worker, wp_b_id, wp_a_id)
            results = sorted([f1.result(timeout=15), f2.result(timeout=15)])

        assert results == ["CREATED", "DEPENDENCY_CYCLE_DETECTED"]

        with SessionLocal() as verify_session:
            edges = list(
                verify_session.scalars(
                    select(TaskDependency).where(
                        TaskDependency.predecessor_work_package_id.in_([wp_a_id, wp_b_id]),
                        TaskDependency.successor_work_package_id.in_([wp_a_id, wp_b_id]),
                    )
                )
            )
            assert len(edges) == 1
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.execute(
                    delete(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
                wp_ids_stmt = select(WorkPackage.id).where(
                    WorkPackage.project_id == created_project_id
                )
                cleanup_session.execute(
                    delete(TaskDependency).where(
                        TaskDependency.successor_work_package_id.in_(wp_ids_stmt)
                    )
                )
                cleanup_session.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkZone).where(WorkZone.project_id == created_project_id)
                )
                cleanup_session.info["allow_test_audit_cleanup"] = True
                cleanup_session.execute(
                    text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'")
                )
                cleanup_session.execute(
                    delete(AuditEvent).where(AuditEvent.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(Project).where(Project.id == created_project_id)
                )
            if created_contractor_id is not None:
                cleanup_session.execute(
                    delete(Contractor).where(Contractor.id == created_contractor_id)
                )
            if created_user_id is not None:
                cleanup_session.execute(delete(User).where(User.id == created_user_id))
            cleanup_session.commit()
        engine.dispose()


def test_deep_chain_cycle_optional_edges_and_non_regression(
    api_client: TestClient,
    db_session: Session,
    day10_settings: Settings,
) -> None:
    """Verify >200-hop cycles fail closed, optional edges allow readiness, and execution holds."""
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(
        db_session, day10_settings, email=f"pa-deep-{tag}@example.com", display_name="PA"
    )
    project = _seed_project(db_session, name=f"Deep Chain {tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"DC {tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    zone = _seed_zone(db_session, project=project, creator=pa, name="Deep Zone")
    cut = _activities(db_session)["ROAD_CUTTING"]
    headers = _login_headers(api_client, email=pa.email)

    # 1. Build a 205-node chain n[0] -> n[1] -> ... -> n[204] and ensure n[204] -> n[0] rejects
    base_start = datetime(2026, 9, 1, 8, 0, tzinfo=UTC)
    nodes = [
        WorkPackage(
            project_id=project.id,
            contractor_id=c1.id,
            work_zone_id=zone.id,
            activity_type_id=cut.id,
            title=f"Chain {i}",
            description=None,
            status="READY_TO_START",
            planned_start_at=base_start + timedelta(hours=i),
            planned_end_at=base_start + timedelta(hours=i + 1),
            created_by=pa.id,
        )
        for i in range(205)
    ]
    db_session.add_all(nodes)
    db_session.flush()
    edges = [
        TaskDependency(
            predecessor_work_package_id=nodes[i].id,
            successor_work_package_id=nodes[i + 1].id,
            is_mandatory=True,
            created_by=pa.id,
        )
        for i in range(204)
    ]
    db_session.add_all(edges)
    db_session.commit()

    r_deep_cycle = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{nodes[0].id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(nodes[-1].id)},
    )
    assert r_deep_cycle.status_code == 409
    assert r_deep_cycle.json()["error"]["code"] == "DEPENDENCY_CYCLE_DETECTED"

    # 2. Optional edge (is_mandatory=False) does not block READY_TO_START, but still enforces DAG
    pred_reserved = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="Optional Pred",
        status_value="RESERVED",
    )
    succ_ready = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=zone,
        activity=cut,
        creator=pa,
        title="Optional Succ",
        status_value="READY_TO_START",
        hour_offset=3,
    )
    r_opt = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{succ_ready.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(pred_reserved.id), "is_mandatory": False},
    )
    assert r_opt.status_code == 201
    assert r_opt.json()["readiness"]["status"] == "READY_TO_START"
    assert r_opt.json()["readiness"]["is_ready"] is True
    assert r_opt.json()["readiness"]["total_predecessors"] == 0
    assert r_opt.json()["readiness"]["blocking_predecessors"] == []

    r_opt_cyc = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{pred_reserved.id}/dependencies",
        headers=headers,
        json={"predecessor_work_package_id": str(succ_ready.id)},
    )
    assert r_opt_cyc.status_code == 409
    assert r_opt_cyc.json()["error"]["code"] == "DEPENDENCY_CYCLE_DETECTED"

    # 3. Pre-reservation & execution/terminal states never move when edges added or re-evaluated
    untouchable_states = [
        "REQUESTED",
        "EVIDENCE_PENDING",
        "UNDER_INSPECTION",
        "REWORK_REQUIRED",
        "ACCEPTED",
        "CANCELLED",
    ]
    protected_wps: list[tuple[WorkPackage, str]] = []
    for idx, state_name in enumerate(untouchable_states):
        wp = _seed_wp(
            db_session,
            project=project,
            contractor=c1,
            zone=zone,
            activity=cut,
            creator=pa,
            title=f"Hold {state_name}",
            status_value=state_name,
            hour_offset=6 + idx,
        )
        protected_wps.append((wp, state_name))
        r_hold = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp.id}/dependencies",
            headers=headers,
            json={"predecessor_work_package_id": str(pred_reserved.id)},
        )
        assert r_hold.status_code == 201
        assert r_hold.json()["readiness"]["status"] == state_name
        assert r_hold.json()["readiness"]["is_ready"] is False

    pred_row = db_session.get(WorkPackage, pred_reserved.id)
    assert pred_row is not None
    pred_row.status = "ACCEPTED"
    recomputed = DependencyService().reevaluate_downstream_readiness(
        db_session,
        project_id=project.id,
        predecessor_work_package_id=pred_reserved.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.QUALITY_INSPECTOR.value,
        request_id=f"hold-{tag}",
        commit=True,
    )
    status_map = {item.work_package_id: item.status for item in recomputed}
    assert status_map[succ_ready.id] == "READY_TO_START"
    for wp, expected_state in protected_wps:
        assert status_map[wp.id] == expected_state


def test_concurrent_work_request_and_dependency_lock_order(
    day10_settings: Settings,
) -> None:
    """Concurrent WorkRequest submission (2001->2002) and dependency add (2002) never deadlock."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []

    try:
        with SessionLocal() as seed_session:
            pa = _seed_user(
                seed_session,
                day10_settings,
                email=f"pa-mix-{tag}@example.com",
                display_name="Mix PA",
            )
            cs = _seed_user(
                seed_session,
                day10_settings,
                email=f"cs-mix-{tag}@example.com",
                display_name="Mix CS",
            )
            created_user_ids = [pa.id, cs.id]
            project = _seed_project(seed_session, name=f"Mix Race {tag}", creator=pa)
            created_project_id = project.id
            contractor = _seed_contractor(
                seed_session, project=project, name=f"MC {tag}", added_by=pa
            )
            created_contractor_id = contractor.id
            _assign_role(
                seed_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR
            )
            _assign_role(
                seed_session,
                user=cs,
                project=project,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=contractor,
            )
            zone = _seed_zone(seed_session, project=project, creator=pa, name="Mix Zone")
            cut = _activities(seed_session)["ROAD_CUTTING"]
            seed_session.add(
                ActivityCompatibility(
                    project_id=project.id,
                    activity_a_id=cut.id,
                    activity_b_id=cut.id,
                    rule="COMPATIBLE",
                    reason="Same crew staging",
                    updated_by=pa.id,
                )
            )
            seed_session.commit()
            wp_a = _seed_wp(
                seed_session,
                project=project,
                contractor=contractor,
                zone=zone,
                activity=cut,
                creator=pa,
                title="Mix A",
                status_value="RESERVED",
            )
            wp_b = _seed_wp(
                seed_session,
                project=project,
                contractor=contractor,
                zone=zone,
                activity=cut,
                creator=pa,
                title="Mix B",
                status_value="RESERVED",
                hour_offset=3,
            )
            pa_id = pa.id
            cs_id = cs.id
            zone_id = zone.id
            cut_id = cut.id
            wp_a_id = wp_a.id
            wp_b_id = wp_b.id

        barrier = threading.Barrier(2)

        def _submit_request() -> str:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s1:
                actor = s1.get(User, cs_id)
                assert actor is not None
                auth = authz.resolve_project_context(
                    s1,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.WORK_PACKAGE_MANAGE,
                )
                barrier.wait(timeout=5)
                res = svc.submit_work_request(
                    s1,
                    auth=auth,
                    payload=WorkPackageCreateRequest(
                        work_zone_id=zone_id,
                        activity_type_id=cut_id,
                        title="Concurrent Clear Request",
                        planned_start_at=datetime(2026, 10, 1, 8, 0, tzinfo=UTC),
                        planned_end_at=datetime(2026, 10, 1, 10, 0, tzinfo=UTC),
                    ),
                )
                return f"{res.conflict_check.outcome}:{res.work_package.status}"

        def _wire_dependency() -> str:
            svc = DependencyService()
            authz = AuthorizationService()
            with SessionLocal() as s2:
                actor = s2.get(User, pa_id)
                assert actor is not None
                auth = authz.resolve_project_context(
                    s2,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.PROJECT_MANAGE,
                )
                barrier.wait(timeout=5)
                res = svc.add_dependency(
                    s2,
                    auth=auth,
                    successor_id=wp_b_id,
                    payload=TaskDependencyCreateRequest(predecessor_work_package_id=wp_a_id),
                )
                return res.readiness.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_req = pool.submit(_submit_request)
            f_dep = pool.submit(_wire_dependency)
            assert f_req.result(timeout=15) == "CLEAR:READY_TO_START"
            assert f_dep.result(timeout=15) == "BLOCKED"
    finally:
        with SessionLocal() as cleanup_session:
            if created_project_id is not None:
                cleanup_session.execute(
                    delete(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
                wp_ids_stmt = select(WorkPackage.id).where(
                    WorkPackage.project_id == created_project_id
                )
                cleanup_session.execute(
                    delete(TaskDependency).where(
                        TaskDependency.successor_work_package_id.in_(wp_ids_stmt)
                    )
                )
                cleanup_session.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(WorkZone).where(WorkZone.project_id == created_project_id)
                )
                cleanup_session.info["allow_test_audit_cleanup"] = True
                cleanup_session.execute(
                    text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'")
                )
                cleanup_session.execute(
                    delete(AuditEvent).where(AuditEvent.project_id == created_project_id)
                )
                cleanup_session.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup_session.execute(
                    delete(Project).where(Project.id == created_project_id)
                )
            if created_contractor_id is not None:
                cleanup_session.execute(
                    delete(Contractor).where(Contractor.id == created_contractor_id)
                )
            if created_user_ids:
                cleanup_session.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup_session.commit()
        engine.dispose()
