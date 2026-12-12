"""Advisory AI inspection orchestration service coordinating prep, provider eval, and audit.

Non-negotiable invariants enforced here:
- Requires ``AI_INSPECTION_ENABLED=True`` before creating findings or calling providers.
- Reuses AI-01.4 ``EvidenceInspectionPreparer`` (RBAC, SeaweedFS, SHA-256, derivative, context).
- Never holds a database transaction open during SeaweedFS/Pillow prep or external HTTP I/O.
- Allocates monotonic per-evidence ``evaluation_sequence`` under ``pg_advisory_xact_lock``.
- Records append-only internal audit events (requested, completed, failed) without secrets/bytes.
- Strictly advisory: never creates/modifies ``human_decisions`` or transitions work packages.
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import httpx
from fastapi import status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.ai.domain.criteria import (
    DEFAULT_CRITERION_CATALOG,
    CriterionResolutionStatus,
    InspectionCriterionCatalog,
)
from app.ai.domain.vocabulary import AIExecutionStatus
from app.ai.infrastructure.context_assembler import (
    EvidenceInspectionPreparer,
    PreparedEvidenceBundle,
)
from app.ai.infrastructure.errors import (
    EvidenceAccessDeniedError,
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidencePreparationError,
    EvidenceStorageUnavailableError,
    InvalidEvidenceImageError,
    UnsupportedEvidenceMediaTypeError,
    UnsupportedInspectionContextError,
)
from app.ai.infrastructure.evidence_retriever import _resolve_snapshot_requirement_text
from app.ai.providers.base import (
    CriterionFinding,
    ImageInput,
    ProviderUsageMetadata,
    VisionInspectionRequest,
    VisionInspectionResult,
    VisionProvider,
)
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionProviderError,
    VisionProviderUnavailableError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
    VisionTimeoutError,
    sanitize_provider_error_message,
)
from app.ai.providers.factory import build_vision_provider
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext
from app.db.base import utc_now
from app.models.ai_finding import AIFinding
from app.repositories.ai_finding_repository import AIFindingRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.ai_inspection import (
    AIFindingRead,
    AIScreeningExecutionResponse,
    AIScreeningHistoryResponse,
    InspectionCriterionSpecRead,
)
from app.services.authorization_service import AuthorizationService
from app.storage.seaweedfs_s3 import EvidenceObjectStorage

logger = logging.getLogger(__name__)


def _map_preparation_error(exc: EvidencePreparationError) -> tuple[str, str, int]:
    safe_msg = sanitize_provider_error_message(exc.message)
    if isinstance(exc, EvidenceNotFoundError):
        return ("EVIDENCE_NOT_FOUND", safe_msg, status.HTTP_404_NOT_FOUND)
    if isinstance(exc, EvidenceAccessDeniedError):
        return ("FORBIDDEN", safe_msg, status.HTTP_403_FORBIDDEN)
    if isinstance(exc, EvidenceIntegrityError):
        return ("EVIDENCE_INTEGRITY_MISMATCH", safe_msg, status.HTTP_409_CONFLICT)
    if isinstance(exc, (UnsupportedInspectionContextError, InvalidEvidenceImageError)):
        return ("UNPROCESSABLE_EVIDENCE", safe_msg, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if isinstance(exc, UnsupportedEvidenceMediaTypeError):
        return ("UNSUPPORTED_MEDIA_TYPE", safe_msg, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE)
    if isinstance(exc, EvidenceStorageUnavailableError):
        return ("EVIDENCE_STORAGE_UNAVAILABLE", safe_msg, status.HTTP_503_SERVICE_UNAVAILABLE)
    return ("EVIDENCE_PREPARATION_FAILED", safe_msg, status.HTTP_500_INTERNAL_SERVER_ERROR)


def _map_provider_error(exc: VisionProviderError) -> tuple[str, str, int]:
    safe_msg = sanitize_provider_error_message(exc.message)
    if isinstance(exc, VisionRateLimitError):
        return ("AI_PROVIDER_RATE_LIMITED", safe_msg, status.HTTP_429_TOO_MANY_REQUESTS)
    if isinstance(exc, VisionTimeoutError):
        return ("AI_PROVIDER_TIMEOUT", safe_msg, status.HTTP_504_GATEWAY_TIMEOUT)
    if isinstance(exc, (VisionAuthenticationError, VisionPermissionError)):
        return ("AI_PROVIDER_UNAVAILABLE", safe_msg, status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(exc, VisionProviderUnavailableError):
        return ("AI_PROVIDER_UNAVAILABLE", safe_msg, status.HTTP_503_SERVICE_UNAVAILABLE)
    if isinstance(exc, VisionInvalidRequestError):
        return ("AI_INVALID_REQUEST", safe_msg, status.HTTP_422_UNPROCESSABLE_CONTENT)
    if isinstance(exc, (VisionInvalidResponseError, VisionTemporaryUpstreamError)):
        return ("AI_PROVIDER_ERROR", safe_msg, status.HTTP_502_BAD_GATEWAY)
    return ("AI_PROVIDER_ERROR", safe_msg, status.HTTP_502_BAD_GATEWAY)


class AIInspectionService:
    """Coordinates authorized, manually triggered advisory AI screening for evidence photos."""

    def __init__(
        self,
        *,
        storage: EvidenceObjectStorage,
        evidence_repo: EvidenceRepository | None = None,
        ai_finding_repo: AIFindingRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
        preparer: EvidenceInspectionPreparer | None = None,
        provider: VisionProvider | None = None,
        catalog: InspectionCriterionCatalog = DEFAULT_CRITERION_CATALOG,
    ) -> None:
        self._storage = storage
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._ai_finding_repo = ai_finding_repo or AIFindingRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()
        self._preparer = preparer or EvidenceInspectionPreparer(
            storage=self._storage,
            evidence_repo=self._evidence_repo,
            authz_service=self._authz_service,
            catalog=catalog,
        )
        self._provider_override = provider
        self._catalog = catalog

    def _resolve_criteria_specs(
        self, ev: Any
    ) -> tuple[str, str, bool, list[InspectionCriterionSpecRead]]:
        activity_type = getattr(getattr(ev, "work_package", None), "activity_type", None)
        activity_code = str(getattr(activity_type, "code", "") or "").strip().upper()
        req_code, _, _, _ = _resolve_snapshot_requirement_text(ev)
        requirement_code = str(req_code or "").strip().upper()
        if not activity_code or not requirement_code:
            return activity_code, requirement_code, False, []
        resolution = self._catalog.resolve(
            activity_code=activity_code,
            requirement_code=requirement_code,
        )
        specs = [
            InspectionCriterionSpecRead(
                criterion_id=c.criterion_id,
                name=c.name,
                description=c.description,
                verification_method=c.verification_method,
                required_evidence_type=c.required_evidence_type,
            )
            for c in (*resolution.visual_criteria, *resolution.non_visual_criteria)
        ]
        return (
            resolution.activity_code,
            resolution.requirement_code,
            resolution.status == CriterionResolutionStatus.SUPPORTED,
            specs,
        )

    @staticmethod
    def _to_finding_dto(row: AIFinding) -> AIFindingRead:
        exec_status = AIExecutionStatus(row.status)
        parsed_findings: list[CriterionFinding] = []
        if exec_status == AIExecutionStatus.COMPLETED and isinstance(
            row.criterion_findings_json, list
        ):
            parsed_findings = [
                CriterionFinding.model_validate(item) for item in row.criterion_findings_json
            ]

        parsed_usage: ProviderUsageMetadata | None = None
        if isinstance(row.usage_json, dict) and row.usage_json:
            parsed_usage = ProviderUsageMetadata.model_validate(row.usage_json)

        return AIFindingRead(
            id=row.id,
            evidence_id=row.evidence_id,
            evaluation_sequence=row.evaluation_sequence,
            request_id=row.request_id,
            status=exec_status,
            provider_id=row.provider_id,
            model_name=row.model_name,
            model_version=row.model_version,
            preprocessing_version=row.preprocessing_version,
            policy_version=row.policy_version,
            prompt_version=row.prompt_version,
            evidence_sha256=row.evidence_sha256,
            latency_ms=row.latency_ms,
            usage=parsed_usage,
            criterion_findings=parsed_findings,
            error_code=row.error_code,
            error_message=row.error_message,
            started_at=row.started_at,
            completed_at=row.completed_at,
            created_at=row.created_at,
        )

    def _resolve_provider(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None,
    ) -> VisionProvider:
        if self._provider_override is not None:
            return self._provider_override
        try:
            return build_vision_provider(settings, http_client=http_client)
        except VisionProviderError as exc:
            app_code, safe_msg, http_status = _map_provider_error(exc)
            raise AppError(
                code=app_code,
                message=safe_msg,
                status_code=http_status,
            ) from exc

    def _create_pending_execution(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        provider: VisionProvider,
        settings: Settings,
        correlation_id: uuid.UUID,
        http_request_id: str | None,
    ) -> tuple[
        uuid.UUID,
        uuid.UUID,
        uuid.UUID,
        int,
        str | None,
        str,
        str,
        bool,
        list[InspectionCriterionSpecRead],
    ]:
        project = self._project_repo.get_by_id(session, auth.project_id, for_share=True)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; AI screening is disabled.",
                status_code=status.HTTP_409_CONFLICT,
            )

        ev = self._evidence_repo.get_evidence_for_ai_preparation(
            session,
            evidence_id=evidence_id,
            project_id=auth.project_id,
        )
        if ev is None or ev.work_package is None:
            raise AppError(
                code="EVIDENCE_NOT_FOUND",
                message="Evidence record was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        wp = ev.work_package
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        if ev.status != "STORED":
            raise AppError(
                code="EVIDENCE_NOT_STORED",
                message="Only stored evidence records can undergo AI screening.",
                status_code=status.HTTP_409_CONFLICT,
            )

        seq = self._ai_finding_repo.allocate_next_evaluation_sequence(
            session,
            evidence_id=ev.id,
        )
        raw_prompt_ver = getattr(provider, "prompt_version", None)
        prompt_version = (
            raw_prompt_ver.strip()[:64]
            if isinstance(raw_prompt_ver, str) and raw_prompt_ver.strip()
            else None
        )
        started_at = utc_now()
        finding = self._ai_finding_repo.create_pending_finding(
            session,
            evidence_id=ev.id,
            provider_id=provider.provider_id,
            model_name=provider.model_id,
            preprocessing_version=settings.AI_PREPROCESSING_VERSION,
            policy_version=settings.AI_POLICY_VERSION,
            prompt_version=prompt_version,
            evaluation_sequence=seq,
            request_id=str(correlation_id),
            evidence_sha256=ev.sha256,
            started_at=started_at,
        )
        self._audit_repo.create_event(
            session,
            project_id=wp.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="AI_SCREENING_REQUESTED",
            entity_type="ai_finding",
            entity_id=str(finding.id),
            request_id=http_request_id,
            details={
                "ai_finding_id": str(finding.id),
                "evidence_id": str(ev.id),
                "work_package_id": str(wp.id),
                "evaluation_sequence": seq,
                "correlation_id": str(correlation_id),
                "provider_id": provider.provider_id,
                "model_name": provider.model_id,
                "status": AIExecutionStatus.PENDING.value,
                "is_advisory": True,
            },
        )
        session.commit()
        act_code, req_code, catalog_supported, criteria_specs = self._resolve_criteria_specs(ev)
        return (
            finding.id,
            wp.id,
            wp.project_id,
            seq,
            ev.sha256,
            act_code,
            req_code,
            catalog_supported,
            criteria_specs,
        )

    def _prepare_evidence_bundle(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        expected_sha256: str | None,
        settings: Settings,
    ) -> PreparedEvidenceBundle:
        try:
            bundle = self._preparer.prepare_for_inspection(
                session,
                auth=auth,
                evidence_id=evidence_id,
                settings=settings,
            )
            if expected_sha256 is not None and bundle.image.source_sha256 != expected_sha256:
                raise EvidenceIntegrityError(
                    "Prepared evidence SHA-256 changed relative to the execution snapshot."
                )
            return bundle
        finally:
            # Always release read transaction before awaiting external provider HTTP I/O.
            session.rollback()

    def _finalize_completed(
        self,
        session: Session,
        *,
        finding_id: uuid.UUID,
        project_id: uuid.UUID,
        work_package_id: uuid.UUID,
        evidence_id: uuid.UUID,
        evaluation_sequence: int,
        correlation_id: uuid.UUID,
        auth: ProjectAuthContext,
        provider: VisionProvider,
        request: VisionInspectionRequest,
        result: VisionInspectionResult,
        ai_inspection_enabled: bool,
        activity_code: str,
        requirement_code: str,
        criterion_catalog_supported: bool,
        criteria_specs: list[InspectionCriterionSpecRead],
        http_request_id: str | None,
    ) -> AIScreeningExecutionResponse:
        raw_prompt_ver = getattr(provider, "prompt_version", None)
        prompt_version = (
            raw_prompt_ver.strip()[:64]
            if isinstance(raw_prompt_ver, str) and raw_prompt_ver.strip()
            else None
        )
        criterion_payload = [f.model_dump(mode="json") for f in result.findings]
        usage_payload: dict[str, Any] | None = (
            result.usage.model_dump(mode="json") if result.usage is not None else None
        )
        completed_at = utc_now()
        finding = self._ai_finding_repo.mark_completed(
            session,
            finding_id=finding_id,
            provider_id=result.provider_id,
            model_name=result.model_id,
            model_version=result.model_version,
            policy_version=request.policy_version,
            prompt_version=prompt_version,
            criterion_findings_json=criterion_payload,
            latency_ms=result.latency_ms,
            usage_json=usage_payload,
            completed_at=completed_at,
        )
        self._audit_repo.create_event(
            session,
            project_id=project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="AI_SCREENING_COMPLETED",
            entity_type="ai_finding",
            entity_id=str(finding.id),
            request_id=http_request_id,
            details={
                "ai_finding_id": str(finding.id),
                "evidence_id": str(evidence_id),
                "work_package_id": str(work_package_id),
                "evaluation_sequence": evaluation_sequence,
                "correlation_id": str(correlation_id),
                "provider_id": result.provider_id,
                "model_name": result.model_id,
                "policy_version": request.policy_version,
                "status": AIExecutionStatus.COMPLETED.value,
                "findings_count": len(result.findings),
                "latency_ms": result.latency_ms,
                "is_advisory": True,
            },
        )
        session.commit()
        return AIScreeningExecutionResponse(
            ai_inspection_enabled=ai_inspection_enabled,
            activity_code=activity_code,
            requirement_code=requirement_code,
            criterion_catalog_supported=criterion_catalog_supported,
            criteria_specs=criteria_specs,
            evidence_id=evidence_id,
            work_package_id=work_package_id,
            finding=self._to_finding_dto(finding),
        )

    def _finalize_failed(
        self,
        session: Session,
        *,
        finding_id: uuid.UUID,
        project_id: uuid.UUID,
        work_package_id: uuid.UUID,
        evidence_id: uuid.UUID,
        evaluation_sequence: int,
        correlation_id: uuid.UUID,
        auth: ProjectAuthContext,
        provider: VisionProvider,
        error_code: str,
        error_message: str,
        http_request_id: str | None,
    ) -> None:
        session.rollback()
        safe_message = sanitize_provider_error_message(error_message)
        safe_code = error_code.strip()[:64] or "ai_screening_failed"
        try:
            self._ai_finding_repo.mark_failed(
                session,
                finding_id=finding_id,
                error_code=safe_code,
                error_message=safe_message,
                completed_at=utc_now(),
            )
            self._audit_repo.create_event(
                session,
                project_id=project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="AI_SCREENING_FAILED",
                entity_type="ai_finding",
                entity_id=str(finding_id),
                request_id=http_request_id,
                details={
                    "ai_finding_id": str(finding_id),
                    "evidence_id": str(evidence_id),
                    "work_package_id": str(work_package_id),
                    "evaluation_sequence": evaluation_sequence,
                    "correlation_id": str(correlation_id),
                    "provider_id": provider.provider_id,
                    "model_name": provider.model_id,
                    "status": AIExecutionStatus.FAILED.value,
                    "error_code": safe_code,
                    "is_advisory": True,
                },
            )
            session.commit()
        except Exception:  # noqa: BLE001
            session.rollback()
            logger.exception(
                "Failed to persist FAILED status for ai_finding_id=%s evidence_id=%s",
                finding_id,
                evidence_id,
            )

    async def trigger_screening(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
        http_request_id: str | None = None,
    ) -> AIScreeningExecutionResponse:
        """Execute an explicit advisory AI screening request with two-phase persistence."""
        if not settings.AI_INSPECTION_ENABLED:
            raise AppError(
                code="AI_INSPECTION_DISABLED",
                message="Advisory AI visual inspection screening is currently disabled.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        if Permission.AI_SCREENING_RUN not in auth.permissions or (
            Permission.EVIDENCE_READ not in auth.permissions
        ):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required permission 'ai_screening:run' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        provider = self._resolve_provider(settings, http_client=http_client)
        correlation_id = uuid.uuid4()

        (
            finding_id,
            wp_id,
            project_id,
            seq,
            ev_sha256,
            act_code,
            req_code,
            catalog_supported,
            criteria_specs,
        ) = await run_in_threadpool(
            self._create_pending_execution,
            session,
            auth=auth,
            evidence_id=evidence_id,
            provider=provider,
            settings=settings,
            correlation_id=correlation_id,
            http_request_id=http_request_id,
        )

        try:
            bundle = await run_in_threadpool(
                self._prepare_evidence_bundle,
                session,
                auth=auth,
                evidence_id=evidence_id,
                expected_sha256=ev_sha256,
                settings=settings,
            )
            provider_request = VisionInspectionRequest(
                correlation_id=correlation_id,
                activity_code=bundle.context.activity_code,
                requirement_code=bundle.context.requirement_code,
                criteria=bundle.context.visual_criteria,
                images=(
                    ImageInput(
                        image_ref="img-1",
                        content_type=bundle.image.content_type,
                        image_bytes=bundle.image.image_bytes,
                        sha256=bundle.image.derivative_sha256,
                    ),
                ),
                policy_version=bundle.context.policy_version,
                activity_name=bundle.context.activity_name,
                requirement_label=bundle.context.requirement_label,
                requirement_description=bundle.context.requirement_description,
                photo_guidance=bundle.context.photo_guidance,
            )
            result = await provider.evaluate(provider_request)
            result.validate_against_request(provider_request)
        except asyncio.CancelledError:
            self._finalize_failed(
                session,
                finding_id=finding_id,
                project_id=project_id,
                work_package_id=wp_id,
                evidence_id=evidence_id,
                evaluation_sequence=seq,
                correlation_id=correlation_id,
                auth=auth,
                provider=provider,
                error_code="request_cancelled",
                error_message="Advisory AI screening request was cancelled before completion.",
                http_request_id=http_request_id,
            )
            raise
        except EvidencePreparationError as exc:
            app_code, safe_msg, http_status = _map_preparation_error(exc)
            await run_in_threadpool(
                self._finalize_failed,
                session,
                finding_id=finding_id,
                project_id=project_id,
                work_package_id=wp_id,
                evidence_id=evidence_id,
                evaluation_sequence=seq,
                correlation_id=correlation_id,
                auth=auth,
                provider=provider,
                error_code=exc.code,
                error_message=safe_msg,
                http_request_id=http_request_id,
            )
            raise AppError(code=app_code, message=safe_msg, status_code=http_status) from exc
        except VisionProviderError as exc:
            app_code, safe_msg, http_status = _map_provider_error(exc)
            await run_in_threadpool(
                self._finalize_failed,
                session,
                finding_id=finding_id,
                project_id=project_id,
                work_package_id=wp_id,
                evidence_id=evidence_id,
                evaluation_sequence=seq,
                correlation_id=correlation_id,
                auth=auth,
                provider=provider,
                error_code=exc.code,
                error_message=safe_msg,
                http_request_id=http_request_id,
            )
            raise AppError(code=app_code, message=safe_msg, status_code=http_status) from exc
        except ValueError as exc:
            safe_msg = sanitize_provider_error_message(
                f"Provider returned an invalid inspection result: {exc}"
            )
            await run_in_threadpool(
                self._finalize_failed,
                session,
                finding_id=finding_id,
                project_id=project_id,
                work_package_id=wp_id,
                evidence_id=evidence_id,
                evaluation_sequence=seq,
                correlation_id=correlation_id,
                auth=auth,
                provider=provider,
                error_code="vision_invalid_response",
                error_message=safe_msg,
                http_request_id=http_request_id,
            )
            raise AppError(
                code="AI_PROVIDER_ERROR",
                message=safe_msg,
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc
        except Exception as exc:  # noqa: BLE001
            await run_in_threadpool(
                self._finalize_failed,
                session,
                finding_id=finding_id,
                project_id=project_id,
                work_package_id=wp_id,
                evidence_id=evidence_id,
                evaluation_sequence=seq,
                correlation_id=correlation_id,
                auth=auth,
                provider=provider,
                error_code="ai_screening_internal_error",
                error_message="Unexpected internal error during advisory AI screening.",
                http_request_id=http_request_id,
            )
            raise AppError(
                code="AI_SCREENING_FAILED",
                message="Advisory AI screening failed due to an unexpected internal error.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from exc

        return await run_in_threadpool(
            self._finalize_completed,
            session,
            finding_id=finding_id,
            project_id=project_id,
            work_package_id=wp_id,
            evidence_id=evidence_id,
            evaluation_sequence=seq,
            correlation_id=correlation_id,
            auth=auth,
            provider=provider,
            request=provider_request,
            result=result,
            ai_inspection_enabled=settings.AI_INSPECTION_ENABLED,
            activity_code=act_code,
            requirement_code=req_code,
            criterion_catalog_supported=catalog_supported,
            criteria_specs=criteria_specs,
            http_request_id=http_request_id,
        )

    def list_screening_history(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        settings: Settings | None = None,
    ) -> AIScreeningHistoryResponse:
        """Return deterministic advisory AI screening history for an authorized evidence item."""
        if Permission.EVIDENCE_READ not in auth.permissions:
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required permission 'evidence:read' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        ev = self._evidence_repo.get_evidence_for_ai_preparation(
            session,
            evidence_id=evidence_id,
            project_id=auth.project_id,
        )
        if ev is None or ev.work_package is None:
            raise AppError(
                code="EVIDENCE_NOT_FOUND",
                message="Evidence record was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        wp = ev.work_package
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )

        rows = self._ai_finding_repo.list_for_evidence(session, evidence_id=ev.id)
        dtos = [self._to_finding_dto(row) for row in rows]
        act_code, req_code, catalog_supported, criteria_specs = self._resolve_criteria_specs(ev)
        return AIScreeningHistoryResponse(
            ai_inspection_enabled=bool(settings.AI_INSPECTION_ENABLED) if settings else False,
            activity_code=act_code,
            requirement_code=req_code,
            criterion_catalog_supported=catalog_supported,
            criteria_specs=criteria_specs,
            evidence_id=ev.id,
            work_package_id=wp.id,
            latest_finding=dtos[-1] if dtos else None,
            findings=dtos,
        )
