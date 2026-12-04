"""Day 13 tests for work-package execution transitions, guards, audits, and concurrency."""

from __future__ import annotations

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
from app.core.permissions import Permission, RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.ai_finding import AIFinding
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
from app.models.evidence import Evidence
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
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.dependency import TaskDependencyCreateRequest
from app.schemas.work_package import ReservationCancelRequest
from app.services.authorization_service import AuthorizationService
from app.services.dependency_service import DependencyService
from app.services.work_execution_service import WorkExecutionService
from app.services.work_request_service import WorkRequestService

POLY_ZONE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


@pytest.fixture(scope="module")
def day13_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day13-test-secret-key-at-least-32-chars",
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
def api_client(db_session: Session, day13_settings: Settings) -> Generator[TestClient]:
    app = create_app(day13_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    with TestClient(app) as client:
        yield client


def _seed_user(session: Session, settings: Settings, *, email: str, name: str) -> User:
    u = User(
        email=normalize_email(email),
        password_hash=hash_password(TEST_PASSWORD, settings),
        display_name=name,
        is_active=True,
    )
    session.add(u)
    session.flush()
    return u


def _seed_project(session: Session, *, name: str, creator: User) -> Project:
    p = Project(
        name=name,
        description="Day 13 test project",
        status="ACTIVE",
        created_by=creator.id,
    )
    session.add(p)
    session.flush()
    return p


def _seed_contractor(
    session: Session, *, project: Project, name: str, added_by: User, assoc_active: bool = True
) -> Contractor:
    c = Contractor(name=name, status="ACTIVE")
    session.add(c)
    session.flush()
    session.add(
        ProjectContractor(
            project_id=project.id,
            contractor_id=c.id,
            is_active=assoc_active,
            added_by_user_id=added_by.id,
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


def _seed_zone(
    session: Session, *, project: Project, creator: User, name: str, status_value: str = "ACTIVE"
) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=POLY_ZONE)
    zone = WorkZone(
        project_id=project.id,
        name=name,
        status=status_value,
        geometry=geo.wkb_element,
        created_by=creator.id,
    )
    session.add(zone)
    session.flush()
    return zone


def _road_cutting_activity(session: Session) -> ActivityType:
    act = session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_CUTTING"))
    assert act is not None
    return act


def _seed_wp_with_res(
    session: Session,
    *,
    project: Project,
    contractor: Contractor,
    zone: WorkZone,
    activity: ActivityType,
    creator: User,
    title: str,
    status_value: str = "READY_TO_START",
    assigned_engineer: User | None = None,
    res_status: str | None = "CONFIRMED",
    hour_offset: int = 0,
) -> tuple[WorkPackage, Reservation | None]:
    start_at = datetime(2026, 12, 6, 8, 0, tzinfo=UTC) + timedelta(hours=hour_offset)
    end_at = start_at + timedelta(hours=4)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=activity.id,
        assigned_engineer_id=assigned_engineer.id if assigned_engineer else None,
        title=title,
        description=f"Test work package {title}",
        status=status_value,
        planned_start_at=start_at,
        planned_end_at=end_at,
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()
    res: Reservation | None = None
    if res_status is not None:
        res = Reservation(
            project_id=project.id,
            work_package_id=wp.id,
            work_zone_id=zone.id,
            activity_type_id=activity.id,
            reserved_geometry=zone.geometry,
            start_at=start_at,
            end_at=end_at,
            status=res_status,
            cancellation_reason="Cancelled by test" if res_status == "CANCELLED" else None,
            created_by=creator.id,
        )
        session.add(res)
        session.flush()
    return wp, res


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": TEST_PASSWORD},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# A. Start-Work Transition, Guards, Readiness Reconciliation & Authz Tests
# ---------------------------------------------------------------------------


def test_start_work_package_lifecycle_authz_guards_and_idempotency(
    api_client: TestClient,
    db_session: Session,
    day13_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day13_settings, email=f"pa-{tag}@ex.com", name="PA")
    cs = _seed_user(db_session, day13_settings, email=f"cs-{tag}@ex.com", name="CS")
    fe_assigned = _seed_user(
        db_session, day13_settings, email=f"fe1-{tag}@ex.com", name="FE Assigned"
    )
    fe_other_same_c = _seed_user(
        db_session, day13_settings, email=f"fe2-{tag}@ex.com", name="FE Unassigned"
    )
    fe_c2 = _seed_user(db_session, day13_settings, email=f"fe3-{tag}@ex.com", name="FE C2")
    qi = _seed_user(db_session, day13_settings, email=f"qi-{tag}@ex.com", name="QI")
    outsider = _seed_user(db_session, day13_settings, email=f"out-{tag}@ex.com", name="Out")

    project = _seed_project(db_session, name=f"ExecStart-{tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherStart-{tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"C1-{tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2-{tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=fe_assigned,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(
        db_session,
        user=fe_other_same_c,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe_c2, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c2
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session,
        user=outsider,
        project=other_project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )

    z_active = _seed_zone(
        db_session, project=project, creator=pa, name="Active Zone", status_value="ACTIVE"
    )
    z_suspended = _seed_zone(
        db_session, project=project, creator=pa, name="Suspended Zone", status_value="SUSPENDED"
    )
    z_other = _seed_zone(
        db_session,
        project=other_project,
        creator=outsider,
        name="Other Zone",
        status_value="ACTIVE",
    )
    cut = _road_cutting_activity(db_session)

    # 1. Valid READY_TO_START work package assigned to fe_assigned
    wp_ready, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="ReadyAssigned",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        hour_offset=0,
    )
    # 2. Unassigned package & C2 package
    wp_unassigned, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="UnassignedWP",
        status_value="READY_TO_START",
        assigned_engineer=None,
        hour_offset=4,
    )
    # 3. Missing reservation
    wp_no_res, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="NoResWP",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        res_status=None,
        hour_offset=8,
    )
    # 4. Cancelled reservation while WP remained READY_TO_START
    wp_can_res, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="CancelledResWP",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        res_status="CANCELLED",
        hour_offset=12,
    )
    # 5. Inactive work zone
    wp_susp_zone, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_suspended,
        activity=cut,
        creator=cs,
        title="SuspendedZoneWP",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        hour_offset=16,
    )
    # 6. Pending mandatory predecessor (BLOCKED) & stale READY_TO_START needing reconciliation
    wp_pred, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="PendingPred",
        status_value="IN_PROGRESS",
        assigned_engineer=fe_assigned,
        hour_offset=20,
    )
    wp_blocked, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="BlockedSucc",
        status_value="BLOCKED",
        assigned_engineer=fe_assigned,
        hour_offset=24,
    )
    wp_stale_ready, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="StaleReadySucc",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        hour_offset=28,
    )
    db_session.add_all(
        [
            TaskDependency(
                predecessor_work_package_id=wp_pred.id,
                successor_work_package_id=wp_blocked.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
            TaskDependency(
                predecessor_work_package_id=wp_pred.id,
                successor_work_package_id=wp_stale_ready.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
        ]
    )
    # 7. Pre-reservation / invalid states + cross-project WP
    wp_reserved, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="ReservedOnly",
        status_value="RESERVED",
        assigned_engineer=fe_assigned,
        hour_offset=32,
    )
    wp_draft, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z_active,
        activity=cut,
        creator=cs,
        title="DraftWP",
        status_value="DRAFT",
        assigned_engineer=fe_assigned,
        res_status=None,
        hour_offset=36,
    )
    wp_other_proj, _ = _seed_wp_with_res(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_other,
        activity=cut,
        creator=outsider,
        title="ExternalWP",
        status_value="READY_TO_START",
        assigned_engineer=fe_assigned,
        hour_offset=0,
    )
    db_session.commit()

    # Unauthenticated -> 401
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start"
        ).status_code
        == 401
    )

    fe1_h = _login_headers(api_client, email=fe_assigned.email)
    fe2_h = _login_headers(api_client, email=fe_other_same_c.email)
    fe_c2_h = _login_headers(api_client, email=fe_c2.email)
    cs_h = _login_headers(api_client, email=cs.email)
    pa_h = _login_headers(api_client, email=pa.email)
    qi_h = _login_headers(api_client, email=qi.email)
    out_h = _login_headers(api_client, email=outsider.email)

    # Authorization denials
    for role_hdr in (cs_h, pa_h, qi_h, out_h):
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
                headers=role_hdr,
            ).status_code
            == 403
        )
    # Other contractor FE -> 403 CONTRACTOR_SCOPE_DENIED
    r_c2 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
        headers=fe_c2_h,
    )
    assert r_c2.status_code == 403 and r_c2.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"
    # Same-contractor unassigned FE -> 403 ENGINEER_ASSIGNMENT_REQUIRED
    for target_wp in (wp_ready, wp_unassigned):
        r_unassg = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{target_wp.id}/start",
            headers=fe2_h,
        )
        assert r_unassg.status_code == 403
        assert r_unassg.json()["error"]["code"] == "ENGINEER_ASSIGNMENT_REQUIRED"
    # Cross-project package ID concealed -> 404
    r_ext = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_other_proj.id}/start",
        headers=fe1_h,
    )
    assert r_ext.status_code == 404 and r_ext.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"

    # Guard rejections (missing/cancelled res, inactive zone, pending pred, stale ready)
    r_no_res = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_no_res.id}/start",
        headers=fe1_h,
    )
    assert (
        r_no_res.status_code == 409 and r_no_res.json()["error"]["code"] == "RESERVATION_REQUIRED"
    )

    r_can_res = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_can_res.id}/start",
        headers=fe1_h,
    )
    assert (
        r_can_res.status_code == 409
        and r_can_res.json()["error"]["code"] == "RESERVATION_CANCELLED"
    )

    r_zone = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_susp_zone.id}/start",
        headers=fe1_h,
    )
    assert r_zone.status_code == 409 and r_zone.json()["error"]["code"] == "WORK_ZONE_NOT_ACTIVE"

    r_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_blocked.id}/start",
        headers=fe1_h,
    )
    assert (
        r_blocked.status_code == 409
        and r_blocked.json()["error"]["code"] == "WORK_PACKAGE_NOT_READY"
    )
    assert r_blocked.json()["error"]["details"] == [
        {
            "code": "PREDECESSOR_NOT_ACCEPTED",
            "message": "PendingPred [IN_PROGRESS]",
            "work_package_id": str(wp_pred.id),
            "title": "PendingPred",
            "status": "IN_PROGRESS",
        }
    ]

    # Stale READY_TO_START with unaccepted predecessor reconciles to BLOCKED with blockers
    r_stale = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_stale_ready.id}/start",
        headers=fe1_h,
    )
    assert (
        r_stale.status_code == 409 and r_stale.json()["error"]["code"] == "WORK_PACKAGE_NOT_READY"
    )
    assert r_stale.json()["error"]["details"][0]["work_package_id"] == str(wp_pred.id)
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_stale_ready.id).status == "BLOCKED"  # type: ignore[union-attr]
    reconcile_audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(wp_stale_ready.id),
                AuditEvent.action == "WORK_PACKAGE_READINESS_BLOCKED",
            )
        )
    )
    assert len(reconcile_audits) == 1
    assert reconcile_audits[0].details_json["new_status"] == "BLOCKED"

    for bad_wp in (wp_reserved, wp_draft):
        r_bad = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{bad_wp.id}/start",
            headers=fe1_h,
        )
        assert r_bad.status_code == 409
        assert r_bad.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"

    # Happy path: assigned FE starts wp_ready -> IN_PROGRESS + WORK_PACKAGE_STARTED audit
    r_start = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
        headers={**fe1_h, "X-Request-ID": f"start-{tag}"},
        json={"status": "ACCEPTED"},  # verify ignored / never triggers arbitrary status override
    )
    assert r_start.status_code == 200
    body = r_start.json()
    assert body["work_package_id"] == str(wp_ready.id)
    assert body["previous_status"] == "READY_TO_START"
    assert body["status"] == "IN_PROGRESS"
    assert body["mutation_status"] == "STARTED"
    assert datetime.fromisoformat(body["transitioned_at"]).tzinfo is not None

    # Idempotent repeat start -> UNCHANGED and zero duplicate audits
    r_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
        headers=fe1_h,
    )
    assert r_repeat.status_code == 200
    assert r_repeat.json()["mutation_status"] == "UNCHANGED"
    assert r_repeat.json()["status"] == "IN_PROGRESS"

    start_audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(wp_ready.id),
                AuditEvent.action == "WORK_PACKAGE_STARTED",
            )
        )
    )
    assert len(start_audits) == 1
    assert start_audits[0].actor_user_id == fe_assigned.id
    assert start_audits[0].actor_role_code == RoleCode.FIELD_ENGINEER.value
    assert start_audits[0].request_id == f"start-{tag}"
    assert start_audits[0].details_json["previous_status"] == "READY_TO_START"
    assert start_audits[0].details_json["new_status"] == "IN_PROGRESS"

    # Archived project rejects start attempts (even on IN_PROGRESS idempotency) -> 409
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
        headers=fe1_h,
    )
    assert r_arch.status_code == 409 and r_arch.json()["error"]["code"] == "PROJECT_ARCHIVED"

    # Inactive contractor association blocks execution commands -> 403
    project.status = "ACTIVE"
    assoc = db_session.scalar(
        select(ProjectContractor).where(
            ProjectContractor.project_id == project.id,
            ProjectContractor.contractor_id == c1.id,
        )
    )
    assert assoc is not None
    assoc.is_active = False
    db_session.commit()
    r_inact = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ready.id}/start",
        headers=fe1_h,
    )
    assert (
        r_inact.status_code == 403
        and r_inact.json()["error"]["code"] == "CONTRACTOR_ASSOCIATION_INACTIVE"
    )


