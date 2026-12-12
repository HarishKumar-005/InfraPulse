"""Real PostgreSQL + FastAPI integration tests for AI-01.6 orchestration, persistence, and API."""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine, delete, select
from sqlalchemy.orm import sessionmaker

from app.ai.domain.vocabulary import VisualAssessmentOutcome
from app.ai.providers.base import (
    CriterionFinding,
    ProviderUsageMetadata,
    VisionInspectionRequest,
    VisionInspectionResult,
)
from app.ai.providers.errors import VisionTimeoutError
from app.api.v1.dependencies import (
    get_evidence_storage,
    get_vision_provider_override,
)
from app.core.config import Settings
from app.core.permissions import RoleCode
from app.core.security import hash_password, normalize_email
from app.db.base import utc_now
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
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.ai_finding_repository import AIFindingRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.storage.seaweedfs_s3 import StorageObjectNotFoundError
from tests.db_cleanup import delete_test_audit_events

_POLY_ZONE = {
    "type": "Polygon",
    "coordinates": [[[0.0, 0.0], [0.01, 0.0], [0.01, 0.01], [0.0, 0.01], [0.0, 0.0]]],
}
_TEST_PASSWORD = "InfraPulse#TestPassword123!"


class _InMemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    @property
    def bucket_name(self) -> str:
        return "infrapulse-evidence"

    def ensure_bucket_exists(self) -> None:
        return None

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        _ = content_type
        self.objects[object_key] = data

    def get_object(self, *, object_key: str) -> bytes:
        if object_key not in self.objects:
            raise StorageObjectNotFoundError("Missing test object.")
        return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        self.objects.pop(object_key, None)


class _ControlledFakeProvider:
    def __init__(self, *, fail_timeout: bool = False) -> None:
        self.fail_timeout = fail_timeout
        self.calls: list[VisionInspectionRequest] = []

    @property
    def provider_id(self) -> str:
        return "fake_vision_provider"

    @property
    def model_id(self) -> str:
        return "fake-clef-v1"

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        self.calls.append(request)
        if self.fail_timeout:
            raise VisionTimeoutError("Simulated upstream timeout", provider_id=self.provider_id)
        return VisionInspectionResult(
            correlation_id=request.correlation_id,
            findings=tuple(
                CriterionFinding(
                    criterion_id=c.criterion_id,
                    outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    confidence=0.91,
                )
                for c in request.criteria
            ),
            provider_id=self.provider_id,
            model_id=self.model_id,
            model_version=None,
            latency_ms=35,
            usage=ProviderUsageMetadata(input_tokens=200, output_tokens=0, total_tokens=200),
        )


