"""Day 12 tests for reservation preview, cancellation, readiness inspection, and impact graph."""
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
from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent
from app.models.contractor import Contractor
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
from app.schemas.work_package import ReservationCancelRequest, WorkPackageCreateRequest
from app.services.authorization_service import AuthorizationService
from app.services.work_request_service import WorkRequestService

POLY_ZONE_1 = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
POLY_ZONE_2 = {
    "type": "Polygon",
    "coordinates": [[[0.05, 0.0], [0.06, 0.0], [0.06, 0.01], [0.05, 0.01], [0.05, 0.0]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


@pytest.fixture(scope="module")
def day12_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day12-test-secret-key-at-least-32-chars",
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
def api_client(
    db_session: Session, day12_settings: Settings
) -> Generator[TestClient]:
    app = create_app(day12_settings)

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
        description="Day 12 test project",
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
    session: Session,
    *,
    project: Project,
    creator: User,
    name: str,
    geojson: dict[str, object] = POLY_ZONE_1,
    status_value: str = "ACTIVE",
) -> WorkZone:
    validated = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=geojson)
    wz = WorkZone(
        project_id=project.id,
        name=name,
        status=status_value,
        geometry=validated.wkb_element,
        created_by=creator.id,
    )
    session.add(wz)
    session.flush()
    return wz


def _activities(session: Session) -> dict[str, ActivityType]:
    return {a.code: a for a in session.scalars(select(ActivityType))}


def _set_rule(
    session: Session,
    *,
    project: Project,
    a1: ActivityType,
    a2: ActivityType,
    rule: str,
    updater: User,
) -> None:
    low, high = (a1.id, a2.id) if a1.id <= a2.id else (a2.id, a1.id)
    session.add(
        ActivityCompatibility(
            project_id=project.id,
            activity_a_id=low,
            activity_b_id=high,
            rule=rule,
            reason=f"Test rule {rule}",
            updated_by=updater.id,
        )
    )
    session.flush()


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
    reservation_status: str | None = "CONFIRMED",
    assigned_engineer: User | None = None,
    hour_offset: int = 0,
) -> tuple[WorkPackage, Reservation | None]:
    start_at = datetime(2026, 12, 6, 9, 0, tzinfo=UTC) + timedelta(hours=hour_offset)
    end_at = start_at + timedelta(hours=4)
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

    res: Reservation | None = None
    if reservation_status is not None:
        res = Reservation(
            project_id=project.id,
            work_package_id=wp.id,
            work_zone_id=zone.id,
            activity_type_id=activity.id,
            reserved_geometry=zone.geometry,
            start_at=start_at,
            end_at=end_at,
            status=reservation_status,
            cancellation_reason="Prior cancel" if reservation_status == "CANCELLED" else None,
            created_by=creator.id,
        )
        session.add(res)
        session.flush()
    session.commit()
    return wp, res


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# A. Advisory Reservation Preview Tests
# ---------------------------------------------------------------------------


