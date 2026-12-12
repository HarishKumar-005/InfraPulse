"""Integration tests for AI-01.4 private evidence retrieval, RBAC, and SeaweedFS."""
from __future__ import annotations

import contextlib
import hashlib
import json
import threading
import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.ai.infrastructure import (
    EvidenceAccessDeniedError,
    EvidenceInspectionPreparer,
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidenceStorageUnavailableError,
    InvalidEvidenceImageError,
    PrivateEvidenceRetriever,
    UnsupportedEvidenceMediaTypeError,
)
from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.session import resolve_database_url
from app.main import create_app
from app.models.activity_type import ActivityType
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
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.authorization_service import AuthorizationService
from app.storage.seaweedfs_s3 import (
    SeaweedFSStorageClient,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)
from tests.db_cleanup import delete_test_audit_events

_POLY_ZONE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
_TEST_PASSWORD = "InfraPulse#TestPassword123!"


class _InMemoryStorage:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.objects: dict[str, bytes] = {}
        self.fail_get: Exception | None = None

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
        if self.fail_get is not None:
            raise self.fail_get
        with self._lock:
            if object_key not in self.objects:
                raise StorageObjectNotFoundError("Missing test object.")
            return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        with self._lock:
            self.objects.pop(object_key, None)


def _make_jpeg(*, width: int = 160, height: int = 100, artist: str | None = None) -> bytes:
    img = Image.new("RGB", (width, height), color=(150, 70, 40))
    for x in range(0, width, 4):
        for y in range(0, height, 4):
            img.putpixel((x, y), ((x * 5) % 255, (y * 9) % 255, 60))
    buf = BytesIO()
    if artist is not None:
        exif = img.getexif()
        exif[274] = 6
        exif[315] = artist
        img.save(buf, format="JPEG", quality=92, exif=exif.tobytes())
    else:
        img.save(buf, format="JPEG", quality=92)
    return buf.getvalue()


@pytest.fixture(scope="module")
def ai_prep_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="ai014-test-secret-key-at-least-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        AI_INSPECTION_ENABLED=False,
        VISION_ENABLED=False,
        AI_IMAGE_MAX_DIMENSION=1024,
        AI_IMAGE_MAX_BYTES=2_097_152,
        AI_IMAGE_MAX_PIXELS=16_777_216,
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