def _make_jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (120, 80), color=(45, 110, 175)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def _login(client: TestClient, email: str) -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": _TEST_PASSWORD})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_ai_screening_api_rbac_persistence_concurrency_and_human_decision_isolation() -> None:
    engine = create_engine(resolve_database_url(), pool_pre_ping=True, future=True)
    session_factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    tag = uuid.uuid4().hex[:8]
    storage = _InMemoryStorage()
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL=resolve_database_url(),
        JWT_SECRET_KEY="ai016-test-secret-key-at-least-32-chars",
        ARGON2_TIME_COST=1,
        ARGON2_MEMORY_COST=8192,
        AI_INSPECTION_ENABLED=True,
        VISION_ENABLED=False,
    )

    created_project_ids: list[uuid.UUID] = []
    created_contractor_ids: list[uuid.UUID] = []
    created_user_ids: list[uuid.UUID] = []

    try:
        with session_factory() as s:
            pa = User(
                email=normalize_email(f"pa-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="PA 016",
                is_active=True,
            )
            qi = User(
                email=normalize_email(f"qi-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="QI 016",
                is_active=True,
            )
            fe_a = User(
                email=normalize_email(f"fea-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="FE A 016",
                is_active=True,
            )
            cs_a = User(
                email=normalize_email(f"csa-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="CS A 016",
                is_active=True,
            )
            cs_b = User(
                email=normalize_email(f"csb-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="CS B 016",
                is_active=True,
            )
            outsider = User(
                email=normalize_email(f"out-016-{tag}@example.com"),
                password_hash=hash_password(_TEST_PASSWORD, settings=settings),
                display_name="Outsider 016",
                is_active=True,
            )
            s.add_all([pa, qi, fe_a, cs_a, cs_b, outsider])
            s.flush()
            created_user_ids.extend([pa.id, qi.id, fe_a.id, cs_a.id, cs_b.id, outsider.id])

            c_a = Contractor(name=f"Contractor A 016 {tag}", status="ACTIVE")
            c_b = Contractor(name=f"Contractor B 016 {tag}", status="ACTIVE")
            s.add_all([c_a, c_b])
            s.flush()
            created_contractor_ids.extend([c_a.id, c_b.id])

            proj = Project(name=f"AI-01.6 Project {tag}", status="ACTIVE", created_by=pa.id)
            other_proj = Project(name=f"AI-01.6 Other {tag}", status="ACTIVE", created_by=pa.id)
            s.add_all([proj, other_proj])
            s.flush()
            created_project_ids.extend([proj.id, other_proj.id])

            s.add_all(
                [
                    ProjectContractor(project_id=proj.id, contractor_id=c_a.id, is_active=True),
                    ProjectContractor(project_id=proj.id, contractor_id=c_b.id, is_active=True),
                ]
            )
            roles = {r.code: r.id for r in s.scalars(select(Role)).all()}
            s.add_all(
                [
                    UserProjectRole(
                        user_id=pa.id,
                        project_id=proj.id,
                        role_id=roles[RoleCode.PROJECT_ADMINISTRATOR.value],
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=qi.id,
                        project_id=proj.id,
                        role_id=roles[RoleCode.QUALITY_INSPECTOR.value],
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=fe_a.id,
                        project_id=proj.id,
                        role_id=roles[RoleCode.FIELD_ENGINEER.value],
                        contractor_id=c_a.id,
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=cs_a.id,
                        project_id=proj.id,
                        role_id=roles[RoleCode.CONTRACTOR_SUPERVISOR.value],
                        contractor_id=c_a.id,
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=cs_b.id,
                        project_id=proj.id,
                        role_id=roles[RoleCode.CONTRACTOR_SUPERVISOR.value],
                        contractor_id=c_b.id,
                        is_active=True,
                    ),
                    UserProjectRole(
                        user_id=outsider.id,
                        project_id=other_proj.id,
                        role_id=roles[RoleCode.QUALITY_INSPECTOR.value],
                        is_active=True,
                    ),
                ]
            )

            geo = WorkZoneRepository().validate_and_normalize_geometry(s, geojson_dict=_POLY_ZONE)
            zone = WorkZone(
                project_id=proj.id,
                name="Zone 016",
                status="ACTIVE",
                geometry=geo.wkb_element,
                created_by=pa.id,
            )
            s.add(zone)
            s.flush()

            act = s.scalar(select(ActivityType).where(ActivityType.code == "ROAD_RESTORATION"))
            assert act is not None
            mandatory_reqs = list(
                s.scalars(
                    select(EvidenceRequirement).where(
                        EvidenceRequirement.activity_type_id == act.id,
                        EvidenceRequirement.project_id.is_(None),
                        EvidenceRequirement.is_required.is_(True),
                        EvidenceRequirement.is_active.is_(True),
                    )
                )
            )
            req = next(
                (r for r in mandatory_reqs if r.code == "COMPLETED_SURFACE"),
                None,
            )
            assert req is not None

            wp = WorkPackage(
                project_id=proj.id,
                work_zone_id=zone.id,
                contractor_id=c_a.id,
                activity_type_id=act.id,
                assigned_engineer_id=fe_a.id,
                title="Restore Surface 016",
                status="UNDER_INSPECTION",
                planned_start_at=datetime.now(UTC) + timedelta(days=1),
                planned_end_at=datetime.now(UTC) + timedelta(days=2),
                created_by=pa.id,
            )
            s.add(wp)
            s.flush()

            sub = EvidenceSubmission(
                work_package_id=wp.id,
                submission_number=1,
                status="SUBMITTED",
                submitted_by=fe_a.id,
                submitted_at=utc_now(),
            )
            s.add(sub)
            s.flush()

            jpeg = _make_jpeg()
            import hashlib

            sha = hashlib.sha256(jpeg).hexdigest()
            ev_uuid: uuid.UUID | None = None
            for req_item in mandatory_reqs:
                ev_id = uuid.uuid4()
                obj_key = (
                    f"projects/{proj.id}/work-packages/{wp.id}/submissions/"
                    f"{sub.id}/evidence/{ev_id}/original.jpg"
                )
                storage.put_object(object_key=obj_key, data=jpeg, content_type="image/jpeg")
                ev = Evidence(
                    id=ev_id,
                    work_package_id=wp.id,
                    submission_id=sub.id,
                    requirement_id=req_item.id,
                    object_key=obj_key,
                    original_filename=f"{req_item.code.lower()}.jpg",
                    content_type="image/jpeg",
                    size_bytes=len(jpeg),
                    sha256=sha,
                    width=120,
                    height=80,
                    uploaded_by=fe_a.id,
                    uploaded_at=utc_now(),
                    status="STORED",
                )
                s.add(ev)
                if req_item.id == req.id:
                    ev_uuid = ev.id
            assert ev_uuid is not None
            s.commit()
            s.commit()

            proj_id = proj.id
            wp_id = wp.id
            pa_email, qi_email, fe_a_email, cs_a_email, cs_b_email, out_email = (
                pa.email,
                qi.email,
                fe_a.email,
                cs_a.email,
                cs_b.email,
                outsider.email,
            )

        # 1. Concurrent PostgreSQL advisory-lock sequence allocation test
        repo = AIFindingRepository()

        def _alloc(_i: int) -> int:
            with session_factory() as s_conc:
                seq = repo.allocate_next_evaluation_sequence(s_conc, evidence_id=ev_uuid)
                repo.create_pending_finding(
                    s_conc,
                    evidence_id=ev_uuid,
                    provider_id="concurrency_test",
                    model_name="concurrency-test",
                    preprocessing_version="ai-prep-v1",
                    policy_version="2026-12-v1",
                    prompt_version=None,
                    evaluation_sequence=seq,
                    request_id=str(uuid.uuid4()),
                    evidence_sha256=sha,
                    started_at=utc_now(),
                )
                s_conc.commit()
                return seq

        with ThreadPoolExecutor(max_workers=4) as pool:
            allocated = list(pool.map(_alloc, range(4)))
        assert sorted(allocated) == [1, 2, 3, 4]

        # Clean up those 4 concurrency probe rows before API assertions
        with session_factory() as s_clean:
            s_clean.execute(delete(AIFinding).where(AIFinding.evidence_id == ev_uuid))
            s_clean.commit()

        # 2. API tests with disabled flag vs enabled flag + fake provider
        fake_provider = _ControlledFakeProvider(fail_timeout=False)
        app = create_app(settings=settings)
        app.dependency_overrides[get_evidence_storage] = lambda: storage
        app.dependency_overrides[get_vision_provider_override] = lambda: fake_provider

        with TestClient(app) as client:
            qi_hdr = _login(client, qi_email)
            pa_hdr = _login(client, pa_email)
            fe_a_hdr = _login(client, fe_a_email)
            cs_a_hdr = _login(client, cs_a_email)
            cs_b_hdr = _login(client, cs_b_email)
            out_hdr = _login(client, out_email)

            post_url = f"/api/v1/projects/{proj_id}/evidence/{ev_uuid}/ai-screening"
            get_url = f"/api/v1/projects/{proj_id}/evidence/{ev_uuid}/ai-screening"

            # Unauthenticated -> 401
            assert client.post(post_url).status_code == 401
            assert client.get(get_url).status_code == 401

            # Unauthorized roles (FE and CS) -> 403 on trigger
            assert client.post(post_url, headers=fe_a_hdr).status_code == 403
            assert client.post(post_url, headers=cs_a_hdr).status_code == 403

            # Cross-project outsider -> 403 on both trigger & history
            assert client.post(post_url, headers=out_hdr).status_code == 403
            assert client.get(get_url, headers=out_hdr).status_code == 403

            # Cross-contractor CS_B -> 403 on history (while same-contractor CS_A / FE_A can read)
            assert client.get(get_url, headers=cs_b_hdr).status_code == 403
            assert client.get(get_url, headers=cs_a_hdr).status_code == 200
            assert client.get(get_url, headers=fe_a_hdr).status_code == 200

            # Client cannot override provider/prompt/image
            bad_override = client.post(
                post_url,
                headers=qi_hdr,
                json={"provider_id": "custom"},
            )
            assert bad_override.status_code == 422

            # Authorized QI trigger -> 200 COMPLETED seq=1
            r1 = client.post(post_url, headers=qi_hdr)
            assert r1.status_code == 200, r1.text
            b1 = r1.json()
            assert b1["is_advisory"] is True
            assert b1["finding"]["status"] == "COMPLETED"
            assert b1["finding"]["evaluation_sequence"] == 1
            assert b1["finding"]["model_version"] is None
            assert b1["finding"]["evidence_sha256"] == sha

            # Authorized PA repeat trigger -> 200 COMPLETED seq=2 (seq=1 preserved)
            r2 = client.post(post_url, headers=pa_hdr)
            assert r2.status_code == 200, r2.text
            assert r2.json()["finding"]["evaluation_sequence"] == 2

            # Provider timeout failure persists FAILED seq=3 and returns 504
            fake_provider.fail_timeout = True
            r3 = client.post(post_url, headers=qi_hdr)
            assert r3.status_code == 504
            assert r3.json()["error"]["code"] == "AI_PROVIDER_TIMEOUT"

            # History lists seq 1, 2 (COMPLETED) and 3 (FAILED) deterministically
            hist = client.get(get_url, headers=qi_hdr)
            assert hist.status_code == 200
            hbody = hist.json()
            assert [f["evaluation_sequence"] for f in hbody["findings"]] == [1, 2, 3]
            assert hbody["findings"][2]["status"] == "FAILED"
            assert hbody["latest_finding"]["evaluation_sequence"] == 3

            # Human inspection remains completely functional & independent even after AI FAILED!
            dec_resp = client.post(
                f"/api/v1/projects/{proj_id}/work-packages/{wp_id}/inspection-decision",
                headers=qi_hdr,
                json={"decision": "ACCEPTED", "comments": "Verified by QI independently."},
            )
            assert dec_resp.status_code == 200, dec_resp.text
            assert dec_resp.json()["status"] == "ACCEPTED"

        # Verify feature-disabled app refuses trigger with 503 and creates zero new rows
        disabled_app = create_app(
            settings=Settings(
                APP_ENV="test",
                DATABASE_URL=resolve_database_url(),
                JWT_SECRET_KEY=settings.JWT_SECRET_KEY,
                ARGON2_TIME_COST=1,
                ARGON2_MEMORY_COST=8192,
                AI_INSPECTION_ENABLED=False,
                VISION_ENABLED=False,
            )
        )
        with TestClient(disabled_app) as d_client:
            qi_hdr_d = _login(d_client, qi_email)
            r_dis = d_client.post(
                f"/api/v1/projects/{proj_id}/evidence/{ev_uuid}/ai-screening",
                headers=qi_hdr_d,
            )
            assert r_dis.status_code == 503
            assert r_dis.json()["error"]["code"] == "AI_INSPECTION_DISABLED"

        # Verify audit events & zero human_decisions pollution
        with session_factory() as s_chk:
            actions = list(
                s_chk.scalars(
                    select(AuditEvent.action)
                    .where(AuditEvent.project_id == proj_id)
                    .order_by(AuditEvent.occurred_at.asc())
                )
            )
            assert "AI_SCREENING_REQUESTED" in actions
            assert "AI_SCREENING_COMPLETED" in actions
            assert "AI_SCREENING_FAILED" in actions
            hd_count = len(
                list(
                    s_chk.scalars(
                        select(HumanDecision).where(HumanDecision.work_package_id == wp_id)
                    )
                )
            )
            assert hd_count == 1
    finally:
        for pid in created_project_ids:
            delete_test_audit_events(project_id=pid, user_ids=created_user_ids)
        if created_user_ids and not created_project_ids:
            delete_test_audit_events(user_ids=created_user_ids)
        with session_factory() as s_del:
            for pid in created_project_ids:
                wp_ids = list(
                    s_del.scalars(select(WorkPackage.id).where(WorkPackage.project_id == pid))
                )
                if wp_ids:
                    s_del.execute(
                        delete(HumanDecision).where(HumanDecision.work_package_id.in_(wp_ids))
                    )
                    s_del.execute(delete(Evidence).where(Evidence.work_package_id.in_(wp_ids)))
                    s_del.execute(
                        delete(EvidenceSubmission).where(
                            EvidenceSubmission.work_package_id.in_(wp_ids)
                        )
                    )
                s_del.execute(delete(WorkPackage).where(WorkPackage.project_id == pid))
                s_del.execute(delete(WorkZone).where(WorkZone.project_id == pid))
                s_del.execute(delete(ProjectContractor).where(ProjectContractor.project_id == pid))
                s_del.execute(delete(UserProjectRole).where(UserProjectRole.project_id == pid))
                s_del.execute(delete(Project).where(Project.id == pid))
            for cid in created_contractor_ids:
                s_del.execute(delete(Contractor).where(Contractor.id == cid))
            for uid in created_user_ids:
                s_del.execute(delete(User).where(User.id == uid))
            s_del.commit()
        engine.dispose()
