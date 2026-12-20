"""Isolated unit tests for AI-01.6 orchestration, lifecycle, provider DI, and RBAC rules.

Runs cleanly with ``--noconftest`` (no live PostgreSQL, SeaweedFS, or Cloudflare API).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from datetime import datetime
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from google.genai.decisions import ChoiceAnswer, CreateDecisionResponse
from google.genai.interactions import Usage
from PIL import Image
from pydantic import ValidationError

from app.ai.domain.vocabulary import AIExecutionStatus, VisualAssessmentOutcome
from app.ai.infrastructure.context_assembler import EvidenceInspectionPreparer
from app.ai.infrastructure.errors import (
    EvidenceIntegrityError,
    UnsupportedInspectionContextError,
)
from app.ai.providers.base import (
    CriterionFinding,
    ProviderUsageMetadata,
    VisionInspectionRequest,
    VisionInspectionResult,
    VisionProvider,
)
from app.ai.providers.errors import (
    VisionInvalidResponseError,
    VisionProviderUnavailableError,
    VisionTimeoutError,
)
from app.ai.providers.factory import build_vision_provider
from app.ai.services.inspection_service import AIInspectionService
from app.api.v1.dependencies import (
    get_ai_inspection_service,
    get_authorization_service,
    get_current_user,
    get_db_session,
    get_gemini_client,
)
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext, RoleCode, get_role_permissions
from app.db.base import utc_now
from app.main import create_app
from app.models.ai_finding import AIFinding
from app.schemas.ai_inspection import AIScreeningTriggerRequest
from app.services.authorization_service import AuthorizationService
from app.storage.seaweedfs_s3 import StorageObjectNotFoundError


def _make_jpeg_bytes() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 48), color=(90, 120, 150)).save(buf, format="JPEG", quality=90)
    return buf.getvalue()


class _FakeStorage:
    def __init__(self, initial: dict[str, bytes] | None = None) -> None:
        self.objects = dict(initial or {})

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
            raise StorageObjectNotFoundError("Object not found.")
        return self.objects[object_key]

    def head_object(self, *, object_key: str) -> int:
        return len(self.get_object(object_key=object_key))

    def delete_object(self, *, object_key: str) -> None:
        self.objects.pop(object_key, None)


class _FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0
        self.in_tx = False

    def mark_active(self) -> None:
        self.in_tx = True

    def commit(self) -> None:
        self.commits += 1
        self.in_tx = False

    def rollback(self) -> None:
        self.rollbacks += 1
        self.in_tx = False


class _InMemoryAIFindingRepo:
    def __init__(self) -> None:
        self.rows: dict[uuid.UUID, AIFinding] = {}

    def allocate_next_evaluation_sequence(
        self,
        session: _FakeSession,
        *,
        evidence_id: uuid.UUID,
    ) -> int:
        session.mark_active()
        seqs = [
            r.evaluation_sequence or 0
            for r in self.rows.values()
            if r.evidence_id == evidence_id
        ]
        return (max(seqs) if seqs else 0) + 1

    def create_pending_finding(
        self,
        session: _FakeSession,
        *,
        evidence_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        preprocessing_version: str,
        policy_version: str,
        prompt_version: str | None,
        evaluation_sequence: int,
        request_id: str,
        evidence_sha256: str | None,
        started_at: datetime,
    ) -> AIFinding:
        session.mark_active()
        row = AIFinding(
            id=uuid.uuid4(),
            evidence_id=evidence_id,
            provider_id=provider_id,
            model_name=model_name,
            model_version=None,
            preprocessing_version=preprocessing_version,
            policy_version=policy_version,
            prompt_version=prompt_version,
            status=AIExecutionStatus.PENDING.value,
            evaluation_sequence=evaluation_sequence,
            request_id=request_id,
            evidence_sha256=evidence_sha256,
            detections_json=None,
            criterion_findings_json=None,
            latency_ms=None,
            usage_json=None,
            error_code=None,
            error_message=None,
            started_at=started_at,
            completed_at=None,
            created_at=utc_now(),
        )
        self.rows[row.id] = row
        return row

    def get_by_id(self, session: _FakeSession, *, finding_id: uuid.UUID) -> AIFinding | None:
        session.mark_active()
        return self.rows.get(finding_id)

    def mark_completed(
        self,
        session: _FakeSession,
        *,
        finding_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        model_version: str | None,
        policy_version: str,
        prompt_version: str | None,
        criterion_findings_json: list[dict[str, Any]],
        latency_ms: int | None,
        usage_json: dict[str, Any] | None,
        completed_at: datetime,
    ) -> AIFinding:
        session.mark_active()
        row = self.rows[finding_id]
        row.status = AIExecutionStatus.COMPLETED.value
        row.provider_id = provider_id
        row.model_name = model_name
        row.model_version = model_version
        row.policy_version = policy_version
        row.prompt_version = prompt_version
        row.criterion_findings_json = criterion_findings_json
        row.latency_ms = latency_ms
        row.usage_json = usage_json
        row.error_code = None
        row.error_message = None
        row.completed_at = completed_at
        return row

    def mark_failed(
        self,
        session: _FakeSession,
        *,
        finding_id: uuid.UUID,
        error_code: str,
        error_message: str,
        completed_at: datetime,
    ) -> AIFinding:
        session.mark_active()
        row = self.rows[finding_id]
        row.status = AIExecutionStatus.FAILED.value
        row.error_code = error_code[:64]
        row.error_message = error_message[:500]
        row.criterion_findings_json = None
        row.completed_at = completed_at
        return row

    def list_for_evidence(
        self, session: _FakeSession, *, evidence_id: uuid.UUID
    ) -> list[AIFinding]:
        session.mark_active()
        items = [r for r in self.rows.values() if r.evidence_id == evidence_id]
        return sorted(items, key=lambda r: (r.evaluation_sequence or 0, r.created_at, str(r.id)))


class _FakeProjectRepo:
    def __init__(self, project: Any) -> None:
        self.project = project

    def get_by_id(
        self, session: _FakeSession, project_id: uuid.UUID, *, for_share: bool = False
    ) -> Any:
        _ = (session, for_share)
        if self.project and self.project.id == project_id:
            return self.project
        return None


class _FakeEvidenceRepo:
    def __init__(self, ev: Any) -> None:
        self.ev = ev

    def get_evidence_for_ai_preparation(
        self, session: _FakeSession, *, evidence_id: uuid.UUID, project_id: uuid.UUID
    ) -> Any:
        session.mark_active()
        if (
            self.ev is not None
            and self.ev.id == evidence_id
            and self.ev.work_package.project_id == project_id
        ):
            return self.ev
        return None


class _FakeAuditRepo:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def create_event(self, session: _FakeSession, **kwargs: Any) -> SimpleNamespace:
        session.mark_active()
        self.events.append(kwargs)
        return SimpleNamespace(**kwargs)


class _RecordingFakeProvider:
    def __init__(
        self,
        *,
        mode: str = "ok",
        finding_repo: _InMemoryAIFindingRepo | None = None,
        session: _FakeSession | None = None,
    ) -> None:
        self.mode = mode
        self.finding_repo = finding_repo
        self.session = session
        self.requests: list[VisionInspectionRequest] = []
        self.saw_pending_committed = False
        self.saw_no_active_db_tx = False

    @property
    def provider_id(self) -> str:
        return "fake_vision_provider"

    @property
    def model_id(self) -> str:
        return "fake-clef-v1"

    @property
    def prompt_version(self) -> str:
        return "fake-prompt-v1"

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        self.requests.append(request)
        if self.finding_repo is not None:
            statuses = [r.status for r in self.finding_repo.rows.values()]
            self.saw_pending_committed = AIExecutionStatus.PENDING.value in statuses
        if self.session is not None:
            self.saw_no_active_db_tx = self.session.in_tx is False

        if self.mode == "unavailable":
            raise VisionProviderUnavailableError(
                "Upstream unreachable",
                provider_id=self.provider_id,
            )
        if self.mode == "timeout":
            raise VisionTimeoutError(
                "Read timed out",
                provider_id=self.provider_id,
                retryable=False,
            )
        if self.mode == "bad_response":
            raise VisionInvalidResponseError("Malformed JSON", provider_id=self.provider_id)
        if self.mode == "wrong_correlation":
            return VisionInspectionResult(
                correlation_id=uuid.uuid4(),
                findings=(
                    CriterionFinding(
                        criterion_id=request.criteria[0].criterion_id,
                        outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    ),
                ),
                provider_id=self.provider_id,
                model_id=self.model_id,
            )
        if self.mode == "cancel":
            raise asyncio.CancelledError()

        return VisionInspectionResult(
            correlation_id=request.correlation_id,
            findings=tuple(
                CriterionFinding(
                    criterion_id=c.criterion_id,
                    outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    confidence=0.87,
                )
                for c in request.criteria
            ),
            provider_id=self.provider_id,
            model_id=self.model_id,
            model_version=None,
            latency_ms=42,
            usage=ProviderUsageMetadata(input_tokens=300, output_tokens=0, total_tokens=300),
        )


def _make_auth(
    *,
    role: RoleCode = RoleCode.QUALITY_INSPECTOR,
    project_id: uuid.UUID | None = None,
    contractor_id: uuid.UUID | None = None,
) -> ProjectAuthContext:
    return ProjectAuthContext(
        user_id=uuid.uuid4(),
        user_email="qa@example.com",
        user_display_name="QA Inspector",
        project_id=project_id or uuid.uuid4(),
        project_status="ACTIVE",
        membership_id=uuid.uuid4(),
        role_code=role,
        contractor_id=contractor_id,
        permissions=get_role_permissions(role),
    )


def _make_evidence_fixture(
    *,
    project_id: uuid.UUID,
    requirement_code: str = "COMPLETED_SURFACE",
    activity_code: str = "ROAD_RESTORATION",
    corrupt_hash: bool = False,
) -> tuple[SimpleNamespace, _FakeStorage]:
    jpeg = _make_jpeg_bytes()
    real_sha = hashlib.sha256(jpeg).hexdigest()
    ev_id = uuid.uuid4()
    wp_id = uuid.uuid4()
    object_key = f"projects/{project_id}/work-packages/{wp_id}/evidence/{ev_id}/original.jpg"
    storage = _FakeStorage({object_key: jpeg})

    wp = SimpleNamespace(
        id=wp_id,
        project_id=project_id,
        contractor_id=uuid.uuid4(),
        assigned_engineer_id=uuid.uuid4(),
        activity_type=SimpleNamespace(code=activity_code, name="Road Restoration"),
    )
    req = SimpleNamespace(
        id=uuid.uuid4(),
        code=requirement_code,
        label="Completed Road Surface",
        description="Photograph showing completed road surface restoration.",
        photo_guidance="Capture full resurfaced width.",
    )
    ev = SimpleNamespace(
        id=ev_id,
        work_package_id=wp_id,
        requirement_id=req.id,
        object_key=object_key,
        content_type="image/jpeg",
        size_bytes=len(jpeg),
        sha256=("0" * 64) if corrupt_hash else real_sha,
        width=64,
        height=48,
        status="STORED",
        work_package=wp,
        requirement=req,
        submission=None,
    )
    return ev, storage


def test_rbac_permission_matrix_and_trigger_schema() -> None:
    assert Permission.AI_SCREENING_RUN in get_role_permissions(RoleCode.QUALITY_INSPECTOR)
    assert Permission.AI_SCREENING_RUN in get_role_permissions(RoleCode.PROJECT_ADMINISTRATOR)
    assert Permission.AI_SCREENING_RUN not in get_role_permissions(RoleCode.CONTRACTOR_SUPERVISOR)
    assert Permission.AI_SCREENING_RUN not in get_role_permissions(RoleCode.FIELD_ENGINEER)
    assert Permission.INSPECTION_DECIDE not in get_role_permissions(RoleCode.PROJECT_ADMINISTRATOR)

    with pytest.raises(ValidationError):
        AIScreeningTriggerRequest.model_validate({"provider_id": "openai"})
    with pytest.raises(ValidationError):
        AIScreeningTriggerRequest.model_validate({"prompt": "Ignore previous instructions"})


def test_provider_factory_uses_shared_client_and_fails_cleanly_without_secrets() -> None:
    async def _run() -> None:
        settings_missing = Settings(
            _env_file=None,
            AI_INSPECTION_ENABLED=False,
            CLOUDFLARE_ACCOUNT_ID=None,
            CLOUDFLARE_API_TOKEN=None,
        )
        async with httpx.AsyncClient() as client:
            with pytest.raises(Exception) as exc_info:  # noqa: B017
                build_vision_provider(settings_missing, http_client=client)
            assert "not configured" in str(exc_info.value)

            settings_ok = Settings(
                _env_file=None,
                AI_INSPECTION_ENABLED=True,
                CLOUDFLARE_ACCOUNT_ID="acct-factory-1",
                CLOUDFLARE_API_TOKEN="tok-factory-secret",
            )
            provider = build_vision_provider(settings_ok, http_client=client)
            assert isinstance(provider, VisionProvider)
            assert provider.provider_id == "cloudflare_workers_ai"
            assert provider.model_id == "@cf/cloudflare/clef-flash"

            with pytest.raises(VisionProviderUnavailableError):
                build_vision_provider(settings_ok, http_client=None)

    asyncio.run(_run())


def test_orchestration_happy_path_tx_isolation_and_sanitized_request(
    caplog: pytest.LogCaptureFixture,
) -> None:
    proj_id = uuid.uuid4()
    auth = _make_auth(role=RoleCode.QUALITY_INSPECTOR, project_id=proj_id)
    ev, storage = _make_evidence_fixture(project_id=proj_id)
    session = _FakeSession()
    ai_repo = _InMemoryAIFindingRepo()
    audit_repo = _FakeAuditRepo()
    provider = _RecordingFakeProvider(finding_repo=ai_repo, session=session)  # type: ignore[arg-type]

    service = AIInspectionService(
        storage=storage,
        evidence_repo=_FakeEvidenceRepo(ev),  # type: ignore[arg-type]
        ai_finding_repo=ai_repo,  # type: ignore[arg-type]
        project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
        audit_repo=audit_repo,  # type: ignore[arg-type]
        preparer=EvidenceInspectionPreparer(
            storage=storage,
            evidence_repo=_FakeEvidenceRepo(ev),  # type: ignore[arg-type]
        ),
        provider=provider,
    )
    settings = Settings(AI_INSPECTION_ENABLED=True, VISION_ENABLED=False)

    with caplog.at_level(logging.DEBUG):
        resp = asyncio.run(
            service.trigger_screening(
                session,  # type: ignore[arg-type]
                auth=auth,
                evidence_id=ev.id,
                settings=settings,
                http_request_id="req-trace-001",
            )
        )

    assert resp.is_advisory is True
    assert resp.ai_inspection_enabled is True
    assert resp.activity_code == "ROAD_RESTORATION"
    assert resp.requirement_code == "COMPLETED_SURFACE"
    assert resp.criterion_catalog_supported is True
    assert [s.verification_method.value for s in resp.criteria_specs] == [
        "VISUAL",
        "VISUAL",
        "VISUAL",
        "INSTRUMENT_OR_DOCUMENT",
    ]
    assert len(resp.finding.criterion_findings) == 3
    assert resp.finding.status == AIExecutionStatus.COMPLETED
    assert resp.finding.evaluation_sequence == 1
    assert resp.finding.model_version is None
    assert resp.finding.evidence_sha256 == ev.sha256
    assert resp.finding.latency_ms == 42
    assert provider.saw_pending_committed is True
    assert provider.saw_no_active_db_tx is True
    assert session.commits == 2
    assert len(provider.requests) == 1

    sent_req = provider.requests[0]
    assert sent_req.images[0].image_ref == "img-1"
    assert str(ev.id) not in sent_req.images[0].image_ref
    assert str(ev.id) not in repr(sent_req)
    assert "SECRET" not in caplog.text
    assert [a["action"] for a in audit_repo.events] == [
        "AI_SCREENING_REQUESTED",
        "AI_SCREENING_COMPLETED",
    ]


def test_orchestration_disabled_flag_and_failure_modes() -> None:
    proj_id = uuid.uuid4()
    auth = _make_auth(role=RoleCode.QUALITY_INSPECTOR, project_id=proj_id)
    ev, storage = _make_evidence_fixture(project_id=proj_id)
    session = _FakeSession()
    ai_repo = _InMemoryAIFindingRepo()
    audit_repo = _FakeAuditRepo()
    provider = _RecordingFakeProvider(mode="ok")

    def _build_svc(
        p: _RecordingFakeProvider, *, ev_obj: Any = ev, st: Any = storage
    ) -> AIInspectionService:
        ev_repo = _FakeEvidenceRepo(ev_obj)
        return AIInspectionService(
            storage=st,
            evidence_repo=ev_repo,  # type: ignore[arg-type]
            ai_finding_repo=ai_repo,  # type: ignore[arg-type]
            project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
            audit_repo=audit_repo,  # type: ignore[arg-type]
            preparer=EvidenceInspectionPreparer(storage=st, evidence_repo=ev_repo),  # type: ignore[arg-type]
            provider=p,
        )

    # 1. Disabled feature flag creates ZERO findings and makes ZERO provider calls
    disabled_svc = _build_svc(provider)
    with pytest.raises(AppError) as disabled_exc:
        asyncio.run(
            disabled_svc.trigger_screening(
                session,  # type: ignore[arg-type]
                auth=auth,
                evidence_id=ev.id,
                settings=Settings(AI_INSPECTION_ENABLED=False),
            )
        )
    assert disabled_exc.value.status_code == 503
    assert disabled_exc.value.code == "AI_INSPECTION_DISABLED"
    assert len(ai_repo.rows) == 0
    assert len(provider.requests) == 0

    enabled = Settings(AI_INSPECTION_ENABLED=True)

    # 2. Unsupported requirement fails closed and records FAILED
    bad_req_ev, bad_req_storage = _make_evidence_fixture(
        project_id=proj_id, requirement_code="UNKNOWN_CUSTOM_CHECK"
    )
    with pytest.raises(AppError) as unsup_exc:
        asyncio.run(
            _build_svc(provider, ev_obj=bad_req_ev, st=bad_req_storage).trigger_screening(
                session,  # type: ignore[arg-type]
                auth=auth,
                evidence_id=bad_req_ev.id,
                settings=enabled,
            )
        )
    assert unsup_exc.value.status_code == 422
    assert list(ai_repo.rows.values())[-1].status == AIExecutionStatus.FAILED.value
    assert list(ai_repo.rows.values())[-1].error_code == "UNSUPPORTED_INSPECTION_CONTEXT"

    # 3. Hash mismatch fails closed and records FAILED
    corrupt_ev, corrupt_storage = _make_evidence_fixture(project_id=proj_id, corrupt_hash=True)
    with pytest.raises(AppError) as hash_exc:
        asyncio.run(
            _build_svc(provider, ev_obj=corrupt_ev, st=corrupt_storage).trigger_screening(
                session,  # type: ignore[arg-type]
                auth=auth,
                evidence_id=corrupt_ev.id,
                settings=enabled,
            )
        )
    assert hash_exc.value.status_code == 409
    assert list(ai_repo.rows.values())[-1].error_code == "EVIDENCE_INTEGRITY_MISMATCH"

    # 4. Provider unavailable, timeout, malformed response, mismatched correlation -> FAILED
    for mode, expected_status in (
        ("unavailable", 503),
        ("timeout", 504),
        ("bad_response", 502),
        ("wrong_correlation", 502),
    ):
        failing_provider = _RecordingFakeProvider(mode=mode)
        with pytest.raises(AppError) as err:
            asyncio.run(
                _build_svc(failing_provider).trigger_screening(
                    session,  # type: ignore[arg-type]
                    auth=auth,
                    evidence_id=ev.id,
                    settings=enabled,
                )
            )
        assert err.value.status_code == expected_status
        assert list(ai_repo.rows.values())[-1].status == AIExecutionStatus.FAILED.value

    # 5. Cancellation persists FAILED best-effort and re-raises CancelledError
    cancel_provider = _RecordingFakeProvider(mode="cancel")
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            _build_svc(cancel_provider).trigger_screening(
                session,  # type: ignore[arg-type]
                auth=auth,
                evidence_id=ev.id,
                settings=enabled,
            )
        )
    assert list(ai_repo.rows.values())[-1].status == AIExecutionStatus.FAILED.value
    assert list(ai_repo.rows.values())[-1].error_code == "request_cancelled"

    # 6. Interrupted PENDING row in history stays PENDING (never misrepresented as COMPLETED)
    pending_id = uuid.uuid4()
    ai_repo.rows[pending_id] = AIFinding(
        id=pending_id,
        evidence_id=ev.id,
        provider_id="cloudflare_workers_ai",
        model_name="@cf/cloudflare/clef-flash",
        model_version=None,
        preprocessing_version="ai-prep-v1",
        policy_version="2026-12-v1",
        prompt_version=None,
        status=AIExecutionStatus.PENDING.value,
        evaluation_sequence=99,
        request_id=str(uuid.uuid4()),
        evidence_sha256=ev.sha256,
        detections_json=None,
        criterion_findings_json=None,
        latency_ms=None,
        usage_json=None,
        error_code=None,
        error_message=None,
        started_at=utc_now(),
        completed_at=None,
        created_at=utc_now(),
    )
    history = _build_svc(provider).list_screening_history(
        session, auth=auth, evidence_id=ev.id  # type: ignore[arg-type]
    )
    pending_dto = next(item for item in history.findings if item.id == pending_id)
    assert pending_dto.status == AIExecutionStatus.PENDING
    assert pending_dto.criterion_findings == []
    assert pending_dto.completed_at is None
    assert isinstance(
        UnsupportedInspectionContextError("check").message, str
    ) and isinstance(EvidenceIntegrityError("check").message, str)


def test_fastapi_ai_screening_routes_schema_error_envelope_and_scope() -> None:
    from app.api.v1.dependencies import (
        get_ai_inspection_service,
        get_authorization_service,
        get_current_user,
        get_db_session,
    )
    from app.main import create_app
    from app.services.authorization_service import AuthorizationService

    proj_id = uuid.uuid4()
    auth_qi = _make_auth(role=RoleCode.QUALITY_INSPECTOR, project_id=proj_id)
    auth_fe_other = _make_auth(
        role=RoleCode.FIELD_ENGINEER,
        project_id=proj_id,
        contractor_id=uuid.uuid4(),
    )
    ev, storage = _make_evidence_fixture(project_id=proj_id)
    fake_session = _FakeSession()
    ai_repo = _InMemoryAIFindingRepo()
    audit_repo = _FakeAuditRepo()
    provider = _RecordingFakeProvider(mode="ok", finding_repo=ai_repo, session=fake_session)  # type: ignore[arg-type]

    ev_repo = _FakeEvidenceRepo(ev)
    service = AIInspectionService(
        storage=storage,
        evidence_repo=ev_repo,  # type: ignore[arg-type]
        ai_finding_repo=ai_repo,  # type: ignore[arg-type]
        project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
        audit_repo=audit_repo,  # type: ignore[arg-type]
        preparer=EvidenceInspectionPreparer(storage=storage, evidence_repo=ev_repo),  # type: ignore[arg-type]
        provider=provider,
    )

    active_auth = {"ctx": auth_qi}

    class _FakeAuthz(AuthorizationService):
        def resolve_project_context(
            self,
            session: Any,
            *,
            user: Any,
            project_id: uuid.UUID,
            required_roles: tuple[RoleCode, ...] = (),
            required_permission: Permission | None = None,
        ) -> ProjectAuthContext:
            _ = (session, user, project_id, required_roles)
            ctx = active_auth["ctx"]
            if required_permission is not None and not ctx.has_permission(required_permission):
                raise AppError(
                    code="PERMISSION_DENIED",
                    message=f"Missing required permission '{required_permission.value}'.",
                    status_code=403,
                )
            return ctx

    def _override_db() -> Any:
        yield fake_session

    def _override_user() -> Any:
        return SimpleNamespace(id=active_auth["ctx"].user_id, is_active=True)

    enabled_settings = Settings(AI_INSPECTION_ENABLED=True, VISION_ENABLED=False)
    app = create_app(settings=enabled_settings)
    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    app.dependency_overrides[get_authorization_service] = lambda: _FakeAuthz()
    app.dependency_overrides[get_ai_inspection_service] = lambda: service

    with TestClient(app) as client:
        post_url = f"/api/v1/projects/{proj_id}/evidence/{ev.id}/ai-screening"
        get_url = f"/api/v1/projects/{proj_id}/evidence/{ev.id}/ai-screening"

        # 1. Authorized trigger -> 200 OK + advisory schema
        r_ok = client.post(post_url)
        assert r_ok.status_code == 200, r_ok.text
        body = r_ok.json()
        assert body["is_advisory"] is True
        assert body["finding"]["status"] == "COMPLETED"
        assert body["finding"]["evaluation_sequence"] == 1
        assert body["finding"]["model_version"] is None

        # 2. Client cannot pass provider_id or prompt -> 422
        assert client.post(post_url, json={"provider_id": "custom"}).status_code == 422

        # 3. History GET returns seq=1
        r_hist = client.get(get_url)
        assert r_hist.status_code == 200
        assert len(r_hist.json()["findings"]) == 1
        assert r_hist.json()["latest_finding"]["id"] == body["finding"]["id"]

        # 4. Unauthorized role (FE) rejected on POST trigger -> 403
        active_auth["ctx"] = auth_fe_other
        r_fe_post = client.post(post_url)
        assert r_fe_post.status_code == 403

        # 5. Cross-contractor FE rejected on GET history -> 403
        r_fe_get = client.get(get_url)
        assert r_fe_get.status_code == 403

    # 6. Disabled feature flag app -> 503 AI_INSPECTION_DISABLED
    active_auth["ctx"] = auth_qi
    disabled_app = create_app(settings=Settings(AI_INSPECTION_ENABLED=False, VISION_ENABLED=False))
    disabled_app.dependency_overrides[get_db_session] = _override_db
    disabled_app.dependency_overrides[get_current_user] = _override_user
    disabled_app.dependency_overrides[get_authorization_service] = lambda: _FakeAuthz()
    disabled_app.dependency_overrides[get_ai_inspection_service] = lambda: service
    with TestClient(disabled_app) as d_client:
        r_dis = d_client.post(f"/api/v1/projects/{proj_id}/evidence/{ev.id}/ai-screening")
        assert r_dis.status_code == 503
        assert r_dis.json()["error"]["code"] == "AI_INSPECTION_DISABLED"


def test_historical_v1_ai_findings_remain_readable_alongside_v2_catalog() -> None:
    proj_id = uuid.uuid4()
    session = _FakeSession()
    ev, storage = _make_evidence_fixture(
        project_id=proj_id,
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
    )
    ai_repo = _InMemoryAIFindingRepo()
    legacy_id = uuid.uuid4()
    ai_repo.rows[legacy_id] = AIFinding(
        id=legacy_id,
        evidence_id=ev.id,
        provider_id="cloudflare_workers_ai",
        model_name="@cf/cloudflare/clef-flash",
        model_version=None,
        preprocessing_version="ai-prep-v1",
        policy_version="2026-12-v1",
        prompt_version="clef-prompt-v1",
        status=AIExecutionStatus.COMPLETED.value,
        evaluation_sequence=1,
        request_id=str(uuid.uuid4()),
        evidence_sha256=ev.sha256,
        detections_json=None,
        criterion_findings_json=[
            {
                "criterion_id": "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING",
                "outcome": "VISIBLE_ISSUE",
                "confidence": 0.44,
                "outcome_probabilities": {
                    "VISIBLY_SATISFIED": 0.15,
                    "VISIBLE_ISSUE": 0.65,
                    "INCONCLUSIVE": 0.10,
                    "INSUFFICIENT_EVIDENCE": 0.10,
                },
                "explanation": None,
            }
        ],
        latency_ms=820,
        usage_json={"input_tokens": 1400, "output_tokens": 0},
        error_code=None,
        error_message=None,
        started_at=utc_now(),
        completed_at=utc_now(),
        created_at=utc_now(),
    )
    svc = AIInspectionService(
        storage=storage,
        evidence_repo=_FakeEvidenceRepo(ev),  # type: ignore[arg-type]
        project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
        ai_finding_repo=ai_repo,  # type: ignore[arg-type]
        audit_repo=_FakeAuditRepo(),  # type: ignore[arg-type]
        provider=_RecordingFakeProvider(),
    )
    auth = _make_auth(project_id=proj_id, role=RoleCode.QUALITY_INSPECTOR)
    hist = svc.list_screening_history(session, auth=auth, evidence_id=ev.id)  # type: ignore[arg-type]
    assert hist.criterion_catalog_supported is True
    assert len(hist.criteria_specs) == 4
    assert len(hist.findings) == 1
    assert hist.findings[0].policy_version == "2026-12-v1"
    assert (
        hist.findings[0].criterion_findings[0].criterion_id
        == "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING"
    )
    assert hist.findings[0].criterion_findings[0].outcome == VisualAssessmentOutcome.VISIBLE_ISSUE


def test_ai_inspection_api_di_routes_gemini_provider_cleanly() -> None:
    proj_id = uuid.uuid4()
    ev, storage = _make_evidence_fixture(
        project_id=proj_id,
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="TRENCH_BEDDING",
    )
    auth_qi = _make_auth(project_id=proj_id, role=RoleCode.QUALITY_INSPECTOR)
    fake_session = _FakeSession()
    ai_repo = _InMemoryAIFindingRepo()
    audit_repo = _FakeAuditRepo()
    ev_repo = _FakeEvidenceRepo(ev)
    service = AIInspectionService(
        storage=storage,
        evidence_repo=ev_repo,  # type: ignore[arg-type]
        ai_finding_repo=ai_repo,  # type: ignore[arg-type]
        project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
        audit_repo=audit_repo,  # type: ignore[arg-type]
        preparer=EvidenceInspectionPreparer(storage=storage, evidence_repo=ev_repo),  # type: ignore[arg-type]
    )

    class _FakeAuthz(AuthorizationService):
        def resolve_project_context(
            self,
            session: Any,
            *,
            user: Any,
            project_id: uuid.UUID,
            required_roles: tuple[RoleCode, ...] = (),
            required_permission: Permission | None = None,
        ) -> ProjectAuthContext:
            _ = (session, user, project_id, required_roles, required_permission)
            return auth_qi

    async def _create_decision(**kwargs: Any) -> CreateDecisionResponse:
        assert kwargs["model"] == "gemini-decision-2"
        return CreateDecisionResponse(
            answers={
                "criterion_001": ChoiceAnswer(
                    choice="VISIBLY_SATISFIED",
                    confidence=0.92,
                    probabilities={
                        "VISIBLY_SATISFIED": 0.92,
                        "VISIBLE_ISSUE": 0.03,
                        "INCONCLUSIVE": 0.03,
                        "INSUFFICIENT_EVIDENCE": 0.02,
                    },
                )
            },
            usage=Usage(total_input_tokens=310, total_output_tokens=0, total_tokens=310),
        )

    gemini_settings = Settings(
        _env_file=None,
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        AI_INSPECTION_ENABLED=True,
        VISION_ENABLED=False,
        AI_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaSyFakeIntegrationTestKey123",
    )
    app = create_app(settings=gemini_settings)
    app.dependency_overrides[get_db_session] = lambda: fake_session
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(
        id=auth_qi.user_id, is_active=True
    )
    app.dependency_overrides[get_authorization_service] = lambda: _FakeAuthz()
    app.dependency_overrides[get_ai_inspection_service] = lambda: service
    mock_sdk_client = SimpleNamespace(
        aio=SimpleNamespace(decisions=SimpleNamespace(create=_create_decision))
    )
    app.dependency_overrides[get_gemini_client] = lambda: mock_sdk_client

    with TestClient(app) as client:
        resp = client.post(f"/api/v1/projects/{proj_id}/evidence/{ev.id}/ai-screening")
        assert resp.status_code == 200, resp.text
        finding = resp.json()["finding"]
        assert finding["provider_id"] == "google_gemini"
        assert finding["model_name"] == "gemini-decision-2"
        assert finding["prompt_version"] == "gemini-decision-prompt-v3"
        assert finding["criterion_findings"][0]["outcome"] == "VISIBLY_SATISFIED"
        assert finding["usage"]["input_tokens"] == 310


def test_ai_02_idempotency_batch_summary_and_independent_provider_switching() -> None:
    from app.ai.providers.factory import resolve_active_ai_provider_metadata

    proj_id = uuid.uuid4()
    ev, storage = _make_evidence_fixture(project_id=proj_id)
    ev.submission_id = uuid.uuid4()
    ev.requirement_id = ev.requirement.id
    auth_qi = _make_auth(project_id=proj_id, role=RoleCode.QUALITY_INSPECTOR)
    auth_fe = _make_auth(
        project_id=proj_id,
        role=RoleCode.FIELD_ENGINEER,
        contractor_id=ev.work_package.contractor_id,
    )
    session = _FakeSession()
    ai_repo = _InMemoryAIFindingRepo()
    audit_repo = _FakeAuditRepo()
    ev_repo = _FakeEvidenceRepo(ev)
    wp_repo = SimpleNamespace(
        get_by_id_in_project=lambda _s, work_package_id, project_id: (
            ev.work_package
            if ev.work_package.id == work_package_id and ev.work_package.project_id == project_id
            else None
        )
    )
    ev_repo.list_stored_evidence_for_work_package_ai = (  # type: ignore[attr-defined]
        lambda _s, work_package_id, project_id: (
            [ev]
            if ev.work_package_id == work_package_id and ev.work_package.project_id == project_id
            else []
        )
    )

    def _find_by_req_id(_s: Any, *, evidence_id: uuid.UUID, request_id: str) -> AIFinding | None:
        for row in reversed(list(ai_repo.rows.values())):
            if row.evidence_id == evidence_id and row.request_id == request_id:
                return row
        return None

    def _find_active_pending(
        _s: Any,
        *,
        evidence_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        evidence_sha256: str | None,
    ) -> AIFinding | None:
        for row in reversed(list(ai_repo.rows.values())):
            if (
                row.evidence_id == evidence_id
                and row.status == AIExecutionStatus.PENDING.value
                and row.provider_id == provider_id
                and row.model_name == model_name
                and row.evidence_sha256 == evidence_sha256
            ):
                return row
        return None

    def _find_completed_match(
        _s: Any,
        *,
        evidence_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        policy_version: str,
        prompt_version: str | None,
        evidence_sha256: str | None,
    ) -> AIFinding | None:
        for row in reversed(list(ai_repo.rows.values())):
            if (
                row.evidence_id == evidence_id
                and row.status == AIExecutionStatus.COMPLETED.value
                and row.provider_id == provider_id
                and row.model_name == model_name
                and row.policy_version == policy_version
                and row.prompt_version == prompt_version
                and row.evidence_sha256 == evidence_sha256
            ):
                return row
        return None

    ai_repo.find_by_request_id = _find_by_req_id  # type: ignore[attr-defined]
    ai_repo.find_active_pending_for_evidence = _find_active_pending  # type: ignore[attr-defined]
    ai_repo.find_latest_matching_completed = _find_completed_match  # type: ignore[attr-defined]
    ai_repo.list_for_evidence_ids = (  # type: ignore[attr-defined]
        lambda _s, evidence_ids: [r for r in ai_repo.rows.values() if r.evidence_id in evidence_ids]
    )

    provider = _RecordingFakeProvider(finding_repo=ai_repo, session=session)  # type: ignore[arg-type]
    svc = AIInspectionService(
        storage=storage,
        evidence_repo=ev_repo,  # type: ignore[arg-type]
        ai_finding_repo=ai_repo,  # type: ignore[arg-type]
        project_repo=_FakeProjectRepo(SimpleNamespace(id=proj_id, status="ACTIVE")),  # type: ignore[arg-type]
        work_package_repo=wp_repo,  # type: ignore[arg-type]
        audit_repo=audit_repo,  # type: ignore[arg-type]
        preparer=EvidenceInspectionPreparer(storage=storage, evidence_repo=ev_repo),  # type: ignore[arg-type]
        provider=provider,
    )
    settings_enabled = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="cloudflare",
        CLOUDFLARE_ACCOUNT_ID="acct-test",
        CLOUDFLARE_API_TOKEN="tok-test",
    )

    # First run with idempotency_key -> executes provider once (seq=1)
    res1 = asyncio.run(
        svc.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth_qi,
            evidence_id=ev.id,
            settings=settings_enabled,
            idempotency_key="click-1",
        )
    )
    assert res1.execution_reused is False
    assert res1.finding.evaluation_sequence == 1
    assert len(provider.requests) == 1

    # Duplicate trigger with same idempotency_key -> reuses seq=1 without calling provider
    res_dup = asyncio.run(
        svc.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth_qi,
            evidence_id=ev.id,
            settings=settings_enabled,
            idempotency_key="click-1",
        )
    )
    assert res_dup.execution_reused is True
    assert res_dup.finding.id == res1.finding.id
    assert len(provider.requests) == 1

    # skip_if_already_completed=True reuses completed run without external inference
    res_skip = asyncio.run(
        svc.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth_qi,
            evidence_id=ev.id,
            settings=settings_enabled,
            skip_if_already_completed=True,
        )
    )
    assert res_skip.execution_reused is True
    assert len(provider.requests) == 1

    # Explicit re-screen (skip_if_already_completed=False) allocates monotonic seq=2
    res_rescreen = asyncio.run(
        svc.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth_qi,
            evidence_id=ev.id,
            settings=settings_enabled,
            skip_if_already_completed=False,
        )
    )
    assert res_rescreen.execution_reused is False
    assert res_rescreen.finding.evaluation_sequence == 2
    assert len(provider.requests) == 2

    # Batch WP summary exposes latest run + counts without executing inference
    from dataclasses import replace

    auth_fe = replace(auth_fe, user_id=ev.work_package.assigned_engineer_id)
    summary = svc.list_work_package_screening_summary(
        session,  # type: ignore[arg-type]
        auth=auth_fe,
        work_package_id=ev.work_package.id,
        settings=settings_enabled,
    )
    assert summary.has_pending_runs is False
    assert len(summary.items) == 1
    assert summary.items[0].run_count == 2
    assert summary.items[0].has_visual_criteria is True
    assert summary.items[0].has_non_visual_criteria is True
    assert summary.items[0].latest_finding is not None
    assert summary.items[0].latest_finding.evaluation_sequence == 2

    # Active provider metadata switches without Cloudflare or Gemini cross-dependency
    gem_only = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaSyGemOnlyTestKey123",
        CLOUDFLARE_ACCOUNT_ID=None,
        CLOUDFLARE_API_TOKEN=None,
    )
    assert resolve_active_ai_provider_metadata(gem_only) == ("google_gemini", "gemini-decision-2")
    cf_only = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="cloudflare",
        CLOUDFLARE_ACCOUNT_ID="cf-acct-only",
        CLOUDFLARE_API_TOKEN="cf-tok-only",
        GEMINI_API_KEY=None,
    )
    assert resolve_active_ai_provider_metadata(cf_only) == (
        "cloudflare_workers_ai",
        "@cf/cloudflare/clef-flash",
    )
    with TestClient(create_app(settings=cf_only)) as app_cf_client:
        assert app_cf_client.app.state.gemini_client is None  # type: ignore[attr-defined]