def _seed_user(session: Session, *, email: str, name: str, settings: Settings) -> User:
    u = User(
        email=normalize_email(email),
        password_hash=hash_password(_TEST_PASSWORD, settings=settings),
        display_name=name,
        is_active=True,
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


def _seed_fixture_graph(
    session: Session,
    *,
    storage: _InMemoryStorage,
    settings: Settings,
    tag: str,
) -> dict[str, object]:
    pa = _seed_user(session, email=f"pa-{tag}@example.com", name="PA", settings=settings)
    qi = _seed_user(session, email=f"qi-{tag}@example.com", name="QI", settings=settings)
    fe_a1 = _seed_user(session, email=f"fea1-{tag}@example.com", name="FE A1", settings=settings)
    fe_a2 = _seed_user(session, email=f"fea2-{tag}@example.com", name="FE A2", settings=settings)
    cs_b = _seed_user(session, email=f"csb-{tag}@example.com", name="CS B", settings=settings)
    outsider = _seed_user(
        session, email=f"out-{tag}@example.com", name="Outsider", settings=settings
    )

    c_a = Contractor(name=f"Contractor A {tag}", status="ACTIVE")
    c_b = Contractor(name=f"Contractor B {tag}", status="ACTIVE")
    session.add_all([c_a, c_b])
    session.flush()

    proj = Project(name=f"AI Prep Project {tag}", status="ACTIVE", created_by=pa.id)
    other_proj = Project(name=f"Other Project {tag}", status="ACTIVE", created_by=pa.id)
    session.add_all([proj, other_proj])
    session.flush()

    session.add_all(
        [
            ProjectContractor(project_id=proj.id, contractor_id=c_a.id, is_active=True),
            ProjectContractor(project_id=proj.id, contractor_id=c_b.id, is_active=True),
        ]
    )
    _assign_role(session, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(session, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)
    _assign_role(
        session, user=fe_a1, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=c_a
    )
    _assign_role(
        session, user=fe_a2, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=c_a
    )
    _assign_role(
        session, user=cs_b, project=proj, role_code=RoleCode.CONTRACTOR_SUPERVISOR, contractor=c_b
    )
    _assign_role(
        session, user=outsider, project=other_proj, role_code=RoleCode.QUALITY_INSPECTOR
    )

    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=_POLY_ZONE)
    zone = WorkZone(
        project_id=proj.id,
        name="Zone 1",
        status="ACTIVE",
        geometry=geo.wkb_element,
        created_by=pa.id,
    )
    session.add(zone)
    session.flush()

    act = session.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
    assert act is not None
    req = session.scalar(
        select(EvidenceRequirement).where(
            EvidenceRequirement.activity_type_id == act.id,
            EvidenceRequirement.code == "COMPLETED_SURFACE",
        )
    )
    assert req is not None

    start = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
    wp = WorkPackage(
        project_id=proj.id,
        contractor_id=c_a.id,
        work_zone_id=zone.id,
        activity_type_id=act.id,
        assigned_engineer_id=fe_a1.id,
        title="Restore Lane 1",
        status="EVIDENCE_PENDING",
        planned_start_at=start,
        planned_end_at=start + timedelta(hours=4),
        created_by=pa.id,
    )
    session.add(wp)
    session.flush()

    sub = EvidenceSubmission(
        work_package_id=wp.id,
        submitted_by=fe_a1.id,
        submission_number=1,
        status="DRAFT",
        submitted_at=start,
    )
    session.add(sub)
    session.flush()

    jpg_bytes = _make_jpeg()
    sha = hashlib.sha256(jpg_bytes).hexdigest()
    ev_id = uuid.uuid4()
    obj_key = (
        f"projects/{proj.id}/work-packages/{wp.id}/submissions/{sub.id}/"
        f"evidence/{ev_id}/original.jpg"
    )
    storage.put_object(object_key=obj_key, data=jpg_bytes, content_type="image/jpeg")

    ev = Evidence(
        id=ev_id,
        submission_id=sub.id,
        work_package_id=wp.id,
        requirement_id=req.id,
        object_key=obj_key,
        original_filename="surface.jpg",
        content_type="image/jpeg",
        size_bytes=len(jpg_bytes),
        sha256=sha,
        width=160,
        height=100,
        uploaded_by=fe_a1.id,
        uploaded_at=start,
        status="STORED",
    )
    session.add(ev)
    session.flush()

    return {
        "project": proj,
        "other_project": other_proj,
        "qi": qi,
        "fe_a1": fe_a1,
        "fe_a2": fe_a2,
        "cs_b": cs_b,
        "outsider": outsider,
        "evidence": ev,
        "object_key": obj_key,
        "jpg_bytes": jpg_bytes,
    }


def test_private_retrieval_rbac_integrity_and_storage_failure_isolation(
    db_session: Session,
    ai_prep_settings: Settings,
) -> None:
    storage = _InMemoryStorage()
    tag = uuid.uuid4().hex[:8]
    data = _seed_fixture_graph(
        db_session, storage=storage, settings=ai_prep_settings, tag=tag
    )

    proj: Project = data["project"]  # type: ignore[assignment]
    other_proj: Project = data["other_project"]  # type: ignore[assignment]
    qi: User = data["qi"]  # type: ignore[assignment]
    fe_a1: User = data["fe_a1"]  # type: ignore[assignment]
    fe_a2: User = data["fe_a2"]  # type: ignore[assignment]
    cs_b: User = data["cs_b"]  # type: ignore[assignment]
    outsider: User = data["outsider"]  # type: ignore[assignment]
    ev: Evidence = data["evidence"]  # type: ignore[assignment]
    obj_key: str = data["object_key"]  # type: ignore[assignment]
    jpg_bytes: bytes = data["jpg_bytes"]  # type: ignore[assignment]

    authz = AuthorizationService()
    preparer = EvidenceInspectionPreparer(storage=storage, authz_service=authz)
    retriever = PrivateEvidenceRetriever(storage=storage, authz_service=authz)

    qi_auth = authz.resolve_project_context(db_session, user=qi, project_id=proj.id)
    fe1_auth = authz.resolve_project_context(db_session, user=fe_a1, project_id=proj.id)
    fe2_auth = authz.resolve_project_context(db_session, user=fe_a2, project_id=proj.id)
    csb_auth = authz.resolve_project_context(db_session, user=cs_b, project_id=proj.id)
    out_auth = authz.resolve_project_context(db_session, user=outsider, project_id=other_proj.id)

    # 1. Authorized QI and assigned FE succeed; original storage & DB SHA-256 unchanged
    bundle_qi = preparer.prepare_for_inspection(
        db_session, auth=qi_auth, evidence_id=ev.id, settings=ai_prep_settings
    )
    bundle_fe = preparer.prepare_for_inspection(
        db_session, auth=fe1_auth, evidence_id=ev.id, settings=ai_prep_settings
    )
    assert bundle_qi.context.activity_code == "ROAD_RESTORATION"
    assert bundle_qi.context.requirement_code == "COMPLETED_SURFACE"
    assert bundle_fe.image.source_sha256 == ev.sha256
    assert storage.objects[obj_key] == jpg_bytes

    # 2. Cross-project concealed as 404; cross-contractor & unassigned FE denied (403)
    with pytest.raises(EvidenceNotFoundError):
        retriever.retrieve_verified_evidence(db_session, auth=out_auth, evidence_id=ev.id)
    with pytest.raises(EvidenceAccessDeniedError):
        retriever.retrieve_verified_evidence(db_session, auth=csb_auth, evidence_id=ev.id)
    with pytest.raises(EvidenceAccessDeniedError):
        retriever.retrieve_verified_evidence(db_session, auth=fe2_auth, evidence_id=ev.id)

    # 3. Missing storage object & storage outage -> EvidenceStorageUnavailableError without key leak
    del storage.objects[obj_key]
    with pytest.raises(EvidenceStorageUnavailableError) as missing_exc:
        retriever.retrieve_verified_evidence(db_session, auth=qi_auth, evidence_id=ev.id)
    assert obj_key not in str(missing_exc.value)

    storage.objects[obj_key] = jpg_bytes
    storage.fail_get = StorageUnavailableError("s3 endpoint http://seaweedfs:8333 unreachable")
    with pytest.raises(EvidenceStorageUnavailableError) as outage_exc:
        retriever.retrieve_verified_evidence(db_session, auth=qi_auth, evidence_id=ev.id)
    assert "seaweedfs" not in str(outage_exc.value).lower()
    storage.fail_get = None

    # 4. SHA-256 mismatch & size mismatch fail closed before image preparation
    saved_sha = ev.sha256
    ev.sha256 = "f" * 64
    db_session.flush()
    with pytest.raises(EvidenceIntegrityError, match="SHA-256"):
        preparer.prepare_for_inspection(
            db_session, auth=qi_auth, evidence_id=ev.id, settings=ai_prep_settings
        )
    ev.sha256 = saved_sha

    saved_size = ev.size_bytes
    ev.size_bytes = saved_size + 10
    db_session.flush()
    with pytest.raises(EvidenceIntegrityError, match="size"):
        preparer.prepare_for_inspection(
            db_session, auth=qi_auth, evidence_id=ev.id, settings=ai_prep_settings
        )
    ev.size_bytes = saved_size

    # 5. Corrupt image bytes matching tampered DB size/sha fail closed
    corrupt_bytes = b"\xff\xd8\xff\xe0CORRUPT_NOT_DECODABLE"
    storage.objects[obj_key] = corrupt_bytes
    ev.size_bytes = len(corrupt_bytes)
    ev.sha256 = hashlib.sha256(corrupt_bytes).hexdigest()
    db_session.flush()
    with pytest.raises(InvalidEvidenceImageError):
        preparer.prepare_for_inspection(
            db_session, auth=qi_auth, evidence_id=ev.id, settings=ai_prep_settings
        )
    storage.objects[obj_key] = jpg_bytes
    ev.size_bytes = len(jpg_bytes)
    ev.sha256 = saved_sha

    # 6. Unsupported MIME type fails closed (simulated via detached namespace double)
    ev_bad_mime = SimpleNamespace(
        id=uuid.uuid4(),
        submission_id=ev.submission_id,
        work_package_id=ev.work_package_id,
        requirement_id=ev.requirement_id,
        object_key=obj_key + ".bad",
        original_filename="anim.gif",
        content_type="image/gif",
        size_bytes=10,
        sha256="b" * 64,
        width=10,
        height=10,
        uploaded_by=fe_a1.id,
        uploaded_at=ev.uploaded_at,
        status="STORED",
        work_package=ev.work_package,
        requirement=ev.requirement,
        submission=ev.submission,
    )

    class _RepoWithBadMime:
        def get_evidence_for_ai_preparation(
            self, session: Session, *, evidence_id: uuid.UUID, project_id: uuid.UUID
        ) -> object:
            _ = (session, evidence_id, project_id)
            return ev_bad_mime

    bad_mime_retriever = PrivateEvidenceRetriever(
        storage=storage,
        evidence_repo=_RepoWithBadMime(),  # type: ignore[arg-type]
        authz_service=authz,
    )
    with pytest.raises(UnsupportedEvidenceMediaTypeError):
        bad_mime_retriever.retrieve_verified_evidence(
            db_session, auth=qi_auth, evidence_id=ev_bad_mime.id
        )

    # 7. Rejected evidence fails closed
    ev.status = "REJECTED"
    db_session.flush()
    with pytest.raises(EvidenceAccessDeniedError):
        retriever.retrieve_verified_evidence(db_session, auth=qi_auth, evidence_id=ev.id)


def test_live_seaweedfs_upload_and_ai_preparation_preserves_original_object(
    ai_prep_settings: Settings,
) -> None:
    """Verify real SeaweedFS round-trip upload -> AI retrieval -> derivative prep."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    live_storage = SeaweedFSStorageClient(ai_prep_settings)
    live_storage.ensure_bucket_exists()

    tag = uuid.uuid4().hex[:8]
    created_keys: list[str] = []
    project_id: uuid.UUID | None = None
    user_ids: list[uuid.UUID] = []
    contractor_id: uuid.UUID | None = None

    app = create_app(ai_prep_settings)

    def _override_db() -> Generator[Session]:
        with SessionLocal() as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: live_storage

    try:
        with SessionLocal() as s:
            pa = _seed_user(
                s, email=f"live-pa-{tag}@example.com", name="Live PA", settings=ai_prep_settings
            )
            fe = _seed_user(
                s, email=f"live-fe-{tag}@example.com", name="Live FE", settings=ai_prep_settings
            )
            qi = _seed_user(
                s, email=f"live-qi-{tag}@example.com", name="Live QI", settings=ai_prep_settings
            )
            user_ids = [pa.id, fe.id, qi.id]
            contractor = Contractor(name=f"Live Contractor {tag}", status="ACTIVE")
            s.add(contractor)
            s.flush()
            contractor_id = contractor.id

            proj = Project(name=f"Live AI Prep {tag}", status="ACTIVE", created_by=pa.id)
            s.add(proj)
            s.flush()
            project_id = proj.id
            s.add(
                ProjectContractor(project_id=proj.id, contractor_id=contractor.id, is_active=True)
            )
            _assign_role(s, user=pa, project=proj, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(
                s, user=fe, project=proj, role_code=RoleCode.FIELD_ENGINEER, contractor=contractor
            )
            _assign_role(s, user=qi, project=proj, role_code=RoleCode.QUALITY_INSPECTOR)

            geo = WorkZoneRepository().validate_and_normalize_geometry(s, geojson_dict=_POLY_ZONE)
            zone = WorkZone(
                project_id=proj.id,
                name="Live Zone",
                status="ACTIVE",
                geometry=geo.wkb_element,
                created_by=pa.id,
            )
            s.add(zone)
            s.flush()

            act = s.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
            assert act is not None
            req = s.scalar(
                select(EvidenceRequirement).where(
                    EvidenceRequirement.activity_type_id == act.id,
                    EvidenceRequirement.code == "COMPLETED_SURFACE",
                )
            )
            assert req is not None

            now = datetime.now(UTC)
            start = now - timedelta(hours=1)
            wp = WorkPackage(
                project_id=proj.id,
                contractor_id=contractor.id,
                work_zone_id=zone.id,
                activity_type_id=act.id,
                assigned_engineer_id=fe.id,
                title="Live AI Prep WP",
                status="EVIDENCE_PENDING",
                planned_start_at=start,
                planned_end_at=start + timedelta(hours=4),
                created_by=pa.id,
            )
            s.add(wp)
            s.commit()
            wp_id, req_id = wp.id, req.id
            fe_email, qi_id = fe.email, qi.id

        # Upload oversized EXIF-tagged JPEG through normal Evidence API
        raw_exif_jpg = _make_jpeg(width=1600, height=1200, artist="Private Site Photographer")
        loc_time = datetime.now(UTC) - timedelta(seconds=20)
        cap_time = loc_time + timedelta(seconds=10)
        with TestClient(app) as client:
            login = client.post(
                "/api/v1/auth/login",
                json={"email": fe_email, "password": _TEST_PASSWORD},
            )
            assert login.status_code == 200
            token = login.json()["access_token"]
            upload = client.post(
                f"/api/v1/projects/{project_id}/work-packages/{wp_id}/evidence",
                headers={"Authorization": f"Bearer {token}"},
                data={
                    "requirement_id": str(req_id),
                    "location_metadata": json.dumps(
                        {
                            "latitude": 13.0827,
                            "longitude": 80.2707,
                            "accuracy_m": 12.0,
                            "location_acquired_at": loc_time.isoformat(),
                            "photo_captured_at": cap_time.isoformat(),
                            "capture_method": "IN_APP_CAMERA",
                            "location_provenance": "CAPTURE_TIME_DEVICE_FIX",
                            "location_status": "ACQUIRED",
                        }
                    ),
                },
                files={"file": ("site_photo.jpg", raw_exif_jpg, "image/jpeg")},
            )
            assert upload.status_code == 201
            ev_dto = upload.json()["evidence"]
            created_keys.append(ev_dto["object_key"])
            ev_id = uuid.UUID(ev_dto["id"])
            stored_sha = ev_dto["sha256"]

        # Retrieve from live SeaweedFS and prepare in-memory AI derivative
        with SessionLocal() as s:
            qi_user = s.get(User, qi_id)
            assert qi_user is not None
            assert project_id is not None
            qi_auth = AuthorizationService().resolve_project_context(
                s, user=qi_user, project_id=project_id
            )
            preparer = EvidenceInspectionPreparer(storage=live_storage)
            bundle = preparer.prepare_for_inspection(
                s,
                auth=qi_auth,
                evidence_id=ev_id,
                settings=ai_prep_settings,
            )

        # Original SeaweedFS object and SHA-256 remain completely unchanged
        stored_bytes_after = live_storage.get_object(object_key=created_keys[0])
        assert hashlib.sha256(stored_bytes_after).hexdigest() == stored_sha
        assert bundle.image.source_sha256 == stored_sha
        assert bundle.image.was_resized is True
        assert bundle.image.derivative_width <= ai_prep_settings.AI_IMAGE_MAX_DIMENSION
        assert bundle.image.derivative_height <= ai_prep_settings.AI_IMAGE_MAX_DIMENSION

        # Sanitized bundle carries zero GPS, user, contractor, project, or storage keys
        dumped = bundle.model_dump()
        dumped_text = str(dumped)
        assert "13.0827" not in dumped_text and "80.2707" not in dumped_text
        assert created_keys[0] not in dumped_text
        assert str(project_id) not in dumped_text
        assert "Private Site Photographer" not in dumped_text
    finally:
        app.dependency_overrides.clear()
        for key in created_keys:
            with contextlib.suppress(Exception):
                live_storage.delete_object(object_key=key)
        if project_id is not None or user_ids:
            delete_test_audit_events(project_id=project_id, user_ids=user_ids)
        with SessionLocal() as cleanup_s:
            if project_id is not None:
                cleanup_s.execute(delete(WorkPackage).where(WorkPackage.project_id == project_id))
                cleanup_s.execute(delete(WorkZone).where(WorkZone.project_id == project_id))
                cleanup_s.execute(
                    delete(UserProjectRole).where(UserProjectRole.project_id == project_id)
                )
                cleanup_s.execute(
                    delete(ProjectContractor).where(ProjectContractor.project_id == project_id)
                )
                cleanup_s.execute(delete(Project).where(Project.id == project_id))
            if contractor_id is not None:
                cleanup_s.execute(delete(Contractor).where(Contractor.id == contractor_id))
            if user_ids:
                cleanup_s.execute(delete(User).where(User.id.in_(user_ids)))
            cleanup_s.commit()
        engine.dispose()
