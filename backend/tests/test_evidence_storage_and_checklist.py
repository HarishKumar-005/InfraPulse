"""Day 14 tests for image normalization, private storage, checklists, and inspection gating."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import threading
import urllib.error
import urllib.request
import uuid
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.engine import Connection
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.dependencies import get_db_session, get_evidence_storage
from app.api.v1.error_handlers import AppError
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
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.work_zone_repository import WorkZoneRepository
from app.services.authorization_service import AuthorizationService
from app.services.evidence_service import EvidenceService
from app.storage.image_processor import (
    ImageValidationError,
    sanitize_display_filename,
    validate_and_normalize_image,
)
from app.storage.seaweedfs_s3 import (
    SeaweedFSStorageClient,
    StorageBucketMissingError,
    StorageObjectNotFoundError,
    StorageOperationError,
    StorageUnavailableError,
    resolve_s3_connection_params,
)
from tests.db_cleanup import assert_current_connection_is_test_db, delete_test_audit_events

POLY_ZONE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
TEST_PASSWORD = "InfraPulse#TestPassword123!"


class InMemoryEvidenceStorage:
    """Thread-safe test double mimicking private S3 bucket semantics."""

    def __init__(self, *, bucket_name: str = "infrapulse-evidence") -> None:
        self._bucket = bucket_name
        self._lock = threading.Lock()
        self.objects: dict[str, bytes] = {}
        self.fail_put: Exception | None = None
        self.fail_get: Exception | None = None
        self.fail_delete: Exception | None = None

    @property
    def bucket_name(self) -> str:
        return self._bucket

    def ensure_bucket_exists(self) -> None:
        return None

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        if self.fail_put is not None:
            raise self.fail_put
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
        if self.fail_delete is not None:
            raise self.fail_delete
        with self._lock:
            self.objects.pop(object_key, None)


def _make_jpeg_bytes(
    *,
    width: int = 40,
    height: int = 20,
    orientation: int | None = None,
    artist: str | None = None,
) -> bytes:
    img = Image.new("RGB", (width, height), color=(180, 40, 20))
    for x in range(width // 2):
        for y in range(height):
            img.putpixel((x, y), (30, 90, 140))
    out = BytesIO()
    if orientation is not None or artist is not None:
        exif = img.getexif()
        if orientation is not None:
            exif[274] = orientation
        if artist is not None:
            exif[315] = artist
        img.save(out, format="JPEG", exif=exif.tobytes())
    else:
        img.save(out, format="JPEG")
    return out.getvalue()


def _make_png_rgba_bytes(*, width: int = 32, height: int = 24) -> bytes:
    img = Image.new("RGBA", (width, height), color=(49, 90, 115, 128))
    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture(scope="module")
def day14_settings() -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="day14-test-secret-key-at-least-32-chars",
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
            assert_current_connection_is_test_db(conn)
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
    day14_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> Generator[TestClient]:
    app = create_app(day14_settings)

    def _override_db() -> Generator[Session]:
        yield db_session

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_evidence_storage] = lambda: mem_storage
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
        name=name, description="Day 14 test project", status="ACTIVE", created_by=creator.id
    )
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
            project_id=project.id,
            contractor_id=c.id,
            is_active=True,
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


def _seed_zone(session: Session, *, project: Project, creator: User, name: str) -> WorkZone:
    geo = WorkZoneRepository().validate_and_normalize_geometry(session, geojson_dict=POLY_ZONE)
    z = WorkZone(
        project_id=project.id,
        name=name,
        status="ACTIVE",
        geometry=geo.wkb_element,
        created_by=creator.id,
    )
    session.add(z)
    session.flush()
    return z


def _activity_by_code(session: Session, code: str) -> ActivityType:
    act = session.scalar(select(ActivityType).where(ActivityType.code == code))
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
    title: str,
    status_value: str = "EVIDENCE_PENDING",
    assigned_engineer: User | None = None,
) -> WorkPackage:
    start_at = datetime(2026, 12, 8, 8, 0, tzinfo=UTC)
    wp = WorkPackage(
        project_id=project.id,
        contractor_id=contractor.id,
        work_zone_id=zone.id,
        activity_type_id=activity.id,
        assigned_engineer_id=assigned_engineer.id if assigned_engineer else None,
        title=title,
        description=f"Test {title}",
        status=status_value,
        planned_start_at=start_at,
        planned_end_at=start_at + timedelta(hours=4),
        created_by=creator.id,
    )
    session.add(wp)
    session.flush()
    return wp


def _login_headers(client: TestClient, *, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": TEST_PASSWORD})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ---------------------------------------------------------------------------
# A. Image Validation, EXIF Orientation, Stripping & Bomb Guard Tests
# ---------------------------------------------------------------------------


def test_image_validation_exif_normalization_stripping_and_guards(
    day14_settings: Settings,
) -> None:
    # 1. Valid JPEG with EXIF Orientation 6 (90 CW) + Artist metadata -> rotated 20x40, EXIF gone!
    raw_exif_jpg = _make_jpeg_bytes(
        width=40, height=20, orientation=6, artist="Secret Photographer EXIF"
    )
    norm_jpg = validate_and_normalize_image(
        raw_bytes=raw_exif_jpg,
        declared_content_type="image/jpeg",
        raw_filename="../../evil/path/photo.jpg",
        settings=day14_settings,
    )
    assert norm_jpg.content_type == "image/jpeg"
    assert norm_jpg.extension == "jpg"
    assert (norm_jpg.width, norm_jpg.height) == (20, 40)
    assert norm_jpg.sanitized_filename == "photo.jpg"
    assert norm_jpg.sha256 == hashlib.sha256(norm_jpg.data).hexdigest()
    assert b"Secret Photographer EXIF" not in norm_jpg.data
    with Image.open(BytesIO(norm_jpg.data)) as check_jpg:
        assert len(check_jpg.getexif()) == 0
        assert check_jpg.size == (20, 40)

    # 2. Valid PNG preserves RGBA alpha transparency cleanly
    raw_png = _make_png_rgba_bytes(width=32, height=24)
    norm_png = validate_and_normalize_image(
        raw_bytes=raw_png,
        declared_content_type="image/png",
        raw_filename="mask.png",
        settings=day14_settings,
    )
    assert norm_png.content_type == "image/png"
    assert norm_png.extension == "png"
    with Image.open(BytesIO(norm_png.data)) as check_png:
        assert check_png.mode == "RGBA"
        assert check_png.size == (32, 24)

    # 3. Empty file
    with pytest.raises(ImageValidationError) as exc_empty:
        validate_and_normalize_image(
            raw_bytes=b"",
            declared_content_type="image/jpeg",
            raw_filename="empty.jpg",
            settings=day14_settings,
        )
    assert exc_empty.value.code == "EMPTY_UPLOAD_FILE"

    # 4. Oversized file (> MAX_UPLOAD_BYTES)
    small_settings = Settings(
        JWT_SECRET_KEY=day14_settings.JWT_SECRET_KEY,
        MAX_UPLOAD_BYTES=100,
    )
    with pytest.raises(ImageValidationError) as exc_big:
        validate_and_normalize_image(
            raw_bytes=raw_png,
            declared_content_type="image/png",
            raw_filename="big.png",
            settings=small_settings,
        )
    assert exc_big.value.code == "UPLOAD_TOO_LARGE"
    assert exc_big.value.status_code == 413

    # 5. MIME/signature mismatch & invalid extension spoofing
    with pytest.raises(ImageValidationError) as exc_mime:
        validate_and_normalize_image(
            raw_bytes=raw_png,
            declared_content_type="image/jpeg",
            raw_filename="spoof.png",
            settings=day14_settings,
        )
    assert exc_mime.value.code == "MIME_SIGNATURE_MISMATCH"

    with pytest.raises(ImageValidationError) as exc_ext:
        validate_and_normalize_image(
            raw_bytes=raw_png,
            declared_content_type="image/png",
            raw_filename="spoof.jpg",
            settings=day14_settings,
        )
    assert exc_ext.value.code == "INVALID_IMAGE_EXTENSION"

    with pytest.raises(ImageValidationError) as exc_missing_mime:
        validate_and_normalize_image(
            raw_bytes=raw_png,
            declared_content_type="",
            raw_filename="photo.png",
            settings=day14_settings,
        )
    assert exc_missing_mime.value.code == "MIME_SIGNATURE_MISMATCH"

    with pytest.raises(ImageValidationError) as exc_dotfile:
        validate_and_normalize_image(
            raw_bytes=raw_png,
            declared_content_type="image/png",
            raw_filename=".exe",
            settings=day14_settings,
        )
    assert exc_dotfile.value.code == "INVALID_IMAGE_EXTENSION"

    # 6. Unsupported format (GIF) & malformed image
    with pytest.raises(ImageValidationError) as exc_gif:
        validate_and_normalize_image(
            raw_bytes=b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04",
            declared_content_type="image/gif",
            raw_filename="anim.gif",
            settings=day14_settings,
        )
    assert exc_gif.value.code == "UNSUPPORTED_IMAGE_FORMAT"

    with pytest.raises(ImageValidationError) as exc_corrupt:
        validate_and_normalize_image(
            raw_bytes=b"\xff\xd8\xff\xe0\x00\x10JFIF_CORRUPT_TRUNCATED",
            declared_content_type="image/jpeg",
            raw_filename="broken.jpg",
            settings=day14_settings,
        )
    assert exc_corrupt.value.code == "MALFORMED_IMAGE_FILE"

    # 7. Decompression bomb / oversized dimensions guard (MAX_IMAGE_PIXELS=500_000 in test settings)
    bomb_img = Image.new("RGB", (800, 800), color=(0, 0, 0))
    bomb_buf = BytesIO()
    bomb_img.save(bomb_buf, format="PNG")
    with pytest.raises(ImageValidationError) as exc_dim:
        validate_and_normalize_image(
            raw_bytes=bomb_buf.getvalue(),
            declared_content_type="image/png",
            raw_filename="huge.png",
            settings=day14_settings,
        )
    assert exc_dim.value.code == "IMAGE_DIMENSIONS_EXCEEDED"

    # 8. Long / traversal filename sanitization never leaks paths
    assert sanitize_display_filename(
        "../../../x\x00/" + ("a" * 300) + ".png", fallback_ext="png"
    ).endswith(".png")
    assert (
        len(sanitize_display_filename("../../../x\x00/" + ("a" * 300) + ".png", fallback_ext="png"))
        <= 255
    )


# ---------------------------------------------------------------------------
# B. Upload Authz, Storage Failures, Compensation & Integrity Retrieval Tests
# ---------------------------------------------------------------------------


def test_evidence_upload_download_authz_compensation_and_integrity_failures(
    api_client: TestClient,
    db_session: Session,
    day14_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day14_settings, email=f"pa-ev-{tag}@ex.com", name="PA")
    cs1 = _seed_user(db_session, day14_settings, email=f"cs1-ev-{tag}@ex.com", name="CS1")
    cs2 = _seed_user(db_session, day14_settings, email=f"cs2-ev-{tag}@ex.com", name="CS2")
    fe1 = _seed_user(db_session, day14_settings, email=f"fe1-ev-{tag}@ex.com", name="FE1")
    fe_other = _seed_user(db_session, day14_settings, email=f"fe2-ev-{tag}@ex.com", name="FE2")
    qi = _seed_user(db_session, day14_settings, email=f"qi-ev-{tag}@ex.com", name="QI")

    project = _seed_project(db_session, name=f"EvStore-{tag}", creator=pa)
    other_project = _seed_project(db_session, name=f"OtherEv-{tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"C1-{tag}", added_by=pa)
    c2 = _seed_contractor(db_session, project=project, name=f"C2-{tag}", added_by=pa)

    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session, user=pa, project=other_project, role_code=RoleCode.PROJECT_ADMINISTRATOR
    )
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
        db_session, user=fe1, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(
        db_session, user=fe_other, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Ev Zone")
    z_ext = _seed_zone(db_session, project=other_project, creator=pa, name="Ext Zone")
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")
    cutting = _activity_by_code(db_session, "ROAD_CUTTING")

    reqs = list(
        db_session.scalars(
            select(EvidenceRequirement)
            .where(EvidenceRequirement.activity_type_id == restore.id)
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    assert len(reqs) == 3

    # Inapplicable requirement (inactive or belongs to another activity)
    inact_req = EvidenceRequirement(
        activity_type_id=restore.id,
        code=f"INACT-{tag}",
        label="Inactive category",
        is_required=True,
        display_order=99,
        is_active=False,
    )
    other_act_req = EvidenceRequirement(
        activity_type_id=cutting.id,
        code=f"CUT-{tag}",
        label="Cutting-only category",
        is_required=True,
        display_order=1,
        is_active=True,
    )
    db_session.add_all([inact_req, other_act_req])
    db_session.flush()

    wp_ep = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=restore,
        creator=cs1,
        title="RestoreEP",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe1,
    )
    wp_inprog = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=restore,
        creator=cs1,
        title="RestoreInProg",
        status_value="IN_PROGRESS",
        assigned_engineer=fe1,
    )
    wp_ext = _seed_wp(
        db_session,
        project=other_project,
        contractor=c1,
        zone=z_ext,
        activity=restore,
        creator=pa,
        title="ExtWP",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe1,
    )
    db_session.commit()

    fe1_h = _login_headers(api_client, email=fe1.email)
    fe2_h = _login_headers(api_client, email=fe_other.email)
    cs1_h = _login_headers(api_client, email=cs1.email)
    cs2_h = _login_headers(api_client, email=cs2.email)
    pa_h = _login_headers(api_client, email=pa.email)
    qi_h = _login_headers(api_client, email=qi.email)

    jpg_bytes = _make_jpeg_bytes(orientation=6, artist="PrivateEXIF")

    # 1. Authz denials on upload (PA, CS1, QI, unassigned FE2 -> 403; cross-project -> 404)
    for h in (pa_h, cs1_h, qi_h, fe2_h):
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
                headers=h,
                data={"requirement_id": str(reqs[0].id)},
                files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
            ).status_code
            == 403
        )
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ext.id}/evidence",
            headers=fe1_h,
            data={"requirement_id": str(reqs[0].id)},
            files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
        ).status_code
        == 404
    )

    # 2. Wrong package state (IN_PROGRESS) & inapplicable requirements rejected
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_inprog.id}/evidence",
            headers=fe1_h,
            data={"requirement_id": str(reqs[0].id)},
            files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
        ).status_code
        == 409
    )
    for bad_req in (inact_req, other_act_req):
        r_bad_req = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
            headers=fe1_h,
            data={"requirement_id": str(bad_req.id)},
            files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
        )
        assert (
            r_bad_req.status_code == 422
            and r_bad_req.json()["error"]["code"] == "EVIDENCE_REQUIREMENT_NOT_APPLICABLE"
        )

    # 2b. HTTP multipart upload validation guards (413 oversized, 422 MIME/extension/corrupt)
    r_too_big = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={
            "file": (
                "huge.jpg",
                b"\xff\xd8\xff" + (b"\x00" * day14_settings.MAX_UPLOAD_BYTES),
                "image/jpeg",
            )
        },
    )
    assert r_too_big.status_code == 413 and r_too_big.json()["error"]["code"] == "UPLOAD_TOO_LARGE"

    r_bad_mime = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("spoof.png", jpg_bytes, "image/png")},
    )
    assert (
        r_bad_mime.status_code == 422
        and r_bad_mime.json()["error"]["code"] == "MIME_SIGNATURE_MISMATCH"
    )

    r_dotfile = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": (".exe", jpg_bytes, "image/jpeg")},
    )
    assert (
        r_dotfile.status_code == 422
        and r_dotfile.json()["error"]["code"] == "INVALID_IMAGE_EXTENSION"
    )

    r_corrupt = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("broken.jpg", b"\xff\xd8\xffBROKEN", "image/jpeg")},
    )
    assert (
        r_corrupt.status_code == 422
        and r_corrupt.json()["error"]["code"] == "MALFORMED_IMAGE_FILE"
    )

    # 3. SeaweedFS outages & bucket errors fail explicitly without DB commit
    mem_storage.fail_put = StorageUnavailableError("S3 down")
    r_down = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
    )
    assert r_down.status_code == 503 and r_down.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(Evidence.work_package_id == wp_ep.id)
        )
        == 0
    )

    mem_storage.fail_put = StorageBucketMissingError("Missing bucket")
    r_nobucket = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers=fe1_h,
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("p.jpg", jpg_bytes, "image/jpeg")},
    )
    assert (
        r_nobucket.status_code == 503
        and r_nobucket.json()["error"]["code"] == "EVIDENCE_BUCKET_MISSING"
    )
    mem_storage.fail_put = None

    # 4. Partial failure compensation: DB error after S3 put_object deletes orphaned S3 object!
    class _FailingAudit:
        def create_event(self, *args: object, **kwargs: object) -> None:
            raise RuntimeError("Simulated DB failure after S3 write")

    fe_auth = AuthorizationService().resolve_project_context(
        db_session,
        user=fe1,
        project_id=project.id,
        required_permission=Permission.EVIDENCE_READ,
    )
    failing_svc = EvidenceService(storage=mem_storage, audit_repo=_FailingAudit())  # type: ignore[arg-type]
    with pytest.raises(AppError, match="Failed to persist evidence metadata"):
        failing_svc.upload_evidence(
            db_session,
            auth=fe_auth,
            work_package_id=wp_ep.id,
            requirement_id=reqs[0].id,
            raw_bytes=jpg_bytes,
            declared_content_type="image/jpeg",
            raw_filename="comp.jpg",
            settings=day14_settings,
        )
    assert len(mem_storage.objects) == 0
    assert (
        db_session.scalar(
            select(func.count(Evidence.id)).where(Evidence.work_package_id == wp_ep.id)
        )
        == 0
    )

    # Also verify safe logging when compensating deletion itself fails
    mem_storage.fail_delete = StorageOperationError("Cleanup delete failed")
    with (
        caplog.at_level(logging.ERROR, logger="app.services.evidence_service"),
        pytest.raises(AppError, match="Failed to persist evidence metadata"),
    ):
        failing_svc.upload_evidence(
            db_session,
            auth=fe_auth,
            work_package_id=wp_ep.id,
            requirement_id=reqs[0].id,
            raw_bytes=jpg_bytes,
            declared_content_type="image/jpeg",
            raw_filename="comp2.jpg",
            settings=day14_settings,
        )
    assert "Orphaned SeaweedFS object cleanup failed" in caplog.text
    mem_storage.fail_delete = None
    mem_storage.objects.clear()

    # 5. Successful upload persists metadata, normalized EXIF-stripped JPEG, safe key, audit
    r_up = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_ep.id}/evidence",
        headers={**fe1_h, "X-Request-ID": f"up-{tag}"},
        data={"requirement_id": str(reqs[0].id)},
        files={"file": ("../../traversal/site_before.jpg", jpg_bytes, "image/jpeg")},
    )
    assert r_up.status_code == 201
    ev_json = r_up.json()["evidence"]
    ev_id = uuid.UUID(ev_json["id"])
    assert ev_json["original_filename"] == "site_before.jpg"
    assert ev_json["object_key"].startswith(f"projects/{project.id}/work-packages/{wp_ep.id}/")
    assert "traversal" not in ev_json["object_key"]
    assert ev_json["object_key"].endswith(f"/evidence/{ev_id}/original.jpg")
    assert ev_json["width"] == 20 and ev_json["height"] == 40
    stored_bytes = mem_storage.objects[ev_json["object_key"]]
    assert ev_json["sha256"] == hashlib.sha256(stored_bytes).hexdigest()
    assert ev_json["sha256"] != hashlib.sha256(jpg_bytes).hexdigest()
    assert "S3_ACCESS_KEY" not in r_up.text and "http://localhost:8333" not in r_up.text

    # 6. Authenticated download authz & integrity verification
    content_url = f"/api/v1/projects/{project.id}/evidence/{ev_id}/content"
    assert api_client.get(content_url).status_code == 401
    assert api_client.get(content_url, headers=fe2_h).status_code == 403
    assert api_client.get(content_url, headers=cs2_h).status_code == 403
    assert (
        api_client.get(
            f"/api/v1/projects/{other_project.id}/evidence/{ev_id}/content", headers=pa_h
        ).status_code
        == 404
    )
    for reader_h in (fe1_h, cs1_h, pa_h, qi_h):
        r_dl = api_client.get(content_url, headers=reader_h)
        assert r_dl.status_code == 200
        assert r_dl.content == stored_bytes
        assert r_dl.headers["cache-control"] == "private, no-store"

    # Tampered object bytes trigger SHA-256 checksum mismatch -> 409 (never 200!)
    mem_storage.objects[ev_json["object_key"]] = b"\xff\xd8\xffCORRUPTED"
    r_mismatch = api_client.get(content_url, headers=qi_h)
    assert (
        r_mismatch.status_code == 409
        and r_mismatch.json()["error"]["code"] == "EVIDENCE_CHECKSUM_MISMATCH"
    )

    # Missing object triggers explicit storage error -> 502 (never 200!)
    del mem_storage.objects[ev_json["object_key"]]
    r_missing = api_client.get(content_url, headers=qi_h)
    assert (
        r_missing.status_code == 502
        and r_missing.json()["error"]["code"] == "EVIDENCE_OBJECT_MISSING"
    )


# ---------------------------------------------------------------------------
# C. Checklist Completeness, Inspection Gate, Audit & Concurrency Tests
# ---------------------------------------------------------------------------


def test_checklist_completion_gate_idempotency_and_failure_modes(
    api_client: TestClient,
    db_session: Session,
    day14_settings: Settings,
    mem_storage: InMemoryEvidenceStorage,
) -> None:
    tag = uuid.uuid4().hex[:8]
    pa = _seed_user(db_session, day14_settings, email=f"pa-gate-{tag}@ex.com", name="PA")
    cs = _seed_user(db_session, day14_settings, email=f"cs-gate-{tag}@ex.com", name="CS")
    fe = _seed_user(db_session, day14_settings, email=f"fe-gate-{tag}@ex.com", name="FE")
    qi = _seed_user(db_session, day14_settings, email=f"qi-gate-{tag}@ex.com", name="QI")

    project = _seed_project(db_session, name=f"GateProj-{tag}", creator=pa)
    c1 = _seed_contractor(db_session, project=project, name=f"C1-{tag}", added_by=pa)
    _assign_role(db_session, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
    _assign_role(
        db_session,
        user=cs,
        project=project,
        role_code=RoleCode.CONTRACTOR_SUPERVISOR,
        contractor=c1,
    )
    _assign_role(
        db_session, user=fe, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
    )
    _assign_role(db_session, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)

    z1 = _seed_zone(db_session, project=project, creator=pa, name="Gate Zone")
    restore = _activity_by_code(db_session, "ROAD_RESTORATION")
    unconf_activity = ActivityType(
        project_id=project.id,
        code=f"UNCONF_ACT_{tag}".upper(),
        name="Unconfigured Test Activity",
        is_active=True,
    )
    db_session.add(unconf_activity)
    db_session.flush()

    # Add optional requirement to ROAD_RESTORATION (should NOT block submission!)
    opt_req = EvidenceRequirement(
        activity_type_id=restore.id,
        code=f"OPT-NOTE-{tag}",
        label="Optional panoramic view",
        is_required=False,
        display_order=10,
        is_active=True,
    )
    db_session.add(opt_req)
    db_session.flush()

    wp_restore = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=restore,
        creator=cs,
        title="RestoreGate",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe,
    )
    wp_other = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=restore,
        creator=cs,
        title="OtherRestoreWP",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe,
    )
    wp_unconfigured = _seed_wp(
        db_session,
        project=project,
        contractor=c1,
        zone=z1,
        activity=unconf_activity,
        creator=cs,
        title="UnconfiguredCustomWP",
        status_value="EVIDENCE_PENDING",
        assigned_engineer=fe,
    )
    db_session.commit()

    fe_h = _login_headers(api_client, email=fe.email)
    cs_h = _login_headers(api_client, email=cs.email)
    pa_h = _login_headers(api_client, email=pa.email)
    qi_h = _login_headers(api_client, email=qi.email)

    # 1. Absent mandatory checklist fails closed (custom activity has 0 mandatory requirements)
    r_unconf = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_unconfigured.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert (
        r_unconf.status_code == 409
        and r_unconf.json()["error"]["code"] == "CHECKLIST_NOT_CONFIGURED"
    )
    r_cl_unconf = api_client.get(
        f"/api/v1/projects/{project.id}/work-packages/{wp_unconfigured.id}/evidence/checklist",
        headers=fe_h,
    )
    assert r_cl_unconf.json()["is_checklist_configured"] is False
    assert r_cl_unconf.json()["is_complete"] is False

    # 2. Upload all 3 mandatory reqs on wp_other -> verify wp_restore remains 0/3!
    png_bytes = _make_png_rgba_bytes()
    reqs = list(
        db_session.scalars(
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == restore.id,
                EvidenceRequirement.is_required.is_(True),
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc())
        )
    )
    assert len(reqs) == 3
    for req in reqs:
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/work-packages/{wp_other.id}/evidence",
                headers=fe_h,
                data={"requirement_id": str(req.id)},
                files={"file": ("o.png", png_bytes, "image/png")},
            ).status_code
            == 201
        )

    # wp_restore still 0/3 -> submit fails 409 with all 3 missing requirement IDs
    r_inc_all = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert (
        r_inc_all.status_code == 409
        and r_inc_all.json()["error"]["code"] == "EVIDENCE_CHECKLIST_INCOMPLETE"
    )
    assert len(r_inc_all.json()["error"]["details"]) == 3

    # Upload 2 of 3 mandatory items for wp_restore -> still blocked (missing 3rd!)
    uploaded_keys: list[str] = []
    for req in reqs[:2]:
        r_u = api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/evidence",
            headers=fe_h,
            data={"requirement_id": str(req.id)},
            files={"file": ("p.png", png_bytes, "image/png")},
        )
        assert r_u.status_code == 201
        uploaded_keys.append(r_u.json()["evidence"]["object_key"])

    r_inc_one = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert (
        r_inc_one.status_code == 409
        and r_inc_one.json()["error"]["code"] == "EVIDENCE_CHECKLIST_INCOMPLETE"
    )
    assert [d["requirement_id"] for d in r_inc_one.json()["error"]["details"]] == [str(reqs[2].id)]

    # Failed submission left status in EVIDENCE_PENDING and 0 inspection audits
    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_restore.id).status == "EVIDENCE_PENDING"  # type: ignore[union-attr]
    assert (
        db_session.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(wp_restore.id),
                AuditEvent.action == "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            )
        )
        == 0
    )

    # Upload 3rd mandatory item (leaving opt_req EMPTY)
    r_u3 = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/evidence",
        headers=fe_h,
        data={"requirement_id": str(reqs[2].id)},
        files={"file": ("p3.png", png_bytes, "image/png")},
    )
    assert r_u3.status_code == 201
    third_key = r_u3.json()["evidence"]["object_key"]
    assert r_u3.json()["checklist"]["is_complete"] is True
    assert r_u3.json()["checklist"]["completeness_percent"] == 100

    # Tamper or remove 3rd object in storage -> submit MUST reject with integrity/missing error!
    saved_3rd = mem_storage.objects[third_key]
    mem_storage.objects[third_key] = b"\x89PNG\r\n\x1a\nTAMPERED"
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
            headers=fe_h,
        ).json()["error"]["code"]
        == "EVIDENCE_CHECKSUM_MISMATCH"
    )
    del mem_storage.objects[third_key]
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
            headers=fe_h,
        ).json()["error"]["code"]
        == "EVIDENCE_OBJECT_MISSING"
    )
    mem_storage.objects[third_key] = saved_3rd

    # Non-FE roles cannot submit for inspection
    for h in (cs_h, pa_h, qi_h):
        assert (
            api_client.post(
                f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
                headers=h,
            ).status_code
            == 403
        )

    # Valid submission with optional req unsatisfied succeeds cleanly -> UNDER_INSPECTION!
    r_sub = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
        headers={**fe_h, "X-Request-ID": f"insp-{tag}"},
    )
    assert r_sub.status_code == 200
    sub_body = r_sub.json()
    assert sub_body["previous_status"] == "EVIDENCE_PENDING"
    assert sub_body["status"] == "UNDER_INSPECTION"
    assert sub_body["mutation_status"] == "SUBMITTED_FOR_INSPECTION"
    assert sub_body["completeness_percent"] == 100

    # Upload blocked once UNDER_INSPECTION
    assert (
        api_client.post(
            f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/evidence",
            headers=fe_h,
            data={"requirement_id": str(reqs[0].id)},
            files={"file": ("late.png", png_bytes, "image/png")},
        ).status_code
        == 409
    )

    # Repeated submit-for-inspection returns UNCHANGED without duplicate audit
    r_rep = api_client.post(
        f"/api/v1/projects/{project.id}/work-packages/{wp_restore.id}/submit-for-inspection",
        headers=fe_h,
    )
    assert r_rep.status_code == 200 and r_rep.json()["mutation_status"] == "UNCHANGED"

    db_session.expire_all()
    assert db_session.get(WorkPackage, wp_restore.id).status == "UNDER_INSPECTION"  # type: ignore[union-attr]
    assert (
        db_session.scalar(
            select(func.count(AuditEvent.id)).where(
                AuditEvent.project_id == project.id,
                AuditEvent.entity_id == str(wp_restore.id),
                AuditEvent.action == "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            )
        )
        == 1
    )
    # Scope boundaries: zero AI findings or human decisions fabricated
    assert (
        db_session.scalar(
            select(func.count(AIFinding.id)).where(
                AIFinding.evidence_id.in_(
                    select(Evidence.id).where(Evidence.work_package_id == wp_restore.id)
                )
            )
        )
        == 0
    )
    assert (
        db_session.scalar(
            select(func.count(HumanDecision.id)).where(
                HumanDecision.work_package_id == wp_restore.id
            )
        )
        == 0
    )


# ---------------------------------------------------------------------------
# D. Multi-Thread Concurrency & Live Private SeaweedFS Runtime Integration
# ---------------------------------------------------------------------------


def test_concurrent_evidence_upload_vs_submit_and_live_seaweedfs_roundtrip(
    day14_settings: Settings,
) -> None:
    """Verify real SeaweedFS private bucket upload/download/privacy + concurrent locking."""
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    live_storage = SeaweedFSStorageClient(day14_settings)
    live_storage.ensure_bucket_exists()

    tag = uuid.uuid4().hex[:8]
    created_project_id: uuid.UUID | None = None
    created_contractor_id: uuid.UUID | None = None
    created_user_ids: list[uuid.UUID] = []
    created_object_keys: list[str] = []

    try:
        with SessionLocal() as setup:
            pa = _seed_user(setup, day14_settings, email=f"s3-pa-{tag}@ex.com", name="PA")
            fe = _seed_user(setup, day14_settings, email=f"s3-fe-{tag}@ex.com", name="FE")
            qi = _seed_user(setup, day14_settings, email=f"s3-qi-{tag}@ex.com", name="QI")
            created_user_ids = [pa.id, fe.id, qi.id]

            project = _seed_project(setup, name=f"LiveS3-{tag}", creator=pa)
            created_project_id = project.id
            c1 = _seed_contractor(setup, project=project, name=f"C1-{tag}", added_by=pa)
            created_contractor_id = c1.id
            _assign_role(setup, user=pa, project=project, role_code=RoleCode.PROJECT_ADMINISTRATOR)
            _assign_role(
                setup, user=fe, project=project, role_code=RoleCode.FIELD_ENGINEER, contractor=c1
            )
            _assign_role(setup, user=qi, project=project, role_code=RoleCode.QUALITY_INSPECTOR)
            z1 = _seed_zone(setup, project=project, creator=pa, name="Live S3 Zone")
            restore = _activity_by_code(setup, "ROAD_RESTORATION")
            reqs = list(
                setup.scalars(
                    select(EvidenceRequirement)
                    .where(
                        EvidenceRequirement.activity_type_id == restore.id,
                        EvidenceRequirement.is_required.is_(True),
                        EvidenceRequirement.is_active.is_(True),
                    )
                    .order_by(EvidenceRequirement.display_order.asc())
                )
            )
            wp = _seed_wp(
                setup,
                project=project,
                contractor=c1,
                zone=z1,
                activity=restore,
                creator=pa,
                title="LiveS3WP",
                status_value="EVIDENCE_PENDING",
                assigned_engineer=fe,
            )
            setup.commit()
            project_id, wp_id, fe_id, qi_id = project.id, wp.id, fe.id, qi.id
            req_ids = [r.id for r in reqs]

        # Seed first 2 mandatory items cleanly against live SeaweedFS S3
        svc = EvidenceService(storage=live_storage)
        authz = AuthorizationService()
        jpg_data = _make_jpeg_bytes(orientation=6, artist="LiveS3StripMe")
        png_data = _make_png_rgba_bytes()

        with SessionLocal() as s:
            fe_user = s.get(User, fe_id)
            assert fe_user is not None
            fe_ctx = authz.resolve_project_context(s, user=fe_user, project_id=project_id)
            for rid in req_ids[:2]:
                res = svc.upload_evidence(
                    s,
                    auth=fe_ctx,
                    work_package_id=wp_id,
                    requirement_id=rid,
                    raw_bytes=jpg_data,
                    declared_content_type="image/jpeg",
                    raw_filename="live.jpg",
                    settings=day14_settings,
                )
                created_object_keys.append(res.evidence.object_key)

        # Race 3rd upload vs submit-for-inspection concurrently!
        barrier = threading.Barrier(2)

        def _do_upload_3() -> tuple[str, str]:
            local_svc = EvidenceService(storage=live_storage)
            with SessionLocal() as s:
                user = s.get(User, fe_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier.wait()
                try:
                    out = local_svc.upload_evidence(
                        s,
                        auth=ctx,
                        work_package_id=wp_id,
                        requirement_id=req_ids[2],
                        raw_bytes=png_data,
                        declared_content_type="image/png",
                        raw_filename="live3.png",
                        settings=day14_settings,
                    )
                    created_object_keys.append(out.evidence.object_key)
                    return ("OK", out.evidence.sha256)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        def _do_submit() -> tuple[str, str]:
            local_svc = EvidenceService(storage=live_storage)
            with SessionLocal() as s:
                user = s.get(User, fe_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                barrier.wait()
                try:
                    out = local_svc.submit_for_inspection(s, auth=ctx, work_package_id=wp_id)
                    return ("OK", out.status)
                except Exception as exc:  # noqa: BLE001
                    s.rollback()
                    return ("ERR", getattr(exc, "code", type(exc).__name__))

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_up = pool.submit(_do_upload_3)
            f_sub = pool.submit(_do_submit)
            up_out = f_up.result(timeout=30)
            sub_out = f_sub.result(timeout=30)

        # If submit went first: submit failed 409 INCOMPLETE while upload3 succeeded.
        # If upload3 went first: BOTH succeeded; never UNDER_INSPECTION without upload3.
        assert up_out[0] == "OK"
        if sub_out[0] == "ERR":
            assert sub_out == ("ERR", "EVIDENCE_CHECKLIST_INCOMPLETE")
            # Now finish submitting cleanly
            with SessionLocal() as s:
                user = s.get(User, fe_id)
                assert user is not None
                ctx = authz.resolve_project_context(s, user=user, project_id=project_id)
                final_sub = svc.submit_for_inspection(s, auth=ctx, work_package_id=wp_id)
                assert final_sub.status == "UNDER_INSPECTION"
        else:
            assert sub_out == ("OK", "UNDER_INSPECTION")

        # Verify bucket stays private (unauthenticated direct HTTP fetch fails with 401/403!)
        test_key = created_object_keys[0]
        endpoint = resolve_s3_connection_params(day14_settings)[0].rstrip("/")
        direct_s3_url = f"{endpoint}/{live_storage.bucket_name}/{test_key}"
        with pytest.raises(urllib.error.HTTPError) as http_exc:
            urllib.request.urlopen(direct_s3_url, timeout=5)
        assert http_exc.value.code in (401, 403)

        # Verify authorized QUALITY_INSPECTOR download passes SHA-256 check via live SeaweedFS
        with SessionLocal() as s:
            qi_user = s.get(User, qi_id)
            assert qi_user is not None
            qi_ctx = authz.resolve_project_context(s, user=qi_user, project_id=project_id)
            ev_row = s.scalar(select(Evidence).where(Evidence.work_package_id == wp_id).limit(1))
            assert ev_row is not None
            dl_bytes, dl_mime, _, dl_sha = svc.download_evidence_content(
                s, auth=qi_ctx, evidence_id=ev_row.id
            )
            assert hashlib.sha256(dl_bytes).hexdigest() == dl_sha == ev_row.sha256
            assert dl_mime == ev_row.content_type
    finally:
        for obj_key in created_object_keys:
            with contextlib.suppress(Exception):
                live_storage.delete_object(object_key=obj_key)
        with SessionLocal() as cleanup:
            if created_project_id is not None:
                wp_ids = select(WorkPackage.id).where(WorkPackage.project_id == created_project_id)
                cleanup.execute(delete(Evidence).where(Evidence.work_package_id.in_(wp_ids)))
                cleanup.execute(
                    delete(EvidenceSubmission).where(EvidenceSubmission.work_package_id.in_(wp_ids))
                )
                cleanup.execute(
                    delete(Reservation).where(Reservation.project_id == created_project_id)
                )
                cleanup.execute(
                    delete(WorkPackage).where(WorkPackage.project_id == created_project_id)
                )
                cleanup.execute(delete(WorkZone).where(WorkZone.project_id == created_project_id))
                cleanup.commit()
                delete_test_audit_events(
                    project_id=created_project_id,
                    user_ids=created_user_ids,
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