def test_advisory_reservation_preview_matrix_and_zero_persistence(
    api_client: TestClient,
    db_session: Session,
    day12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day12_settings, email=f"pa-prev-{tag}@example.com", name="PA")
    cs = _seed_user(db_session, day12_settings, email=f"cs-prev-{tag}@example.com", name="CS")
    fe = _seed_user(db_session, day12_settings, email=f"fe-prev-{tag}@example.com", name="FE")
    qi = _seed_user(db_session, day12_settings, email=f"qi-prev-{tag}@example.com", name="QI")
    outsider = _seed_user(
        db_session, day12_settings, email=f"out-prev-{tag}@example.com", name="Out"
    )
    project = _seed_project(db_session, name=f"Preview {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"Other {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"PC1 {tag}", added_by=pa)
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
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Zone 1", geojson=POLY_ZONE_1)
    z2 = _seed_zone(db_session, project=project, creator=pa, name="Zone 2", geojson=POLY_ZONE_2)
    z_draft = _seed_zone(
        db_session, project=project, creator=pa, name="Draft Zone", status_value="DRAFT"
    )

    acts = _activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    restore = acts["ROAD_RESTORATION"]
    # (cut, cable) -> INCOMPATIBLE; (cut, cut) -> COMPATIBLE; (cut, restore) -> UNCONFIGURED!
    _set_rule(db_session, project=project, a1=cut, a2=cable, rule="INCOMPATIBLE", updater=pa)
    _set_rule(db_session, project=project, a1=cut, a2=cut, rule="COMPATIBLE", updater=pa)

    # Seed two overlapping CONFIRMED reservations on z1 and one CANCELLED reservation
    _, res_cut_1 = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs,
        title="Existing Cut 1",
        hour_offset=0,  # 09:00..13:00
    )
    _, res_cut_2 = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs,
        title="Existing Cut 2",
        hour_offset=2,  # 11:00..15:00
    )
    _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cable,
        creator=cs,
        title="Cancelled Cable",
        status_value="CANCELLED",
        reservation_status="CANCELLED",
        hour_offset=0,
    )

    wp_count_before = db_session.scalar(select(func.count(WorkPackage.id)))
    res_count_before = db_session.scalar(select(func.count(Reservation.id)))
    audit_count_before = db_session.scalar(select(func.count(AuditEvent.id)))

    # Unauthenticated & role authorization checks
    check_url = f"/api/v1/projects/{project.id}/reservations/check"
    assert (
        api_client.post(
            check_url,
            json={
                "work_zone_id": str(z1.id),
                "activity_type_id": str(cut.id),
                "planned_start_at": "2026-12-06T09:00:00Z",
                "planned_end_at": "2026-12-06T12:00:00Z",
            },
        ).status_code
        == 401
    )

    cs_h = _login_headers(api_client, email=cs.email)
    for forbidden_user in (pa, fe, qi, outsider):
        h = _login_headers(api_client, email=forbidden_user.email)
        assert (
            api_client.post(
                check_url,
                headers=h,
                json={
                    "work_zone_id": str(z1.id),
                    "activity_type_id": str(cut.id),
                    "planned_start_at": "2026-12-06T09:00:00Z",
                    "planned_end_at": "2026-12-06T12:00:00Z",
                },
            ).status_code
            == 403
        )

    # 1. Compatible overlapping preview -> CLEAR, CANCELLED reservation ignored
    r_clear_compat = api_client.post(
        check_url,
        headers=cs_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_clear_compat.status_code == 200
    assert r_clear_compat.json() == {
        "outcome": "CLEAR",
        "reason_code": None,
        "conflicts": [],
        "is_advisory": True,
    }

    # 2. Incompatible overlapping preview -> BLOCKED returning BOTH conflicting reservations
    assert res_cut_1 is not None and res_cut_2 is not None
    r_multi = api_client.post(
        check_url,
        headers=cs_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T11:30:00Z",
            "planned_end_at": "2026-12-06T12:30:00Z",
        },
    )
    assert r_multi.status_code == 200
    data_multi = r_multi.json()
    assert data_multi["outcome"] == "BLOCKED"
    assert data_multi["reason_code"] == "ACTIVITY_INCOMPATIBILITY"
    assert data_multi["is_advisory"] is True
    assert {c["reservation_id"] for c in data_multi["conflicts"]} == {
        str(res_cut_1.id),
        str(res_cut_2.id),
    }

    # 3. No temporal overlap (starts at 15:00 boundary) -> CLEAR
    r_no_time = api_client.post(
        check_url,
        headers=cs_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T15:00:00Z",
            "planned_end_at": "2026-12-06T17:00:00Z",
        },
    )
    assert r_no_time.status_code == 200 and r_no_time.json()["outcome"] == "CLEAR"

    # 4. No spatial intersection (Zone 2) -> CLEAR
    r_no_space = api_client.post(
        check_url,
        headers=cs_h,
        json={
            "work_zone_id": str(z2.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T10:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_no_space.status_code == 200 and r_no_space.json()["outcome"] == "CLEAR"

    # 5. Unconfigured rule fails closed -> ACTIVITY_RULE_UNCONFIGURED
    r_unconf = api_client.post(
        check_url,
        headers=cs_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(restore.id),
            "planned_start_at": "2026-12-06T10:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_unconf.status_code == 200
    assert r_unconf.json()["outcome"] == "BLOCKED"
    assert r_unconf.json()["reason_code"] == "ACTIVITY_RULE_UNCONFIGURED"

    # 6. Invalid inputs: DRAFT zone (409), unknown activity (404), start>=end / extra field (422)
    assert (
        api_client.post(
            check_url,
            headers=cs_h,
            json={
                "work_zone_id": str(z_draft.id),
                "activity_type_id": str(cut.id),
                "planned_start_at": "2026-12-06T10:00:00Z",
                "planned_end_at": "2026-12-06T12:00:00Z",
            },
        ).status_code
        == 409
    )
    assert (
        api_client.post(
            check_url,
            headers=cs_h,
            json={
                "work_zone_id": str(z1.id),
                "activity_type_id": str(uuid.uuid4()),
                "planned_start_at": "2026-12-06T10:00:00Z",
                "planned_end_at": "2026-12-06T12:00:00Z",
            },
        ).status_code
        == 404
    )
    assert (
        api_client.post(
            check_url,
            headers=cs_h,
            json={
                "work_zone_id": str(z1.id),
                "activity_type_id": str(cut.id),
                "planned_start_at": "2026-12-06T12:00:00Z",
                "planned_end_at": "2026-12-06T12:00:00Z",
            },
        ).status_code
        == 422
    )
    assert (
        api_client.post(
            check_url,
            headers=cs_h,
            json={
                "work_zone_id": str(z1.id),
                "activity_type_id": str(cut.id),
                "planned_start_at": "2026-12-06T10:00:00Z",
                "planned_end_at": "2026-12-06T12:00:00Z",
                "contractor_id": str(c1.id),
            },
        ).status_code
        == 422
    )

    # Zero persistent domain rows or audit events written by previews
    # (account for login audits: only check zero non-login audits + zero WPs + zero reservations)
    assert db_session.scalar(select(func.count(WorkPackage.id))) == wp_count_before
    assert db_session.scalar(select(func.count(Reservation.id))) == res_count_before
    non_auth_audits = db_session.scalar(
        select(func.count(AuditEvent.id)).where(
            AuditEvent.project_id == project.id,
        )
    )
    assert non_auth_audits == 0
    assert audit_count_before is not None


# ---------------------------------------------------------------------------
# B. Reservation Cancellation Tests
# ---------------------------------------------------------------------------


def test_reservation_cancellation_lifecycle_rbac_idempotency_and_rollback(
    api_client: TestClient,
    db_connection: Connection,
    db_session: Session,
    day12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day12_settings, email=f"pa-can-{tag}@example.com", name="PA")
    cs1 = _seed_user(db_session, day12_settings, email=f"cs1-can-{tag}@example.com", name="CS1")
    cs2 = _seed_user(db_session, day12_settings, email=f"cs2-can-{tag}@example.com", name="CS2")
    fe = _seed_user(db_session, day12_settings, email=f"fe-can-{tag}@example.com", name="FE")
    qi = _seed_user(db_session, day12_settings, email=f"qi-can-{tag}@example.com", name="QI")
    outsider = _seed_user(
        db_session, day12_settings, email=f"out-can-{tag}@example.com", name="Out"
    )

    project = _seed_project(db_session, name=f"Cancel {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherC {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"CC1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"CC2 {tag}", added_by=pa)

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
        user=fe,
        project=project,
        role_code=RoleCode.FIELD_ENGINEER,
        contractor=c1,
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Cancel Zone")
    z_other = _seed_zone(db_session, project=other_project, creator=outsider, name="Ext Zone")
    acts = _activities(db_session)
    cut = acts["ROAD_CUTTING"]
    cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
    _set_rule(db_session, project=project, a1=cut, a2=cable, rule="INCOMPATIBLE", updater=pa)

    wp1, res1 = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs1,
        title="Own Cancelable WP",
        status_value="READY_TO_START",
    )
    wp2, res2 = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs1,
        title="PA Cancelable WP",
        status_value="BLOCKED",
        hour_offset=6,
    )
    _, res_ext = _seed_wp_with_res(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_other,
        activity=cut,
        creator=outsider,
        title="External WP",
        status_value="READY_TO_START",
    )
    assert res1 is not None and res2 is not None and res_ext is not None

    pa_h = _login_headers(api_client, email=pa.email)
    cs1_h = _login_headers(api_client, email=cs1.email)
    cs2_h = _login_headers(api_client, email=cs2.email)
    fe_h = _login_headers(api_client, email=fe.email)
    qi_h = _login_headers(api_client, email=qi.email)

    # CS2 cannot cancel CS1's reservation; FE and QI cannot cancel -> 403
    r_cs2 = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
        headers=cs2_h,
        json={"reason": "Unauthorized attempt"},
    )
    assert r_cs2.status_code == 403
    assert r_cs2.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"
    for h in (fe_h, qi_h):
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
                headers=h,
                json={"reason": "Unauthorized attempt"},
            ).status_code
            == 403
        )

    # Blank / whitespace reason is rejected with 422
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
            headers=cs1_h,
            json={"reason": "   "},
        ).status_code
        == 422
    )

    # Cross-project reservation concealed with 404
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/reservations/{res_ext.id}/cancel",
            headers=pa_h,
            json={"reason": "Cross project"},
        ).status_code
        == 404
    )

    # Before cancelling res1, cable preview overlaps and blocks
    r_prev_blocked = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/check",
        headers=cs1_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_prev_blocked.json()["outcome"] == "BLOCKED"

    # CS1 cancels own reservation res1
    r_can1 = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
        headers={**cs1_h, "X-Request-ID": f"can-{tag}"},
        json={"reason": "Schedule revised by crew"},
    )
    assert r_can1.status_code == 200
    assert r_can1.json() == {
        "reservation_id": str(res1.id),
        "reservation_status": "CANCELLED",
        "work_package_id": str(wp1.id),
        "work_package_status": "CANCELLED",
        "mutation_status": "CANCELLED",
        "cancellation_reason": "Schedule revised by crew",
    }

    # Cross-contractor CS2 attempting to cancel CS1's ALREADY_CANCELLED reservation
    # still receives 403 (no status probing)
    r_cs2_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
        headers=cs2_h,
        json={"reason": "Probe cancelled status"},
    )
    assert r_cs2_repeat.status_code == 403
    assert r_cs2_repeat.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"

    # Repeated cancellation returns ALREADY_CANCELLED without duplicate audit
    r_can1_repeat = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res1.id}/cancel",
        headers=cs1_h,
        json={"reason": "Repeat click"},
    )
    assert r_can1_repeat.status_code == 200
    assert r_can1_repeat.json()["mutation_status"] == "ALREADY_CANCELLED"
    can_audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(res1.id),
                AuditEvent.action == "RESERVATION_CANCELLED",
            )
        )
    )
    assert len(can_audits) == 1

    # Cancelled res1 no longer blocks subsequent conflict preview!
    r_prev_after = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/check",
        headers=cs1_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cable.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_prev_after.json()["outcome"] == "CLEAR"

    # Execution/inspection/accepted packages reject cancellation -> 409
    for idx, locked_status in enumerate(
        ("IN_PROGRESS", "EVIDENCE_PENDING", "UNDER_INSPECTION", "REWORK_REQUIRED", "ACCEPTED")
    ):
        _, res_locked = _seed_wp_with_res(
            db_session,
            project=project,
            contractor=c1,
            zone=z1,
            activity=cut,
            creator=cs1,
            title=f"Locked {locked_status}",
            status_value=locked_status,
            hour_offset=12 + idx * 5,
        )
        assert res_locked is not None
        r_lock = api_client.post(
            f"/api/v1/projects/{project.id}/reservations/{res_locked.id}/cancel",
            headers=pa_h,
            json={"reason": "Attempt cancel started work"},
        )
        assert r_lock.status_code == 409
        assert r_lock.json()["error"]["code"] == "RESERVATION_CANCELLATION_NOT_ALLOWED"
        if locked_status == "IN_PROGRESS":
            r_cs2_inprog = api_client.post(
                f"/api/v1/projects/{project.id}/reservations/{res_locked.id}/cancel",
                headers=cs2_h,
                json={"reason": "Probe in-progress reservation"},
            )
            assert r_cs2_inprog.status_code == 403
            assert r_cs2_inprog.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"

    # Atomic audit failure rollback preserves both CONFIRMED reservation & BLOCKED work package
    class _FailingAudit:
        def create_event(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Audit failure during cancel")

    pa_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=pa,
        project_id=project.id,
        required_permission=Permission.PROJECT_MANAGE,
    )
    sp = db_connection.begin_nested()
    with pytest.raises(RuntimeError, match="Audit failure during cancel"):
        WorkRequestService(audit_repo=_FailingAudit()).cancel_reservation(  # type: ignore[arg-type]
            db_session,
            auth=pa_auth,
            reservation_id=res2.id,
            payload=ReservationCancelRequest(reason="Should rollback"),
        )
    sp.rollback()
    db_session.expire_all()
    assert db_session.get(Reservation, res2.id).status == "CONFIRMED"  # type: ignore[union-attr]
    assert db_session.get(WorkPackage, wp2.id).status == "BLOCKED"  # type: ignore[union-attr]

    # PA cancels res2 cleanly, then ARCHIVED project rejects further cancellation
    r_pa_can = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res2.id}/cancel",
        headers=pa_h,
        json={"reason": "Admin rescheduled"},
    )
    assert r_pa_can.status_code == 200 and r_pa_can.json()["mutation_status"] == "CANCELLED"

    _, res_arch = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=cs1,
        title="Archived WP",
        status_value="READY_TO_START",
        hour_offset=40,
    )
    assert res_arch is not None
    project.status = "ARCHIVED"
    db_session.commit()
    r_arch_cancel = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/{res_arch.id}/cancel",
        headers=pa_h,
        json={"reason": "After archive"},
    )
    assert r_arch_cancel.status_code == 409
    assert r_arch_cancel.json()["error"]["code"] == "PROJECT_ARCHIVED"

    r_arch_preview = api_client.post(
        f"/api/v1/projects/{project.id}/reservations/check",
        headers=cs1_h,
        json={
            "work_zone_id": str(z1.id),
            "activity_type_id": str(cut.id),
            "planned_start_at": "2026-12-06T09:00:00Z",
            "planned_end_at": "2026-12-06T12:00:00Z",
        },
    )
    assert r_arch_preview.status_code == 409
    assert r_arch_preview.json()["error"]["code"] == "PROJECT_ARCHIVED"