# ---------------------------------------------------------------------------
# B. Submit-for-Evidence Transition, Boundary & Rollback Tests
# ---------------------------------------------------------------------------


def test_submit_for_evidence_lifecycle_boundaries_and_audit_rollback(
    api_client: TestClient,
    db_connection: Connection,
    db_session: Session,
    day13_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day13_settings, email=f"pa-ev-{tag}@ex.com", name="PA")
    cs = _seed_user(db_session, day13_settings, email=f"cs-ev-{tag}@ex.com", name="CS")
    fe1 = _seed_user(db_session, day13_settings, email=f"fe1-ev-{tag}@ex.com", name="FE1")
    fe2 = _seed_user(db_session, day13_settings, email=f"fe2-ev-{tag}@ex.com", name="FE2")
    fe_c2 = _seed_user(db_session, day13_settings, email=f"fec2-ev-{tag}@ex.com", name="FE C2")
    qi = _seed_user(db_session, day13_settings, email=f"qi-ev-{tag}@ex.com", name="QI")

    project = _seed_project(db_session, name=f"EvSubmit-{tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherEv-{tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"C1-ev-{tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2-ev-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=fe2, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=fe_c2, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c2
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Ev Zone")
    z_other = _seed_zone(db_session, project=other_project, creator=pa, name="Other Ev Zone")
    cut = _road_cutting_activity(db_session)

    wp_inprog, res_inprog = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs,
        title="InProgressWP",
        status_value="IN_PROGRESS",
        assigned_engineer=fe1,
        hour_offset=0,
    )
    wp_other_ev, _ = _seed_wp_with_res(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_other,
        activity=cut,
        creator=pa,
        title="OtherProjEvWP",
        status_value="IN_PROGRESS",
        assigned_engineer=fe1,
        hour_offset=0,
    )
    wp_ready, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs,
        title="SkipReadyWP",
        status_value="READY_TO_START",
        assigned_engineer=fe1,
        hour_offset=5,
    )
    later_wps = []
    for idx, state in enumerate(("UNDER_INSPECTION", "REWORK_REQUIRED", "ACCEPTED", "CANCELLED")):
        w, _ = _seed_wp_with_res(
            db_session,
            project=project,
            contractor=c1,
            zone=z1,
            activity=cut,
            creator=cs,
            title=f"Later-{state}",
            status_value=state,
            assigned_engineer=fe1,
            hour_offset=10 + idx * 5,
        )
        later_wps.append(w)
    db_session.commit()

    fe1_h = _login_headers(api_client, email=fe1.email)
    fe2_h = _login_headers(api_client, email=fe2.email)
    fe_c2_h = _login_headers(api_client, email=fe_c2.email)
    cs_h = _login_headers(api_client, email=cs.email)
    pa_h = _login_headers(api_client, email=pa.email)
    qi_h = _login_headers(api_client, email=qi.email)

    # Unauthenticated & cross-project checks on /submit-for-evidence
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/submit-for-evidence"
        ).status_code
        == 401
    )
    r_ext_ev = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_other_ev.id}/submit-for-evidence",
        headers=fe1_h,
    )
    assert (
        r_ext_ev.status_code == 404
        and r_ext_ev.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"
    )

    # Unauthorized roles & unassigned/cross-contractor engineers rejected -> 403
    for h in (fe2_h, fe_c2_h, cs_h, pa_h, qi_h):
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/submit-for-evidence",
                headers=h,
            ).status_code
            == 403
        )

    # READY_TO_START cannot skip directly; later/cancelled states cannot move backwards -> 409
    for bad_wp in (wp_ready, *later_wps):
        r_bad = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{bad_wp.id}/submit-for-evidence",
            headers=fe1_h,
        )
        assert r_bad.status_code == 409
        assert r_bad.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"

    # Audit failure rolls back both start and submit_for_evidence mutations cleanly!
    class _FailingAudit:
        def create_event(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Simulated audit log write failure")

    fe_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=fe1,
        project_id=project.id,
        required_permission=Permission.WORK_PACKAGE_READ,
    )
    failing_exec = WorkExecutionService(audit_repo=_FailingAudit())  # type: ignore[arg-type]

    sp1 = db_connection.begin_nested()
    with pytest.raises(RuntimeError, match="Simulated audit log write failure"):
        failing_exec.start_work_package(db_session, auth=fe_auth, work_package_id=wp_ready.id)
    sp1.rollback()
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_ready.id).status == "READY_TO_START"  # type: ignore[union-attr]

    sp2 = db_connection.begin_nested()
    with pytest.raises(RuntimeError, match="Simulated audit log write failure"):
        failing_exec.submit_for_evidence(db_session, auth=fe_auth, work_package_id=wp_inprog.id)
    sp2.rollback()
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_inprog.id).status == "IN_PROGRESS"  # type: ignore[union-attr]

    # Happy path: IN_PROGRESS -> EVIDENCE_PENDING, reservation preserved, 0 fabricated rows
    r_sub = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/submit-for-evidence",
        headers={**fe1_h, "X-Request-ID": f"ev-{tag}"},
    )
    assert r_sub.status_code == 200
    body = r_sub.json()
    assert body["work_package_id"] == str(wp_inprog.id)
    assert body["previous_status"] == "IN_PROGRESS"
    assert body["status"] == "EVIDENCE_PENDING"
    assert body["mutation_status"] == "SUBMITTED_FOR_EVIDENCE"

    # Idempotent repeat submit-for-evidence -> UNCHANGED & no duplicate audit
    r_rep = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/submit-for-evidence",
        headers=fe1_h,
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["mutation_status"] == "UNCHANGED"

    # Cannot transition backwards from EVIDENCE_PENDING -> IN_PROGRESS via /start
    r_back = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/start",
        headers=fe1_h,
    )
    assert (
        r_back.status_code == 409
        and r_back.json()["error"]["code"] == "INVALID_WORK_PACKAGE_TRANSITION"
    )

    db_session.expire_all()
    assert res_inprog is not None
    assert db_session.get(Reservation, res_inprog.id).status == "CONFIRMED"  # type: ignore[union-attr]
    ev_audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(wp_inprog.id),
                AuditEvent.action == "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE",
            )
        )
    )
    assert len(ev_audits) == 1
    assert ev_audits[0].actor_user_id == fe1.id
    assert ev_audits[0].actor_role_code == RoleCode.FIELD_ENGINEER.value
    assert ev_audits[0].request_id == f"ev-{tag}"
    assert ev_audits[0].details_json["previous_status"] == "IN_PROGRESS"
    assert ev_audits[0].details_json["new_status"] == "EVIDENCE_PENDING"

    # Archived project blocks /submit-for-evidence -> 409 PROJECT_ARCHIVED
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch_ev = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/submit-for-evidence",
        headers=fe1_h,
    )
    assert r_arch_ev.status_code == 409 and r_arch_ev.json()["error"]["code"] == "PROJECT_ARCHIVED"
    assert (
        db_session.scalar(
            select(func.count(EvidenceSubmission.id)).where(
                EvidenceSubmission.work_package_id == wp_inprog.id
            )
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(Evidence.work_package_id == wp_inprog.id)
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(
                HumanDecision.work_package_id == wp_inprog.id
            )
        )
        == 0
    )
    assert db_session.scalar(select(func.count(AIFinding.id))) == 0


