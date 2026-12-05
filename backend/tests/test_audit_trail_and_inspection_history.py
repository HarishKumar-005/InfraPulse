"""Day 18 tests for AuditEvent immutability, sanitization, retrieval, and timeline."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import Connection, create_engine, delete, func, select, text, update
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_app_settings, get_db_session, get_evidence_storage
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import create_access_token, hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
from app.models.audit_event import AuditEvent, AuditEventImmutableError
from app.models.contractor import Contractor
from app.models.evidence import Evidence
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.audit_repository import AuditRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.storage.seaweedfs_s3 import EvidenceObjectStorage
from tests.db_cleanup import assert_isolated_test_database, resolve_test_db_name

POLY_1 = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


class _MemStorage(EvidenceObjectStorage):
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def ensure_bucket_exists(self) -> None:
        return None

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        self.objects[object_key] = bytes(data)

    def get_object(self, *, object_key: str) -> bytes:
        from app.storage.seaweedfs_s3 import StorageObjectNotFoundError

        if object_key not in self.objects:
            raise StorageObjectNotFoundError("Missing")
        return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        self.objects.pop(object_key, None)


def _make_jpeg_bytes(color: tuple[int, int, int] = (49, 90, 115)) -> bytes:
    img = Image.new("RGB", (64, 64), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


@pytest.fixture(scope="module")
def day18_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day18-audit-and-inspection-history-secret-key",
        ACCESS_TOKEN_EXPIRE_MINUTES=60,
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
    db_session: Session, day18_settings: Settings, mem_storage: _MemStorage
) -> Generator[TestClient]:
    app = create_app(day18_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_app_settings] = lambda: day18_settings
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
    with TestClient(app) as client:
        yield client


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


def _auth_header(settings: Settings, user: User, *, version_override: int | None = None) -> dict:
    tok, _ = create_access_token(
        user_id=user.id,
        token_version=version_override if version_override is not None else user.token_version,
        settings=settings,
    )
    return {"Authorization": f"Bearer {tok}"}


# ---------------------------------------------------------------------------
# 1. Audit Immutability (ORM + Bulk + Direct SQL Trigger) & Validation
# ---------------------------------------------------------------------------


def test_audit_immutability_orm_bulk_sql_and_sanitization(
    db_session: Session,
    day18_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day18_settings, email=f"pa-imm-{tag}@ex.com", name="PA Immut")
    proj = Project(
        name=f"Immut-{tag}", description="Audit immutability", status="ACTIVE", created_by=pa.id
    )
    db_session.add(proj)
    db_session.flush()

    repo = AuditRepository()
    ev = repo.create_event(
        db_session,
        project_id=proj.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
        action="PROJECT_UPDATED",
        entity_type="project",
        entity_id=str(proj.id),
        details={"previous_status": "ACTIVE", "new_status": "ACTIVE"},
    )
    db_session.commit()

    # Validate write rejects sensitive keys, raw bytes, blanks, and Bearer tokens
    for bad_details in (
        {"object_key": "projects/1/original.jpg"},
        {"password_hash": "argon2id$xyz"},
        {"presigned_url": "https://s3.local/bucket?X-Amz-Signature=abc"},
        {"raw_bytes": b"\xff\xd8\xff"},
        {"note": "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIn0.sig"},
    ):
        with pytest.raises(ValueError):
            repo.create_event(
                db_session,
                project_id=proj.id,
                action="PROJECT_UPDATED",
                entity_type="project",
                details=bad_details,  # type: ignore[arg-type]
            )
    with pytest.raises(ValueError):
        repo.create_event(db_session, project_id=proj.id, action="  ", entity_type="project")
    with pytest.raises(ValueError):
        repo.create_event(db_session, project_id=proj.id, action="X", entity_type="  ")

    # 1a. ORM before_update hook rejects attribute mutation
    ev.action = "TAMPERED_ACTION"
    with pytest.raises(AuditEventImmutableError):
        db_session.flush()
    db_session.rollback()

    # 1b. ORM before_delete hook rejects session.delete
    reloaded = db_session.get(AuditEvent, ev.id)
    assert reloaded is not None
    db_session.delete(reloaded)
    with pytest.raises(AuditEventImmutableError):
        db_session.flush()
    db_session.rollback()

    # 1c. Bulk SQLAlchemy update/delete blocked by do_orm_execute (even with legacy session key)
    with pytest.raises(AuditEventImmutableError):
        db_session.execute(
            update(AuditEvent).where(AuditEvent.id == ev.id).values(action="BULK_TAMPER")
        )
    db_session.info["allow_test_audit_cleanup"] = True
    try:
        with pytest.raises(AuditEventImmutableError):
            db_session.execute(delete(AuditEvent).where(AuditEvent.id == ev.id))
    finally:
        db_session.info.pop("allow_test_audit_cleanup", None)

    # 1d. Direct SQL UPDATE, DELETE, TRUNCATE blocked by PostgreSQL privileges/triggers
    for sql_stmt, params in (
        ("UPDATE audit_events SET action = 'RAW_TAMPER' WHERE id = :id", {"id": ev.id}),
        ("DELETE FROM audit_events WHERE id = :id", {"id": ev.id}),
        ("TRUNCATE TABLE audit_events", {}),
    ):
        with pytest.raises(ProgrammingError) as exc_info:
            db_session.execute(text(sql_stmt), params)
        assert getattr(exc_info.value.orig, "sqlstate", None) == "42501"
        db_session.rollback()

    still_there = db_session.get(AuditEvent, ev.id)
    assert still_there is not None
    assert still_there.action == "PROJECT_UPDATED"
    assert still_there.occurred_at.tzinfo is not None


# ---------------------------------------------------------------------------
# 2. Audit Trail API RBAC, Sanitization, Filtering, Date & Pagination Stability
# ---------------------------------------------------------------------------


def test_audit_trail_api_rbac_sanitization_filters_and_pagination(
    api_client: TestClient,
    db_session: Session,
    day18_settings: Settings,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day18_settings, email=f"pa-aud-{tag}@ex.com", name="PA Audit")
    qi = _seed_user(db_session, day18_settings, email=f"qi-aud-{tag}@ex.com", name="QI Audit")
    cs = _seed_user(db_session, day18_settings, email=f"cs-aud-{tag}@ex.com", name="CS Audit")
    fe = _seed_user(db_session, day18_settings, email=f"fe-aud-{tag}@ex.com", name="FE Audit")
    outsider = _seed_user(
        db_session, day18_settings, email=f"out-aud-{tag}@ex.com", name="Outsider"
    )
    inactive_user = _seed_user(
        db_session, day18_settings, email=f"dead-aud-{tag}@ex.com", name="Dead", is_active=False
    )

    proj = Project(name=f"AuditProj-{tag}", status="ACTIVE", created_by=pa.id)
    other_proj = Project(name=f"AuditOther-{tag}", status="ACTIVE", created_by=pa.id)
    ctr = Contractor(name=f"AuditCtr-{tag}", status="ACTIVE")
    db_session.add_all([proj, other_proj, ctr])
    db_session.flush()
    db_session.add(
        ProjectContractor(
            project_id=proj.id, contractor_id=ctr.id, is_active=True, added_by_user_id=pa.id
        )
    )
    _assign_role(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=ctr
    )
    _assign_role(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(db_session, user=inactive_user, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        db_session, user=pa, project=other_proj, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )

    zone_geo = WorkZoneRepository().validate_and_normalize_geometry(db_session, geojson_dict=POLY_1)
    z1 = WorkZone(
        project_id=proj.id,
        name="Audit Zone",
        status="ACTIVE",
        geometry=zone_geo.wkb_element,
        created_by=pa.id,
    )
    db_session.add(z1)
    restore = db_session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
    assert restore is not None
    db_session.flush()

    base_t = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    wp1 = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-A1-{tag}",
        status="ACCEPTED",
        planned_start_at=base_t + timedelta(days=1),
        planned_end_at=base_t + timedelta(days=2),
        created_by=cs.id,
    )
    wp2 = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-A2-{tag}",
        status="READY_TO_START",
        planned_start_at=base_t + timedelta(days=3),
        planned_end_at=base_t + timedelta(days=4),
        created_by=cs.id,
    )
    db_session.add_all([wp1, wp2])
    db_session.flush()

    sub1_id = uuid.uuid4()
    dec1_id = uuid.uuid4()
    same_ts = base_t + timedelta(hours=2)

    # Seed events: including legacy object_key/secret on historical row, nullable system event,
    # equal-timestamp events (deterministic id tie-breaker), and external project row.
    e_system = AuditEvent(
        project_id=proj.id,
        actor_user_id=None,
        actor_role_code=None,
        action="PROJECT_UPDATED",
        entity_type="project",
        entity_id=str(proj.id),
        occurred_at=base_t,
        request_id="req-sys-0",
        details_json={"previous_status": "ACTIVE", "new_status": "ACTIVE"},
    )
    e_legacy_ev = AuditEvent(
        project_id=proj.id,
        actor_user_id=fe.id,
        actor_role_code=RoleCode.FIELD_ENGINEER.value,
        action="EVIDENCE_UPLOADED",
        entity_type="evidence",
        entity_id=str(uuid.uuid4()),
        occurred_at=base_t + timedelta(hours=1),
        request_id="req-up-1",
        details_json={
            "work_package_id": str(wp1.id),
            "submission_id": str(sub1_id),
            "object_key": "projects/legacy/secret/original.jpg",
            "password": "should-never-appear",
            "token": "Bearer secret-jwt-token",
            "requirement_code": "BEFORE_RESTORATION",
            "size_bytes": 1024,
        },
    )
    e_tie_1 = AuditEvent(
        project_id=proj.id,
        actor_user_id=qi.id,
        actor_role_code=RoleCode.QUALITY_INSPECTOR.value,
        action="HUMAN_INSPECTION_REWORK_REQUIRED",
        entity_type="work_package",
        entity_id=str(wp1.id),
        occurred_at=same_ts,
        request_id="req-dec-tie1",
        details_json={
            "work_package_id": str(wp1.id),
            "submission_id": str(sub1_id),
            "human_decision_id": str(dec1_id),
            "submission_number": 1,
            "previous_status": "UNDER_INSPECTION",
            "new_status": "REWORK_REQUIRED",
            "rework_reasons": ["Edge compaction uneven"],
        },
    )
    e_tie_2 = AuditEvent(
        project_id=proj.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
        action="WORK_PACKAGE_READY_TO_START",
        entity_type="work_package",
        entity_id=str(wp2.id),
        occurred_at=same_ts,
        request_id="req-wp2-tie2",
        details_json={
            "work_package_id": str(wp2.id),
            "previous_status": "BLOCKED",
            "new_status": "READY_TO_START",
        },
    )
    e_latest = AuditEvent(
        project_id=proj.id,
        actor_user_id=fe.id,
        actor_role_code=RoleCode.FIELD_ENGINEER.value,
        action="WORK_PACKAGE_REOPENED_FOR_REWORK",
        entity_type="work_package",
        entity_id=str(wp1.id),
        occurred_at=base_t + timedelta(hours=3),
        request_id="req-reopen-last",
        details_json={
            "work_package_id": str(wp1.id),
            "previous_submission_id": str(sub1_id),
            "new_submission_id": str(uuid.uuid4()),
            "previous_submission_number": 1,
            "new_submission_number": 2,
            "previous_status": "REWORK_REQUIRED",
            "new_status": "EVIDENCE_PENDING",
            "engineer_note": "Resurfacing edge",
        },
    )
    e_other_proj = AuditEvent(
        project_id=other_proj.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
        action="PROJECT_CREATED",
        entity_type="project",
        entity_id=str(other_proj.id),
        occurred_at=base_t + timedelta(hours=4),
        details_json={"secret_leak_check": "isolated"},
    )
    db_session.add_all([e_system, e_legacy_ev, e_tie_1, e_tie_2, e_latest, e_other_proj])
    db_session.commit()

    url = f"/api/v1/projects/{proj.id}/audit-events"
    # Authz negative guards
    assert api_client.get(url).status_code == 401
    assert (
        api_client.get(url, headers=_auth_header(day18_settings, inactive_user)).status_code == 401
    )
    assert (
        api_client.get(
            url, headers=_auth_header(day18_settings, pa, version_override=pa.token_version + 1)
        ).status_code
        == 401
    )
    for forbidden in (cs, fe, outsider):
        assert (
            api_client.get(url, headers=_auth_header(day18_settings, forbidden)).status_code == 403
        )

    pa_h = _auth_header(day18_settings, pa)
    qi_h = _auth_header(day18_settings, qi)

    # Invalid filter params & invalid date range -> 422
    assert (
        api_client.get(
            url,
            headers=pa_h,
            params={
                "start_date": "2026-12-05T00:00:00Z",
                "end_date": "2026-12-01T00:00:00Z",
            },
        ).status_code
        == 422
    )
    assert (
        api_client.get(url, headers=pa_h, params={"work_package_id": "not-a-uuid"}).status_code
        == 422
    )
    # Naive datetimes without timezone offset / trailing Z must reject at boundary (422)
    assert (
        api_client.get(
            url,
            headers=pa_h,
            params={"start_date": "2026-12-01T00:00:00"},
        ).status_code
        == 422
    )

    # Authorized reads for PA and QI + metadata sanitization (NO object_key / password / token)
    r_all = api_client.get(url, headers=qi_h)
    assert r_all.status_code == 200
    body_all = r_all.json()
    assert body_all["total"] == 5
    assert "PROJECT_CREATED" not in body_all["available_actions"]
    assert all(item["project_id"] == str(proj.id) for item in body_all["items"])
    legacy_out = next(item for item in body_all["items"] if item["id"] == str(e_legacy_ev.id))
    assert "object_key" not in legacy_out["details"]
    assert "password" not in legacy_out["details"]
    assert "token" not in legacy_out["details"]
    assert legacy_out["details"]["size_bytes"] == 1024
    assert legacy_out["submission_id"] == str(sub1_id)

    # Nullable actor event renders cleanly without failing serialization
    sys_out = next(item for item in body_all["items"] if item["id"] == str(e_system.id))
    assert sys_out["actor_user_id"] is None
    assert sys_out["actor_display_name"] is None

    # Deterministic tie-breaking pagination (limit=2 across all 5 events -> zero duplicates/skips)
    expected_ids = [
        str(row.id)
        for row in sorted(
            [e_system, e_legacy_ev, e_tie_1, e_tie_2, e_latest],
            key=lambda x: (x.occurred_at, x.id),
            reverse=True,
        )
    ]
    p1 = api_client.get(url, headers=pa_h, params={"limit": 2, "offset": 0}).json()
    p2 = api_client.get(url, headers=pa_h, params={"limit": 2, "offset": 2}).json()
    p3 = api_client.get(url, headers=pa_h, params={"limit": 2, "offset": 4}).json()
    paged_ids = [i["id"] for i in p1["items"] + p2["items"] + p3["items"]]
    assert paged_ids == expected_ids

    # Filter checks: action, work_package_id, actor_id, submission_id, date range, empty
    r_wp1 = api_client.get(url, headers=pa_h, params={"work_package_id": str(wp1.id)}).json()
    assert r_wp1["total"] == 3
    r_sub1 = api_client.get(url, headers=pa_h, params={"submission_id": str(sub1_id)}).json()
    assert r_sub1["total"] == 3
    r_actor = api_client.get(url, headers=pa_h, params={"actor_id": str(qi.id)}).json()
    assert [i["id"] for i in r_actor["items"]] == [str(e_tie_1.id)]
    r_act = api_client.get(
        url, headers=pa_h, params={"action": "WORK_PACKAGE_REOPENED_FOR_REWORK"}
    ).json()
    assert [i["id"] for i in r_act["items"]] == [str(e_latest.id)]
    assert r_act["items"][0]["reason"] == "Resurfacing edge"
    r_dates = api_client.get(
        url,
        headers=pa_h,
        params={
            "start_date": (same_ts).isoformat(),
            "end_date": (base_t + timedelta(hours=3)).isoformat(),
        },
    ).json()
    assert r_dates["total"] == 3
    r_empty = api_client.get(url, headers=pa_h, params={"action": "NO_SUCH_ACTION"}).json()
    assert r_empty["total"] == 0 and r_empty["items"] == []


# ---------------------------------------------------------------------------
# 3. Inspection Timeline Endpoint, Cycle Isolation & Read-Only Integrity
# ---------------------------------------------------------------------------


def test_inspection_timeline_reconstruction_isolation_and_permissions(
    api_client: TestClient,
    db_session: Session,
    day18_settings: Settings,
    mem_storage: _MemStorage,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day18_settings, email=f"pa-tl-{tag}@ex.com", name="PA Timeline")
    cs = _seed_user(db_session, day18_settings, email=f"cs-tl-{tag}@ex.com", name="CS Timeline")
    fe = _seed_user(db_session, day18_settings, email=f"fe-tl-{tag}@ex.com", name="FE Timeline")
    fe_other = _seed_user(
        db_session, day18_settings, email=f"fe2-tl-{tag}@ex.com", name="FE Other"
    )
    cs_other_ctr = _seed_user(
        db_session, day18_settings, email=f"cs2-tl-{tag}@ex.com", name="CS OtherCtr"
    )
    qi = _seed_user(db_session, day18_settings, email=f"qi-tl-{tag}@ex.com", name="QI Timeline")

    proj = Project(name=f"TL-{tag}", status="ACTIVE", created_by=pa.id)
    other_proj = Project(name=f"TLOther-{tag}", status="ACTIVE", created_by=pa.id)
    ctr = Contractor(name=f"TLCtr-{tag}", status="ACTIVE")
    ctr2 = Contractor(name=f"TLCtr2-{tag}", status="ACTIVE")
    db_session.add_all([proj, other_proj, ctr, ctr2])
    db_session.flush()
    db_session.add_all(
        [
            ProjectContractor(
                project_id=proj.id, contractor_id=ctr.id, is_active=True, added_by_user_id=pa.id
            ),
            ProjectContractor(
                project_id=proj.id, contractor_id=ctr2.id, is_active=True, added_by_user_id=pa.id
            ),
        ]
    )
    _assign_role(db_session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=cs, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=ctr
    )
    _assign_role(
        db_session, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(
        db_session, user=fe_other, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=ctr
    )
    _assign_role(
        db_session,
        user=cs_other_ctr,
        project=proj,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=ctr2,
    )
    _assign_role(db_session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(db_session, user=qi, project=other_proj, role_code=RoleCode.QUALITY_INSPECTOR)

    z_geo = WorkZoneRepository().validate_and_normalize_geometry(db_session, geojson_dict=POLY_1)
    z1 = WorkZone(
        project_id=proj.id,
        name="Z-TL",
        status="ACTIVE",
        geometry=z_geo.wkb_element,
        created_by=pa.id,
    )
    db_session.add(z1)
    restore = db_session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
    assert restore is not None
    db_session.flush()
    reqs = list(
        db_session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == restore.id,
                EvidenceRequirement.is_required.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    now = datetime.now(UTC)
    wp = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        assigned_engineer_id=fe.id,
        title=f"WP-TL-{tag}",
        status="EVIDENCE_PENDING",
        planned_start_at=now + timedelta(hours=8),
        planned_end_at=now + timedelta(hours=12),
        created_by=cs.id,
    )
    wp_other_ctr = WorkPackage(
        project_id=proj.id,
        contractor_id=ctr2.id,
        work_zone_id=z1.id,
        activity_type_id=restore.id,
        title=f"WP-OTHER-CTR-{tag}",
        status="EVIDENCE_PENDING",
        planned_start_at=now + timedelta(hours=16),
        planned_end_at=now + timedelta(hours=20),
        created_by=cs_other_ctr.id,
    )
    db_session.add_all([wp, wp_other_ctr])
    db_session.flush()
    # Unrelated project audit record must NEVER appear in wp's inspection timeline
    AuditRepository().create_event(
        db_session,
        project_id=proj.id,
        actor_user_id=pa.id,
        actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
        action="PROJECT_UPDATED",
        entity_type="project",
        entity_id=str(proj.id),
        details={"unrelated": True},
    )
    AuditRepository().create_event(
        db_session,
        project_id=proj.id,
        actor_user_id=cs_other_ctr.id,
        actor_role_code=RoleCode.CONTRACTOR_SUPERVISOR.value,
        action="WORK_PACKAGE_REQUESTED",
        entity_type="work_package",
        entity_id=str(wp_other_ctr.id),
        details={"work_package_id": str(wp_other_ctr.id)},
    )
    db_session.commit()

    fe_h = _auth_header(day18_settings, fe)
    qi_h = _auth_header(day18_settings, qi)
    cs_h = _auth_header(day18_settings, cs)
    base = f"/api/v1/projects/{proj.id}/work-packages/{wp.id}"

    # Run Cycle 1 -> REWORK_REQUIRED -> Reopen -> Cycle 2 -> ACCEPTED
    for cycle in (1, 2):
        for idx, req in enumerate(reqs, start=1):
            raw = _make_jpeg_bytes((20 * cycle, 40 * idx, 100))
            assert (
                api_client.post(
                    f"{base}/evidence",
                    headers=fe_h,
                    data={"requirement_id": str(req.id)},
                    files={"file": (f"c{cycle}_{idx}.jpg", raw, "image/jpeg")},
                ).status_code
                == 201
            )
        assert api_client.post(f"{base}/submit-for-inspection", headers=fe_h).status_code == 200
        if cycle == 1:
            assert (
                api_client.post(
                    f"{base}/inspection-decision",
                    headers=qi_h,
                    json={
                        "decision": "REWORK_REQUIRED",
                        "rework_reasons": ["Surface uneven"],
                        "comments": "Fix north kerb",
                    },
                ).status_code
                == 200
            )
            assert (
                api_client.post(
                    f"{base}/reopen-for-rework",
                    headers=fe_h,
                    json={"reviewed_rework_reasons": True, "notes": "North kerb remediated"},
                ).status_code
                == 200
            )
        else:
            assert (
                api_client.post(
                    f"{base}/inspection-decision",
                    headers=qi_h,
                    json={"decision": "ACCEPTED", "comments": "Cycle 2 clean"},
                ).status_code
                == 200
            )

    # Verify newly written EVIDENCE_UPLOADED audit events did NOT store object_key in DB
    upload_audits = list(
        db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.project_id == proj.id,
                AuditEvent.action == "EVIDENCE_UPLOADED",
            )
        )
    )
    assert len(upload_audits) == 6
    assert all("object_key" not in row.details_json for row in upload_audits)
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(
                Evidence.work_package_id == wp.id, Evidence.status == "STORED"
            )
        )
        == 6
    )

    tl_url = f"{base}/inspection-timeline"
    # Authz guards
    assert api_client.get(tl_url).status_code == 401
    assert (
        api_client.get(tl_url, headers=_auth_header(day18_settings, fe_other)).status_code == 403
    )
    assert (
        api_client.get(tl_url, headers=_auth_header(day18_settings, cs_other_ctr)).status_code
        == 403
    )
    assert (
        api_client.get(
            f"/api/v1/projects/{other_proj.id}/work-packages/{wp.id}/inspection-timeline",
            headers=qi_h,
        ).status_code
        == 404
    )

    # CS, assigned FE, QI, and PA can read scoped inspection timeline
    for allowed_h in (cs_h, fe_h, qi_h, _auth_header(day18_settings, pa)):
        r_tl = api_client.get(tl_url, headers=allowed_h)
        assert r_tl.status_code == 200

    tl = api_client.get(tl_url, headers=qi_h).json()
    assert tl["work_package_status"] == "ACCEPTED"
    assert tl["total_cycles"] == 2
    entries = tl["timeline"]
    kinds = {entry["record_kind"] for entry in entries}
    assert kinds == {
        "WORK_PACKAGE_OPERATION",
        "EVIDENCE_SUBMISSION",
        "AUDIT_EVENT",
        "HUMAN_DECISION",
    }
    stage_codes = [entry["stage_code"] for entry in entries]
    assert "INITIAL_SUBMISSION_CREATED" in stage_codes
    assert "REWORK_REQUESTED" in stage_codes
    assert "WORK_PACKAGE_REOPENED_FOR_REWORK" in stage_codes
    assert "NEW_SUBMISSION_CREATED" in stage_codes
    assert "FINAL_ACCEPTANCE" in stage_codes
    # Ensure unrelated project-level / other-contractor audit actions NEVER leaked into timeline
    assert "PROJECT_UPDATED" not in stage_codes
    assert "WORK_PACKAGE_REQUESTED" not in stage_codes

    # Read operation must NOT mutate historical submissions or status
    db_session.expire_all()
    subs = list(
        db_session.scalars(
            select(EvidenceSubmission)
            .where(EvidenceSubmission.work_package_id == wp.id)
            .order_by(EvidenceSubmission.submission_number.asc())
        )
    )
    assert [s.status for s in subs] == ["SUPERSEDED", "SUBMITTED"]
    assert subs[1].supersedes_submission_id == subs[0].id
    with pytest.raises(IntegrityError):
        db_session.add(
            EvidenceSubmission(
                work_package_id=wp.id,
                submitted_by=fe.id,
                submission_number=99,
                status="DRAFT",
                supersedes_submission_id=subs[0].id,
            )
        )
        db_session.flush()
    db_session.rollback()


# ---------------------------------------------------------------------------
# 4. Day 18.1 Runtime Role Separation & Adversarial Immutability Matrix
# ---------------------------------------------------------------------------


def test_runtime_role_adversarial_audit_matrix_and_former_guc_regression(
    db_session: Session,
) -> None:
    """Exercise direct PostgreSQL SQL using the restricted runtime connection."""
    # Verify running runtime role identity, least privilege, and ENABLE ALWAYS trigger state
    ident = db_session.execute(
        text("SELECT current_database(), current_user, session_user")
    ).one()
    assert str(ident[0]).endswith("_test")
    assert ident[1] == ident[2]
    assert ident[1] != "infrapulse_app"
    assert ident[1] != "infrapulse_owner"
    assert ident[1] != "infrapulse_migrator"

    role_row = db_session.execute(
        text(
            "SELECT rolsuper, rolinherit, rolcreaterole, rolcreatedb, "
            "rolcanlogin, rolreplication, rolbypassrls "
            "FROM pg_roles WHERE rolname = current_user"
        )
    ).one()
    assert tuple(role_row) == (False, False, False, False, True, False, False)

    memberships = db_session.execute(
        text(
            "SELECT r.rolname FROM pg_auth_members am "
            "JOIN pg_roles r ON r.oid = am.roleid "
            "JOIN pg_roles m ON m.oid = am.member "
            "WHERE m.rolname = current_user AND r.rolname NOT LIKE 'pg_%'"
        )
    ).scalars().all()
    assert list(memberships) == []

    table_owner = db_session.execute(
        text("SELECT pg_get_userbyid(relowner) FROM pg_class WHERE relname = 'audit_events'")
    ).scalar_one()
    assert table_owner == "infrapulse_owner"

    trigger_rows = db_session.execute(
        text(
            "SELECT t.tgname, t.tgenabled FROM pg_trigger t "
            "JOIN pg_class c ON c.oid = t.tgrelid "
            "WHERE c.relname = 'audit_events' AND NOT t.tgisinternal "
            "ORDER BY t.tgname"
        )
    ).all()
    assert trigger_rows == [
        ("trg_audit_events_immutable", "A"),
        ("trg_audit_events_no_truncate", "A"),
    ]

    # Insert & read an audit row directly using runtime role
    ev_id = uuid.uuid4()
    db_session.execute(
        text(
            "INSERT INTO public.audit_events "
            "(id, action, entity_type, entity_id, details_json) "
            "VALUES (:id, 'RUNTIME_MATRIX_PROBE', 'system', :eid, '{}'::jsonb)"
        ),
        {"id": ev_id, "eid": str(ev_id)},
    )
    selected_action = db_session.execute(
        text("SELECT action FROM public.audit_events WHERE id = :id"),
        {"id": ev_id},
    ).scalar_one()
    assert selected_action == "RUNTIME_MATRIX_PROBE"

    # Full adversarial matrix against runtime role (every mutation/DDL/escalation must fail 42501)
    adversarial_statements: list[tuple[str, dict[str, object]]] = [
        ("UPDATE public.audit_events SET action = 'HACKED' WHERE id = :id", {"id": ev_id}),
        ("DELETE FROM public.audit_events WHERE id = :id", {"id": ev_id}),
        ("TRUNCATE TABLE public.audit_events", {}),
        ("ALTER TABLE public.audit_events DISABLE TRIGGER trg_audit_events_immutable", {}),
        ("ALTER TABLE public.audit_events DISABLE TRIGGER ALL", {}),
        ("DROP TRIGGER trg_audit_events_immutable ON public.audit_events", {}),
        (
            "CREATE OR REPLACE FUNCTION public.prevent_audit_events_mutation() "
            "RETURNS TRIGGER AS $$ BEGIN RETURN OLD; END; $$ LANGUAGE plpgsql",
            {},
        ),
        ("SET ROLE infrapulse_owner", {}),
        ("SET ROLE infrapulse_migrator", {}),
        ("SET session_replication_role = replica", {}),
    ]
    for stmt, params in adversarial_statements:
        sp = db_session.begin_nested()
        with pytest.raises(ProgrammingError) as exc_info:
            db_session.execute(text(stmt), params)
        assert getattr(exc_info.value.orig, "sqlstate", None) == "42501", stmt
        sp.rollback()

    # Former GUC bypass regression: setting allow_test_audit_cleanup MUST NOT permit DELETE
    sp_guc = db_session.begin_nested()
    db_session.execute(text("SET LOCAL infrapulse.allow_test_audit_cleanup = 'on'"))
    with pytest.raises(ProgrammingError) as guc_exc:
        db_session.execute(
            text("DELETE FROM public.audit_events WHERE id = :id"),
            {"id": ev_id},
        )
    assert getattr(guc_exc.value.orig, "sqlstate", None) == "42501"
    sp_guc.rollback()

    # Original record remains untouched
    surviving = db_session.execute(
        text("SELECT action FROM public.audit_events WHERE id = :id"),
        {"id": ev_id},
    ).scalar_one()
    assert surviving == "RUNTIME_MATRIX_PROBE"


def test_isolated_test_cleanup_fails_closed_against_dev_db(db_session: Session) -> None:
    """Test teardown helper must refuse any connection not targeting ``*_test``."""
    with pytest.raises(RuntimeError, match="FAIL-CLOSED"):
        assert_isolated_test_database(
            db_session,
            expected_test_db="infrapulse",
            dev_db="infrapulse",
        )
    with pytest.raises(RuntimeError, match="must end with '_test'"):
        resolve_test_db_name({"POSTGRES_DB": "infrapulse", "TEST_DB_NAME": "infrapulse"})