def test_concurrent_cancellation_and_work_request_submission_serialize_cleanly(
    day12_settings: Settings,
) -> None:
    """Concurrent cancel(cut) and submit(cable incompatible) serialize cleanly under 2001->2002."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_id: uuid.UUID | None = None

    try:
        with SessionLocal() as s:
            cs = _seed_user(s, day12_settings, email=f"cs-race-{tag}@example.com", name="CS Race")
            created_user_id = cs.id
            project = _seed_project(s, name=f"Cancel Race {tag}", creator=cs)
            created_project_id = project.id
            contractor = _seed_contractor(s, project=project, name=f"RC {tag}", added_by=cs)
            created_contractor_id = contractor.id
            _assign_role(
                s,
                user=cs,
                project=project,
                role_code=RoleCode.CONTRACTOR_SUPERVISOR,
                contractor=contractor,
            )
            zone = _seed_zone(s, project=project, creator=cs, name="Race Zone")
            acts = _activities(s)
            cut = acts["ROAD_CUTTING"]
            cable = acts["UNDERGROUND_CABLE_INSTALLATION"]
            _set_rule(s, project=project, a1=cut, a2=cable, rule="INCOMPATIBLE", updater=cs)
            wp, res = _seed_wp_with_res(
                s,
                project=project,
                contractor=contractor,
                zone=zone,
                activity=cut,
                creator=cs,
                title="Original Cut",
                status_value="READY_TO_START",
            )
            assert res is not None
            res_id, zone_id, cable_id = res.id, zone.id, cable.id

        barrier = threading.Barrier(2)

        def _do_cancel() -> str:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s1:
                actor = s1.get(User, created_user_id)
                assert actor is not None
                auth = authz.resolve_project_context(
                    s1,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.RESERVATION_MANAGE,
                )
                barrier.wait(timeout=5)
                out = svc.cancel_reservation(
                    s1,
                    auth=auth,
                    reservation_id=res_id,
                    payload=ReservationCancelRequest(reason="Concurrent release"),
                )
                return out.mutation_status

        def _do_submit() -> str:
            svc = WorkRequestService()
            authz = AuthorizationService()
            with SessionLocal() as s2:
                actor = s2.get(User, created_user_id)
                assert actor is not None
                auth = authz.resolve_project_context(
                    s2,
                    user=actor,
                    project_id=created_project_id,  # type: ignore[arg-type]
                    required_permission=Permission.WORK_PACKAGE_MANAGE,
                )
                barrier.wait(timeout=5)
                out = svc.submit_work_request(
                    s2,
                    auth=auth,
                    payload=WorkPackageCreateRequest(
                        work_zone_id=zone_id,
                        activity_type_id=cable_id,
                        title="New Cable Slot",
                        planned_start_at=datetime(2026, 12, 6, 9, 0, tzinfo=UTC),
                        planned_end_at=datetime(2026, 12, 6, 13, 0, tzinfo=UTC),
                    ),
                )
                return out.conflict_check.outcome

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_do_cancel)
            f2 = pool.submit(_do_submit)
            assert f1.result(timeout=15) == "CANCELLED"
            outcome = f2.result(timeout=15)
            # Depending on lock winner order, submit saw either active conflict (BLOCKED)
            # or post-cancel clear slot (CLEAR) — both outcomes strictly consistent with DB!
            assert outcome in {"CLEAR", "BLOCKED"}

        with SessionLocal() as verify_s:
            orig_res = verify_s.get(Reservation, res_id)
            assert orig_res is not None and orig_res.status == "CANCELLED"
    finally:
        with SessionLocal() as cleanup_s:
            if created_project_id is not None:
                cleanup_s.execute(
                    delete(ActivityCompatibility).where(
                        ActivityCompatibility.project_id == created_project_id
                    )
                )
                cleanup_s.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup_s.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup_s.execute(
                    delete(WorkZone).where(WorkZone.project_id == created_project_id)
                )
                cleanup_s.info["allow_test_audit_cleanup"] = True
                cleanup_s.execute(text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'"))
                cleanup_s.execute(
                    delete(AuditEvent).where(AuditEvent.project_id == created_project_id)
                )
                cleanup_s.execute(
                    delete(UserProjectRole).where(
                        UserProjectRole.project_id == created_project_id
                    )
                )
                cleanup_s.execute(
                    delete(ProjectContractor).where(
                        ProjectContractor.project_id == created_project_id
                    )
                )
                cleanup_s.execute(delete(Project).where(Project.id == created_project_id))
            if created_contractor_id is not None:
                cleanup_s.execute(delete(Contractor).where(Contractor.id == created_contractor_id))
            if created_user_id is not None:
                cleanup_s.execute(delete(User).where(User.id == created_user_id))
            cleanup_s.commit()
        engine.dispose()


# ---------------------------------------------------------------------------
# C & D. Read-Only Readiness Inspection & Dependency Impact Graph Tests
# ---------------------------------------------------------------------------


def test_read_only_readiness_endpoint_and_mismatch_exposure(
    api_client: TestClient,
    db_session: Session,
    day12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day12_settings, email=f"pa-rdy-{tag}@example.com", name="PA")
    outsider = _seed_user(
        db_session, day12_settings, email=f"out-rdy-{tag}@example.com", name="Out"
    )
    project = _seed_project(db_session, name=f"Readiness {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherR {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"RC {tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    z1 = _seed_zone(db_session, project=project, creator=pa, name="R Zone")
    z_ext = _seed_zone(db_session, project=other_project, creator=outsider, name="Ext Zone")
    cut = _activities(db_session)["ROAD_CUTTING"]

    wp_acc, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Acc Pred",
        status_value="ACCEPTED",
    )
    wp_pend, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Pend Pred",
        status_value="IN_PROGRESS",
        hour_offset=1,
    )
    wp_free, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Free WP",
        status_value="READY_TO_START",
        hour_offset=2,
    )
    wp_blocked, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Blocked WP",
        status_value="BLOCKED",
        hour_offset=3,
    )
    wp_no_res, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="No Res WP",
        status_value="REQUESTED",
        reservation_status=None,
        hour_offset=4,
    )
    # Persisted status disagrees with calculated readiness (RESERVED without CONFIRMED reservation)
    wp_mismatch, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Mismatch WP",
        status_value="RESERVED",
        reservation_status=None,
        hour_offset=5,
    )
    wp_ext, _ = _seed_wp_with_res(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_ext,
        activity=cut,
        creator=outsider,
        title="Ext WP",
        status_value="READY_TO_START",
    )

    db_session.add_all(
        [
            TaskDependency(
                predecessor_work_package_id=wp_acc.id,
                successor_work_package_id=wp_blocked.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
            TaskDependency(
                predecessor_work_package_id=wp_pend.id,
                successor_work_package_id=wp_blocked.id,
                is_mandatory=True,
                created_by=pa.id,
            ),
        ]
    )
    db_session.commit()

    pa_h = _login_headers(api_client, email=pa.email)
    audits_before = db_session.scalar(
        select(func.count(AuditEvent.id)).where(AuditEvent.project_id == project.id)
    )

    r_free = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_free.id}/readiness", headers=pa_h
    )
    assert r_free.status_code == 200
    assert r_free.json()["is_ready"] is True
    assert r_free.json()["reservation_status"] == "CONFIRMED"
    assert r_free.json()["is_status_consistent"] is True

    r_blocked = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_blocked.id}/readiness", headers=pa_h
    )
    assert r_blocked.status_code == 200
    b_json = r_blocked.json()
    assert b_json["work_package_status"] == "BLOCKED"
    assert b_json["predecessor_count"] == 2
    assert b_json["accepted_predecessor_count"] == 1
    assert [item["work_package_id"] for item in b_json["blocking_predecessors"]] == [
        str(wp_pend.id)
    ]

    r_no_res = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_no_res.id}/readiness", headers=pa_h
    )
    assert r_no_res.status_code == 200
    assert r_no_res.json()["has_confirmed_reservation"] is False
    assert r_no_res.json()["reservation_status"] is None
    assert r_no_res.json()["is_ready"] is False

    # Persisted mismatch exposed cleanly WITHOUT silently mutating DB status!
    r_mis = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_mismatch.id}/readiness", headers=pa_h
    )
    assert r_mis.status_code == 200
    m_json = r_mis.json()
    assert m_json["work_package_status"] == "RESERVED"
    assert m_json["calculated_status"] == "REQUESTED"
    assert m_json["is_status_consistent"] is False
    assert m_json["inconsistency_reason"] is not None
    assert db_session.get(WorkPackage, wp_mismatch.id).status == "RESERVED"  # type: ignore[union-attr]

    # Cross-project 404 concealment and zero read-only audit writes
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ext.id}/readiness", headers=pa_h
        ).status_code
        == 404
    )
    assert (
        db_session.scalar(
            select(func.count(AuditEvent.id)).where(AuditEvent.project_id == project.id)
        )
        == audits_before
    )


def test_dependency_impact_graph_diamond_isolation_determinism_and_scope(
    api_client: TestClient,
    db_session: Session,
    day12_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day12_settings, email=f"pa-ig-{tag}@example.com", name="PA")
    qi = _seed_user(db_session, day12_settings, email=f"qi-ig-{tag}@example.com", name="QI")
    cs1 = _seed_user(db_session, day12_settings, email=f"cs1-ig-{tag}@example.com", name="CS1")
    fe1 = _seed_user(db_session, day12_settings, email=f"fe1-ig-{tag}@example.com", name="FE1")
    outsider = _seed_user(db_session, day12_settings, email=f"out-ig-{tag}@example.com", name="Out")

    project = _seed_project(db_session, name=f"Graph {tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherG {tag}", creator=outsider)
    c1 = _seed_contractor(db_session, project=project, name=f"GC1 {tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"GC2 {tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session,
        user=cs1,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=outsider, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    z1 = _seed_zone(db_session, project=project, creator=pa, name="G Zone")
    cut = _activities(db_session)["ROAD_CUTTING"]

    # Isolated node
    wp_solo, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Solo Node",
        hour_offset=0,
    )
    # Multi-path diamond (all C1 except downstream C2 descendant leaf F):
    # A -> B -> Root, A -> C -> Root, Root -> D -> F (c2), Root -> E -> F (c2)
    wp_a, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="A",
        status_value="ACCEPTED",
        assigned_engineer=fe1,
        hour_offset=1,
    )
    wp_b, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="B",
        status_value="ACCEPTED",
        hour_offset=2,
    )
    wp_c, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="C",
        status_value="READY_TO_START",
        hour_offset=3,
    )
    wp_root, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="Root",
        status_value="BLOCKED",
        assigned_engineer=fe1,
        hour_offset=4,
    )
    wp_d, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="D",
        status_value="BLOCKED",
        hour_offset=5,
    )
    wp_e, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="E",
        status_value="BLOCKED",
        hour_offset=6,
    )
    wp_f_c2, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c2,
        zone=z1,
        activity=cut,
        creator=pa,
        title="F Other Contractor",
        status_value="BLOCKED",
        hour_offset=7,
    )

    # Also separate single-contractor chain CS_1 -> CS_2 (all owned by c1 & assigned to fe1!)
    wp_cs_1, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="CS1",
        status_value="ACCEPTED",
        assigned_engineer=fe1,
        hour_offset=8,
    )
    wp_cs_2, _ = _seed_wp_with_res(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=cut,
        creator=pa,
        title="CS2",
        status_value="READY_TO_START",
        assigned_engineer=fe1,
        hour_offset=9,
    )
    z_other = _seed_zone(db_session, project=other_project, creator=outsider, name="Other G Zone")
    wp_other_ext, _ = _seed_wp_with_res(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_other,
        activity=cut,
        creator=outsider,
        title="Other Ext WP",
        status_value="READY_TO_START",
        hour_offset=1,
    )

    # Deep >100 hop linear chain (105 nodes) to verify recursive CTE handles deep DAGs cleanly
    deep_chain: list[WorkPackage] = []
    base_dt = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)
    for idx in range(105):
        wp_node = WorkPackage(
            project_id=project.id,
            contractor_id=c1.id,
            work_zone_id=z1.id,
            activity_type_id=cut.id,
            title=f"DeepNode-{idx:03d}",
            status="ACCEPTED" if idx < 104 else "READY_TO_START",
            planned_start_at=base_dt,
            planned_end_at=base_dt + timedelta(hours=2),
            created_by=pa.id,
        )
        db_session.add(wp_node)
        deep_chain.append(wp_node)
    db_session.flush()
    for idx in range(104):
        db_session.add(
            TaskDependency(
                predecessor_work_package_id=deep_chain[idx].id,
                successor_work_package_id=deep_chain[idx + 1].id,
                is_mandatory=True,
                created_by=pa.id,
            )
        )

    for pred, succ in (
        (wp_a, wp_b),
        (wp_a, wp_c),
        (wp_b, wp_root),
        (wp_c, wp_root),
        (wp_root, wp_d),
        (wp_root, wp_e),
        (wp_d, wp_f_c2),
        (wp_e, wp_f_c2),
        (wp_cs_1, wp_cs_2),
    ):
        db_session.add(
            TaskDependency(
                predecessor_work_package_id=pred.id,
                successor_work_package_id=succ.id,
                is_mandatory=True,
                created_by=pa.id,
            )
        )
    db_session.commit()

    pa_h = _login_headers(api_client, email=pa.email)
    qi_h = _login_headers(api_client, email=qi.email)
    cs1_h = _login_headers(api_client, email=cs1.email)
    fe1_h = _login_headers(api_client, email=fe1.email)

    audits_before = db_session.scalar(
        select(func.count(AuditEvent.id)).where(AuditEvent.project_id == project.id)
    )

    # 1. Isolated single-node graph
    r_solo = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_solo.id}/impact-graph", headers=pa_h
    )
    assert r_solo.status_code == 200
    assert r_solo.json()["summary"] == {"ancestor_count": 0, "descendant_count": 0}
    assert len(r_solo.json()["nodes"]) == 1 and r_solo.json()["edges"] == []

    # Cross-project root work package concealed with 404
    r_ext = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_other_ext.id}/impact-graph", headers=pa_h
    )
    assert r_ext.status_code == 404
    assert r_ext.json()["error"]["code"] == "WORK_PACKAGE_NOT_FOUND"

    # 2. Multi-path diamond graph: zero duplicate nodes, deterministic order, PA & QI succeed
    r_diamond_pa = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_root.id}/impact-graph", headers=pa_h
    )
    r_diamond_qi = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_root.id}/impact-graph", headers=qi_h
    )
    assert r_diamond_pa.status_code == 200 and r_diamond_qi.status_code == 200
    g_json = r_diamond_pa.json()
    assert g_json == r_diamond_qi.json()
    assert g_json["summary"] == {"ancestor_count": 3, "descendant_count": 3}
    node_ids = [n["work_package_id"] for n in g_json["nodes"]]
    assert len(node_ids) == len(set(node_ids)) == 7
    assert len(g_json["edges"]) == 8

    # 3. Contractor & engineer scope protection + deep (>100 hop) traversal:
    # CS1 and FE1 succeed cleanly on fully authorised graph (CS1 -> CS2 assigned to fe1)
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp_cs_2.id}/impact-graph", headers=cs1_h
        ).status_code
        == 200
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{project.id}/work-packages/{wp_cs_2.id}/impact-graph", headers=fe1_h
        ).status_code
        == 200
    )
    # CS1 and FE1 receive 403 on diamond because graph crosses into C2 / unassigned nodes
    r_cs1_denied = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_root.id}/impact-graph", headers=cs1_h
    )
    assert r_cs1_denied.status_code == 403
    assert r_cs1_denied.json()["error"]["code"] == "CONTRACTOR_SCOPE_DENIED"

    r_fe1_denied = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_root.id}/impact-graph", headers=fe1_h
    )
    assert r_fe1_denied.status_code == 403
    assert r_fe1_denied.json()["error"]["code"] in (
        "ENGINEER_ASSIGNMENT_REQUIRED",
        "CONTRACTOR_SCOPE_DENIED",
    )

    # Deep 105-node chain returns all 105 nodes without artificial depth cutoff
    r_deep = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{deep_chain[-1].id}/impact-graph",
        headers=pa_h,
    )
    assert r_deep.status_code == 200
    assert r_deep.json()["summary"] == {"ancestor_count": 104, "descendant_count": 0}
    assert len(r_deep.json()["nodes"]) == 105
    assert len(r_deep.json()["edges"]) == 104

    assert (
        db_session.scalar(
            select(func.count(AuditEvent.id)).where(AuditEvent.project_id == project.id)
        )
        == audits_before
    )