# ---------------------------------------------------------------------------
# C. Multi-Thread PostgreSQL Concurrency Serialization Tests
# ---------------------------------------------------------------------------


def test_concurrent_start_vs_cancel_and_dependency_mutation(
    day13_settings: Settings,
) -> None:
    """Concurrent start vs reservation-cancel and start vs add-dependency serialize cleanly."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []

    try:
        with SessionLocal() as setup:
            pa = _seed_user(setup, day13_settings, email=f"conc-pa-{tag}@ex.com", name="PA")
            cs = _seed_user(setup, day13_settings, email=f"conc-cs-{tag}@ex.com", name="CS")
            fe = _seed_user(setup, day13_settings, email=f"conc-fe-{tag}@ex.com", name="FE")
            created_user_ids = [pa.id, cs.id, fe.id]

            project = _seed_project(setup, name=f"ConcExec-{tag}", creator=pa)
            created_project_id = project.id
            c1 = _seed_contractor(setup, project=project, name=f"C1-{tag}", added_by=pa)
            created_contractor_id = c1.id

            _assign_role(setup, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(
                setup,
                user=cs,
                project=project,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=c1,
            )
            _assign_role(
                setup, user=fe, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
            )
            z1 = _seed_zone(setup, project=project, creator=pa, name="Conc Zone")
            cut = _road_cutting_activity(setup)

            # Pair 1: concurrent start vs cancel_reservation
            wp_sc, res_sc = _seed_wp_with_res(
                setup,
                project=project,
                contractor=c1,
                zone=z1,
                activity=cut,
                creator=cs,
                title="StartVsCancel",
                status_value="READY_TO_START",
                assigned_engineer=fe,
                hour_offset=0,
            )
            # Pair 2: concurrent start vs add_dependency (non-ACCEPTED predecessor wp_pred)
            wp_pred, _ = _seed_wp_with_res(
                setup,
                project=project,
                contractor=c1,
                zone=z1,
                activity=cut,
                creator=cs,
                title="UnacceptedPred",
                status_value="IN_PROGRESS",
                assigned_engineer=fe,
                hour_offset=6,
            )
            wp_sd, _ = _seed_wp_with_res(
                setup,
                project=project,
                contractor=c1,
                zone=z1,
                activity=cut,
                creator=cs,
                title="StartVsDep",
                status_value="READY_TO_START",
                assigned_engineer=fe,
                hour_offset=12,
            )
            assert res_sc is not None
            setup.commit()

            pa_id, cs_id, fe_id = pa.id, cs.id, fe.id
            project_id = project.id
            wp_sc_id, res_sc_id = wp_sc.id, res_sc.id
            wp_pred_id, wp_sd_id = wp_pred.id, wp_sd.id

        # 1. Start vs Cancel race
        barrier1 = threading.Barrier(2)

        def _do_start_1() -> tuple[str, str]:
            exec_svc = WorkExecutionService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, fe_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier1.wait()
                try:
                    out = exec_svc.start_work_package(s, auth=ctx, work_package_id=wp_sc_id)
                    return ("OK", out.status)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        def _do_cancel_1() -> tuple[str, str]:
            req_svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, cs_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier1.wait()
                try:
                    out = req_svc.cancel_reservation(
                        s,
                        auth=ctx,
                        reservation_id=res_sc_id,
                        payload=ReservationCancelRequest(reason="Race cancel"),
                    )
                    return ("OK", out.mutation_status)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_start1 = pool.submit(_do_start_1)
            f_cancel1 = pool.submit(_do_cancel_1)
            r1 = f_start1.result(timeout=20)
            c1_res = f_cancel1.result(timeout=20)

        assert (r1[0] == "OK") != (c1_res[0] == "OK")

        # 2. Start vs Add-Dependency race
        barrier2 = threading.Barrier(2)

        def _do_start_2() -> tuple[str, str]:
            exec_svc = WorkExecutionService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, fe_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier2.wait()
                try:
                    out = exec_svc.start_work_package(s, auth=ctx, work_package_id=wp_sd_id)
                    return ("OK", out.status)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        def _do_dep_2() -> tuple[str, str]:
            dep_svc = DependencyService()
            authz = AuthorizationService()
            with SessionLocal() as s:
                user = s.get(User, pa_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier2.wait()
                try:
                    out = dep_svc.add_dependency(
                        s,
                        auth=ctx,
                        successor_id=wp_sd_id,
                        payload=TaskDependencyCreateRequest(
                            predecessor_work_package_id=wp_pred_id,
                            is_mandatory=True,
                        ),
                    )
                    return ("OK", out.readiness.status)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_start2 = pool.submit(_do_start_2)
            f_dep2 = pool.submit(_do_dep_2)
            s2 = f_start2.result(timeout=20)
            d2 = f_dep2.result(timeout=20)

        assert d2[0] == "OK"
        with SessionLocal() as verify:
            wp1 = verify.get(WorkPackage, wp_sc_id)
            res1 = verify.get(Reservation, res_sc_id)
            wp2 = verify.get(WorkPackage, wp_sd_id)
            assert wp1 is not None and res1 is not None and wp2 is not None
            if r1[0] == "OK":
                assert wp1.status == "IN_PROGRESS" and res1.status == "CONFIRMED"
            else:
                assert wp1.status == "CANCELLED" and res1.status == "CANCELLED"

            # Either add_dependency landed first -> start failed 409 WORK_PACKAGE_NOT_READY,
            # or start landed first -> wp2 is IN_PROGRESS and was NOT corrupted back to BLOCKED.
            if s2[0] == "OK":
                assert wp2.status == "IN_PROGRESS"
            else:
                assert s2 == ("ERR", "WORK_PACKAGE_NOT_READY")
                assert wp2.status == "BLOCKED"
    finally:
        with SessionLocal() as cleanup:
            if created_project_id is not None:
                wp_ids = select(WorkPackage.id).where(WorkPackage.project_id == created_project_id)
                cleanup.execute(
                    delete(TaskDependency).where(
                        TaskDependency.successor_work_package_id.in_(wp_ids)
                    )
                )
                cleanup.execute(
                    delete(TaskDependency).where(
                        TaskDependency.predecessor_work_package_id.in_(wp_ids)
                    )
                )
                cleanup.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup.execute(delete(WorkZone).where(WorkZone.project_id == created_project_id))
                cleanup.info["allow_test_audit_cleanup"] = True
                cleanup.execute(text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'"))
                cleanup.execute(
                    delete(AuditEvent).where(
                        (AuditEvent.project_id == created_project_id)
                        | (AuditEvent.actor_user_id.in_(created_user_ids))
                    )
                )
                cleanup.execute(
                    delete(UserProjectRole).where(UserProjectRole.project_id == created_project_id)
                )
                cleanup.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup.execute(delete(Project).where(Project.id == created_project_id))
            if created_contractor_id is not None:
                cleanup.execute(delete(Contractor).where(Contractor.id == created_contractor_id))
            if created_user_ids:
                cleanup.execute(delete(User).where(User.id.in_(created_user_ids)))
            cleanup.commit()
        engine.dispose()
