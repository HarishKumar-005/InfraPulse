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
from collections import defaultdict
from typing import Any

import httpx
from fastapi import status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session, sessionmaker

from app.ai.domain.criteria import (
    DEFAULT_CRITERION_CATALOG,
    CriterionResolutionStatus,
    InspectionCriterionCatalog,
)
from app.ai.domain.vocabulary import AIExecutionStatus, VisualAssessmentOutcome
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
    AIRoutingMetadata,
    CriterionExplanationStatus,
    CriterionFinding,
    ExplanationProvider,
    ExplanationRunStatus,
    ImageInput,
    ModelAttemptRecord,
    ProviderUsageMetadata,
    VisionExplanationCriterionInput,
    VisionExplanationRequest,
    VisionExplanationResult,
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
from app.ai.providers.factory import (
    build_classifier_chain,
    build_explanation_chain,
    build_vision_provider,
    resolve_active_ai_provider_metadata,
)
from app.ai.routing.circuit_breaker import LocalUsageBudgetTracker, ModelCircuitBreaker
from app.ai.routing.error_classifier import FailureCategory
from app.ai.routing.model_chain import (
    ChainExecutionError,
    ModelCandidate,
    execute_with_model_chain,
)
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import Permission, ProjectAuthContext
from app.db.base import utc_now
from app.models.ai_finding import AIFinding
from app.repositories.ai_finding_repository import AIFindingRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.ai_inspection import (
    AIFindingRead,
    AIScreeningExecutionResponse,
    AIScreeningHistoryResponse,
    InspectionCriterionSpecRead,
    WorkPackageAIScreeningResponse,
    WorkPackageEvidenceAISummaryItem,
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
        work_package_repo: WorkPackageRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
        preparer: EvidenceInspectionPreparer | None = None,
        provider: VisionProvider | None = None,
        classifier_chain: list[VisionProvider] | None = None,
        explanation_chain: list[ExplanationProvider] | None = None,
        circuit_breaker: ModelCircuitBreaker | None = None,
        budget_tracker: LocalUsageBudgetTracker | None = None,
        catalog: InspectionCriterionCatalog = DEFAULT_CRITERION_CATALOG,
    ) -> None:
        self._storage = storage
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._ai_finding_repo = ai_finding_repo or AIFindingRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()
        self._preparer = preparer or EvidenceInspectionPreparer(
            storage=self._storage,
            evidence_repo=self._evidence_repo,
            authz_service=self._authz_service,
            catalog=catalog,
        )
        self._provider_override = provider
        self._classifier_chain_override = classifier_chain
        self._explanation_chain_override = explanation_chain
        self._circuit_breaker = circuit_breaker or ModelCircuitBreaker()
        self._budget_tracker = budget_tracker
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
                inspection_guidance=c.inspection_guidance,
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

        parsed_routing: AIRoutingMetadata | None = None
        raw_routing = getattr(row, "routing_metadata_json", None)
        if isinstance(raw_routing, dict) and raw_routing:
            parsed_routing = AIRoutingMetadata.model_validate(raw_routing)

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
            routing_metadata=parsed_routing,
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
        gemini_client: Any | None = None,
    ) -> VisionProvider:
        if self._provider_override is not None:
            return self._provider_override
        try:
            return build_vision_provider(
                settings,
                http_client=http_client,
                gemini_client=gemini_client,
            )
        except VisionProviderError as exc:
            app_code, safe_msg, http_status = _map_provider_error(exc)
            raise AppError(
                code=app_code,
                message=safe_msg,
                status_code=http_status,
            ) from exc

    def _resolve_active_provider_metadata(
        self,
        settings: Settings | None,
    ) -> tuple[str | None, str | None]:
        if self._provider_override is not None:
            return self._provider_override.provider_id, self._provider_override.model_id
        if settings is None:
            return None, None
        return resolve_active_ai_provider_metadata(settings)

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
        skip_if_already_completed: bool = False,
        idempotency_key: str | None = None,
        trigger_source: str = "MANUAL_OPERATOR",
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
        AIFinding | None,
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

        act_code, req_code, catalog_supported, criteria_specs = self._resolve_criteria_specs(ev)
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
        idem_req_id = (
            f"idem:{idempotency_key.strip()[:64]}"
            if idempotency_key and idempotency_key.strip()
            else None
        )
        if idem_req_id is not None and hasattr(self._ai_finding_repo, "find_by_request_id"):
            existing_idem = self._ai_finding_repo.find_by_request_id(
                session,
                evidence_id=ev.id,
                request_id=idem_req_id,
            )
            if existing_idem is not None and existing_idem.status in (
                AIExecutionStatus.PENDING.value,
                AIExecutionStatus.COMPLETED.value,
            ):
                session.rollback()
                return (
                    existing_idem.id,
                    wp.id,
                    wp.project_id,
                    int(existing_idem.evaluation_sequence or seq),
                    ev.sha256,
                    act_code,
                    req_code,
                    catalog_supported,
                    criteria_specs,
                    existing_idem,
                )

        if hasattr(self._ai_finding_repo, "find_active_pending_for_evidence"):
            active_pending = self._ai_finding_repo.find_active_pending_for_evidence(
                session,
                evidence_id=ev.id,
                provider_id=provider.provider_id,
                model_name=provider.model_id,
                evidence_sha256=ev.sha256,
            )
            if active_pending is not None:
                session.rollback()
                return (
                    active_pending.id,
                    wp.id,
                    wp.project_id,
                    int(active_pending.evaluation_sequence or seq),
                    ev.sha256,
                    act_code,
                    req_code,
                    catalog_supported,
                    criteria_specs,
                    active_pending,
                )

        if skip_if_already_completed and hasattr(
            self._ai_finding_repo, "find_latest_matching_completed"
        ):
            existing_done = self._ai_finding_repo.find_latest_matching_completed(
                session,
                evidence_id=ev.id,
                provider_id=provider.provider_id,
                model_name=provider.model_id,
                policy_version=settings.AI_POLICY_VERSION,
                prompt_version=prompt_version,
                evidence_sha256=ev.sha256,
            )
            if existing_done is not None:
                session.rollback()
                return (
                    existing_done.id,
                    wp.id,
                    wp.project_id,
                    int(existing_done.evaluation_sequence or seq),
                    ev.sha256,
                    act_code,
                    req_code,
                    catalog_supported,
                    criteria_specs,
                    existing_done,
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
            request_id=idem_req_id or str(correlation_id),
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
                "trigger_source": trigger_source,
                "status": AIExecutionStatus.PENDING.value,
                "is_advisory": True,
            },
        )
        session.commit()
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
            None,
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
        ai_explanations_enabled: bool = False,
        ai_classifier_fallback_enabled: bool = True,
        activity_code: str,
        requirement_code: str,
        criterion_catalog_supported: bool,
        criteria_specs: list[InspectionCriterionSpecRead],
        http_request_id: str | None,
        findings_override: tuple[CriterionFinding, ...] | None = None,
        routing_metadata: AIRoutingMetadata | None = None,
    ) -> AIScreeningExecutionResponse:
        raw_prompt_ver = getattr(provider, "prompt_version", None)
        prompt_version = (
            raw_prompt_ver.strip()[:64]
            if isinstance(raw_prompt_ver, str) and raw_prompt_ver.strip()
            else None
        )
        final_findings = findings_override if findings_override is not None else result.findings
        criterion_payload = [f.model_dump(mode="json") for f in final_findings]
        usage_payload: dict[str, Any] | None = (
            result.usage.model_dump(mode="json") if result.usage is not None else None
        )
        routing_payload: dict[str, Any] | None = (
            routing_metadata.model_dump(mode="json") if routing_metadata is not None else None
        )
        completed_at = utc_now()
        try:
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
                routing_metadata_json=routing_payload,
                completed_at=completed_at,
            )
        except TypeError:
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
        audit_details: dict[str, Any] = {
            "ai_finding_id": str(finding.id),
            "evidence_id": str(evidence_id),
            "work_package_id": str(work_package_id),
            "evaluation_sequence": evaluation_sequence,
            "correlation_id": str(correlation_id),
            "provider_id": result.provider_id,
            "model_name": result.model_id,
            "policy_version": request.policy_version,
            "status": AIExecutionStatus.COMPLETED.value,
            "findings_count": len(final_findings),
            "latency_ms": result.latency_ms,
            "is_advisory": True,
        }
        if routing_metadata is not None:
            audit_details["explanation_status"] = routing_metadata.explanation_status.value
            audit_details["explanation_provider_id"] = routing_metadata.explanation_provider_id
            audit_details["explanation_model_name"] = routing_metadata.explanation_model_name
            audit_details["classification_attempts_count"] = len(
                routing_metadata.classification_attempts
            )
            audit_details["explanation_attempts_count"] = len(
                routing_metadata.explanation_attempts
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
            details=audit_details,
        )
        session.commit()
        return AIScreeningExecutionResponse(
            ai_inspection_enabled=ai_inspection_enabled,
            ai_explanations_enabled=ai_explanations_enabled,
            ai_classifier_fallback_enabled=ai_classifier_fallback_enabled,
            active_provider_id=result.provider_id,
            active_model_name=result.model_id,
            activity_code=activity_code,
            requirement_code=requirement_code,
            criterion_catalog_supported=criterion_catalog_supported,
            criteria_specs=criteria_specs,
            evidence_id=evidence_id,
            work_package_id=work_package_id,
            execution_reused=False,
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
        routing_metadata: AIRoutingMetadata | None = None,
    ) -> None:
        session.rollback()
        safe_message = sanitize_provider_error_message(error_message)
        safe_code = error_code.strip()[:64] or "ai_screening_failed"
        routing_payload: dict[str, Any] | None = (
            routing_metadata.model_dump(mode="json") if routing_metadata is not None else None
        )
        try:
            try:
                self._ai_finding_repo.mark_failed(
                    session,
                    finding_id=finding_id,
                    error_code=safe_code,
                    error_message=safe_message,
                    routing_metadata_json=routing_payload,
                    completed_at=utc_now(),
                )
            except TypeError:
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

    def _resolve_classifier_providers(
        self,
        settings: Settings,
        *,
        http_client: httpx.AsyncClient | None,
        gemini_client: Any | None = None,
    ) -> list[VisionProvider]:
        if self._classifier_chain_override is not None:
            return list(self._classifier_chain_override)
        if self._provider_override is not None:
            return [self._provider_override]
        chain = build_classifier_chain(
            settings,
            http_client=http_client,
            gemini_client=gemini_client,
        )
        if not chain:
            # Delegate to single-provider resolver so exact error codes/messages match legacy tests.
            return [
                self._resolve_provider(
                    settings,
                    http_client=http_client,
                    gemini_client=gemini_client,
                )
            ]
        return chain

    def _resolve_explanation_providers(
        self,
        settings: Settings,
        *,
        gemini_client: Any | None = None,
    ) -> list[ExplanationProvider]:
        if self._explanation_chain_override is not None:
            return list(self._explanation_chain_override)
        if not settings.AI_EXPLANATIONS_ENABLED:
            return []
        return list(build_explanation_chain(settings, gemini_client=gemini_client))

    async def _run_explanation_chain(
        self,
        *,
        settings: Settings,
        bundle: PreparedEvidenceBundle,
        correlation_id: uuid.UUID,
        provider_request: VisionInspectionRequest,
        classification_result: VisionInspectionResult,
        classification_prompt_version: str | None,
        classification_attempts: tuple[ModelAttemptRecord, ...],
        gemini_client: Any | None,
    ) -> tuple[tuple[CriterionFinding, ...], AIRoutingMetadata]:
        """Run Chain B for applicable criteria without ever failing or altering classifications."""
        spec_by_id = {c.criterion_id: c for c in bundle.context.visual_criteria}
        explain_enabled = settings.AI_EXPLANATIONS_ENABLED or (
            self._explanation_chain_override is not None
        )
        if not explain_enabled:
            routing = AIRoutingMetadata(
                classification_provider_id=classification_result.provider_id,
                classification_model_name=classification_result.model_id,
                classification_prompt_version=classification_prompt_version,
                classification_attempts=classification_attempts,
                explanation_status=ExplanationRunStatus.DISABLED,
            )
            return classification_result.findings, routing

        # Select criteria warranting explanation to conserve generative model quota.
        target_findings: list[CriterionFinding] = []
        skipped_satisfied_ids: set[str] = set()
        for f in classification_result.findings:
            if (
                f.outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED
                and not settings.AI_EXPLAIN_SATISFIED_CRITERIA
            ):
                skipped_satisfied_ids.add(f.criterion_id)
            elif f.outcome in (
                VisualAssessmentOutcome.VISIBLE_ISSUE,
                VisualAssessmentOutcome.INCONCLUSIVE,
                VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
                VisualAssessmentOutcome.VISIBLY_SATISFIED,
            ):
                target_findings.append(f)

        if not target_findings:
            updated = tuple(
                f.model_copy(
                    update={"explanation_status": CriterionExplanationStatus.SKIPPED_SATISFIED}
                )
                if f.criterion_id in skipped_satisfied_ids
                else f
                for f in classification_result.findings
            )
            routing = AIRoutingMetadata(
                classification_provider_id=classification_result.provider_id,
                classification_model_name=classification_result.model_id,
                classification_prompt_version=classification_prompt_version,
                classification_attempts=classification_attempts,
                explanation_status=ExplanationRunStatus.SKIPPED_NO_APPLICABLE_CRITERIA,
            )
            return updated, routing

        exp_providers = self._resolve_explanation_providers(settings, gemini_client=gemini_client)
        if not exp_providers:
            updated = tuple(
                f.model_copy(
                    update={
                        "explanation_status": (
                            CriterionExplanationStatus.SKIPPED_SATISFIED
                            if f.criterion_id in skipped_satisfied_ids
                            else CriterionExplanationStatus.UNAVAILABLE
                        ),
                        "explanation_error_code": (
                            None
                            if f.criterion_id in skipped_satisfied_ids
                            else FailureCategory.UNCONFIGURED.value
                        ),
                    }
                )
                for f in classification_result.findings
            )
            routing = AIRoutingMetadata(
                classification_provider_id=classification_result.provider_id,
                classification_model_name=classification_result.model_id,
                classification_prompt_version=classification_prompt_version,
                classification_attempts=classification_attempts,
                explanation_status=ExplanationRunStatus.UNAVAILABLE,
                explanation_error_code=FailureCategory.UNCONFIGURED.value,
                explanation_error_message=(
                    "No multimodal explanation models are configured with credentials."
                ),
            )
            return updated, routing

        exp_request = VisionExplanationRequest(
            correlation_id=correlation_id,
            activity_code=bundle.context.activity_code,
            requirement_code=bundle.context.requirement_code,
            criteria=tuple(
                VisionExplanationCriterionInput(
                    criterion_id=f.criterion_id,
                    name=spec_by_id[f.criterion_id].name,
                    description=spec_by_id[f.criterion_id].description,
                    inspection_guidance=spec_by_id[f.criterion_id].inspection_guidance,
                    classifier_outcome=f.outcome,
                    classifier_provider_id=classification_result.provider_id,
                    classifier_model_id=classification_result.model_id,
                )
                for f in target_findings
                if f.criterion_id in spec_by_id
            ),
            images=provider_request.images,
            policy_version=bundle.context.policy_version,
            activity_name=bundle.context.activity_name,
            requirement_label=bundle.context.requirement_label,
            requirement_description=bundle.context.requirement_description,
            photo_guidance=bundle.context.photo_guidance,
        )

        def _make_invoke(ep: ExplanationProvider) -> Any:
            async def _call() -> VisionExplanationResult:
                res = await ep.explain(exp_request)
                res.validate_against_request(exp_request)
                return res

            return _call

        candidates = [
            ModelCandidate(
                provider_id=ep.provider_id,
                model_id=ep.model_id,
                invoke=_make_invoke(ep),
                estimated_tokens=settings.GEMINI_EXPLANATION_MAX_OUTPUT_TOKENS + 1500,
                quota_scope_id=settings.resolve_provider_quota_scope(ep.provider_id),
            )
            for ep in exp_providers
        ]

        try:
            chain_res = await execute_with_model_chain(
                task_type="explanation",
                candidates=candidates,
                circuit_breaker=self._circuit_breaker,
                budget_tracker=self._budget_tracker,
                max_attempts_per_model=settings.AI_MODEL_CHAIN_MAX_ATTEMPTS_PER_MODEL,
                max_fallbacks=settings.AI_MODEL_CHAIN_MAX_FALLBACKS,
                max_total_attempts=settings.AI_MODEL_CHAIN_MAX_TOTAL_ATTEMPTS,
                token_extractor=lambda r: (
                    int(r.usage.total_tokens)
                    if r.usage and r.usage.total_tokens is not None
                    else 0
                ),
            )
        except ChainExecutionError as exc:
            fail_status = (
                CriterionExplanationStatus.ALL_MODELS_UNAVAILABLE
                if exc.all_models_unavailable
                else CriterionExplanationStatus.UNAVAILABLE
            )
            run_status = (
                ExplanationRunStatus.ALL_MODELS_UNAVAILABLE
                if exc.all_models_unavailable
                else ExplanationRunStatus.UNAVAILABLE
            )
            err_code = (
                exc.last_error.category.value
                if exc.last_error is not None
                else FailureCategory.UNKNOWN_ERROR.value
            )
            err_msg = (
                exc.last_error.safe_message
                if exc.last_error is not None
                else "Explanation generation failed across configured models."
            )
            updated = tuple(
                f.model_copy(
                    update={
                        "explanation_status": (
                            CriterionExplanationStatus.SKIPPED_SATISFIED
                            if f.criterion_id in skipped_satisfied_ids
                            else fail_status
                        ),
                        "explanation_error_code": (
                            None if f.criterion_id in skipped_satisfied_ids else err_code
                        ),
                    }
                )
                for f in classification_result.findings
            )
            routing = AIRoutingMetadata(
                classification_provider_id=classification_result.provider_id,
                classification_model_name=classification_result.model_id,
                classification_prompt_version=classification_prompt_version,
                classification_attempts=classification_attempts,
                explanation_status=run_status,
                explanation_error_code=err_code,
                explanation_error_message=err_msg,
                explanation_attempts=exc.attempts,
            )
            return updated, routing

        exp_result = chain_res.value
        exp_by_id = {item.criterion_id: item for item in exp_result.explanations}
        merged: list[CriterionFinding] = []
        for f in classification_result.findings:
            exp_item = exp_by_id.get(f.criterion_id)
            if exp_item is not None:
                merged.append(
                    f.model_copy(
                        update={
                            "criterion_name": exp_item.criterion_name,
                            "visual_observation": exp_item.visual_observation,
                            "reason_flagged": exp_item.reason_flagged,
                            "suggested_inspection_focus": exp_item.suggested_inspection_focus,
                            "uncertainty_or_limitation": exp_item.uncertainty_or_limitation,
                            "evidence_refs": exp_item.evidence_refs,
                            "classification_consistency": exp_item.classification_consistency,
                            "explanation_status": CriterionExplanationStatus.COMPLETED,
                            "explanation_provider_id": exp_result.provider_id,
                            "explanation_model_name": exp_result.model_id,
                            "explanation_prompt_version": exp_result.prompt_version,
                            "explanation_error_code": None,
                        }
                    )
                )
            elif f.criterion_id in skipped_satisfied_ids:
                merged.append(
                    f.model_copy(
                        update={"explanation_status": CriterionExplanationStatus.SKIPPED_SATISFIED}
                    )
                )
            else:
                merged.append(
                    f.model_copy(
                        update={"explanation_status": CriterionExplanationStatus.UNAVAILABLE}
                    )
                )

        routing = AIRoutingMetadata(
            classification_provider_id=classification_result.provider_id,
            classification_model_name=classification_result.model_id,
            classification_prompt_version=classification_prompt_version,
            classification_attempts=classification_attempts,
            explanation_status=ExplanationRunStatus.COMPLETED,
            explanation_provider_id=exp_result.provider_id,
            explanation_model_name=exp_result.model_id,
            explanation_prompt_version=exp_result.prompt_version,
            explanation_latency_ms=exp_result.latency_ms,
            explanation_attempts=chain_res.attempts,
            usage_budget_snapshot=chain_res.budget_snapshot,
        )
        return tuple(merged), routing

    async def trigger_screening(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
        gemini_client: Any | None = None,
        http_request_id: str | None = None,
        skip_if_already_completed: bool = False,
        idempotency_key: str | None = None,
        trigger_source: str = "MANUAL_OPERATOR",
        allow_submission_auto_trigger: bool = False,
    ) -> AIScreeningExecutionResponse:
        """Execute an authorized advisory AI screening request with dual-chain failover."""
        if not settings.AI_INSPECTION_ENABLED:
            raise AppError(
                code="AI_INSPECTION_DISABLED",
                message="Advisory AI visual inspection screening is currently disabled.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        has_manual_perm = Permission.AI_SCREENING_RUN in auth.permissions
        if Permission.EVIDENCE_READ not in auth.permissions or (
            not has_manual_perm and not allow_submission_auto_trigger
        ):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required permission 'ai_screening:run' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        classifier_providers = self._resolve_classifier_providers(
            settings,
            http_client=http_client,
            gemini_client=gemini_client,
        )
        provider = classifier_providers[0]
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
            reused_row,
        ) = await run_in_threadpool(
            self._create_pending_execution,
            session,
            auth=auth,
            evidence_id=evidence_id,
            provider=provider,
            settings=settings,
            correlation_id=correlation_id,
            http_request_id=http_request_id,
            skip_if_already_completed=skip_if_already_completed,
            idempotency_key=idempotency_key,
            trigger_source=trigger_source,
        )

        if reused_row is not None:
            return AIScreeningExecutionResponse(
                ai_inspection_enabled=settings.AI_INSPECTION_ENABLED,
                ai_explanations_enabled=settings.AI_EXPLANATIONS_ENABLED,
                ai_classifier_fallback_enabled=settings.AI_CLASSIFIER_FALLBACK_ENABLED,
                active_provider_id=reused_row.provider_id or provider.provider_id,
                active_model_name=reused_row.model_name or provider.model_id,
                activity_code=act_code,
                requirement_code=req_code,
                criterion_catalog_supported=catalog_supported,
                criteria_specs=criteria_specs,
                evidence_id=evidence_id,
                work_package_id=wp_id,
                execution_reused=True,
                finding=self._to_finding_dto(reused_row),
            )

        classification_attempts: tuple[ModelAttemptRecord, ...] = ()
        winning_provider: VisionProvider = provider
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

            provider_by_key = {(p.provider_id, p.model_id): p for p in classifier_providers}

            def _make_cls_invoke(cp: VisionProvider) -> Any:
                async def _call() -> VisionInspectionResult:
                    res = await cp.evaluate(provider_request)
                    res.validate_against_request(provider_request)
                    return res

                return _call

            cls_estimated_tokens = 1500 * max(1, len(provider_request.images))
            cls_candidates = [
                ModelCandidate(
                    provider_id=cp.provider_id,
                    model_id=cp.model_id,
                    invoke=_make_cls_invoke(cp),
                    estimated_tokens=cls_estimated_tokens,
                    quota_scope_id=settings.resolve_provider_quota_scope(cp.provider_id),
                )
                for cp in classifier_providers
            ]
            # Always route single- and multi-provider Chain A through execute_with_model_chain
            # so circuit breaking and shared (quota_scope_id, provider_id, model_id) budgets
            # are never silently bypassed.
            chain_out = await execute_with_model_chain(
                task_type="classification",
                candidates=cls_candidates,
                circuit_breaker=self._circuit_breaker,
                budget_tracker=self._budget_tracker,
                max_attempts_per_model=settings.AI_MODEL_CHAIN_MAX_ATTEMPTS_PER_MODEL,
                max_fallbacks=settings.AI_MODEL_CHAIN_MAX_FALLBACKS,
                max_total_attempts=settings.AI_MODEL_CHAIN_MAX_TOTAL_ATTEMPTS,
                token_extractor=lambda r: (
                    int(r.usage.total_tokens)
                    if r.usage and r.usage.total_tokens is not None
                    else 0
                ),
            )
            result = chain_out.value
            classification_attempts = chain_out.attempts
            winning_provider = provider_by_key.get(
                (chain_out.provider_id, chain_out.model_id), provider
            )
        except ChainExecutionError as chain_exc:
            raw_err = chain_exc.original_exception
            if isinstance(raw_err, VisionProviderError):
                app_code, safe_msg, http_status = _map_provider_error(raw_err)
                err_code = raw_err.code
            elif isinstance(raw_err, ValueError) and not (
                chain_exc.last_error is not None
                and chain_exc.last_error.category == FailureCategory.UNCONFIGURED
            ):
                app_code = "AI_PROVIDER_ERROR"
                err_code = "vision_invalid_response"
                safe_msg = sanitize_provider_error_message(
                    f"Provider returned an invalid inspection result: {raw_err}"
                )
                http_status = status.HTTP_502_BAD_GATEWAY
            else:
                err_code = (
                    chain_exc.last_error.category.value
                    if chain_exc.last_error is not None
                    else FailureCategory.UNKNOWN_ERROR.value
                )
                safe_msg = (
                    chain_exc.last_error.safe_message
                    if chain_exc.last_error is not None
                    else "All configured classification models are temporarily unavailable."
                )
                app_code = (
                    "AI_PROVIDER_RATE_LIMITED"
                    if err_code in (
                        FailureCategory.QUOTA_RPM_LIMITED.value,
                        FailureCategory.QUOTA_TPM_LIMITED.value,
                        FailureCategory.QUOTA_RPD_EXHAUSTED.value,
                        FailureCategory.RATE_LIMITED.value,
                    )
                    else "AI_PROVIDER_UNAVAILABLE"
                )
                http_status = (
                    status.HTTP_429_TOO_MANY_REQUESTS
                    if app_code == "AI_PROVIDER_RATE_LIMITED"
                    else status.HTTP_503_SERVICE_UNAVAILABLE
                )
            fail_routing = AIRoutingMetadata(
                classification_provider_id=provider.provider_id,
                classification_model_name=provider.model_id,
                classification_attempts=chain_exc.attempts,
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
                error_code=err_code,
                error_message=safe_msg,
                http_request_id=http_request_id,
                routing_metadata=fail_routing,
            )
            raise AppError(code=app_code, message=safe_msg, status_code=http_status) from chain_exc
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

        cls_prompt_raw = getattr(winning_provider, "prompt_version", None)
        cls_prompt_version = (
            cls_prompt_raw.strip()[:64]
            if isinstance(cls_prompt_raw, str) and cls_prompt_raw.strip()
            else None
        )
        merged_findings, routing_metadata = await self._run_explanation_chain(
            settings=settings,
            bundle=bundle,
            correlation_id=correlation_id,
            provider_request=provider_request,
            classification_result=result,
            classification_prompt_version=cls_prompt_version,
            classification_attempts=classification_attempts,
            gemini_client=gemini_client,
        )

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
            provider=winning_provider,
            request=provider_request,
            result=result,
            ai_inspection_enabled=settings.AI_INSPECTION_ENABLED,
            ai_explanations_enabled=settings.AI_EXPLANATIONS_ENABLED,
            ai_classifier_fallback_enabled=settings.AI_CLASSIFIER_FALLBACK_ENABLED,
            activity_code=act_code,
            requirement_code=req_code,
            criterion_catalog_supported=catalog_supported,
            criteria_specs=criteria_specs,
            http_request_id=http_request_id,
            findings_override=merged_findings,
            routing_metadata=routing_metadata,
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
        active_provider_id, active_model_name = self._resolve_active_provider_metadata(settings)
        return AIScreeningHistoryResponse(
            ai_inspection_enabled=bool(settings.AI_INSPECTION_ENABLED) if settings else False,
            ai_explanations_enabled=bool(settings.AI_EXPLANATIONS_ENABLED) if settings else False,
            ai_classifier_fallback_enabled=(
                bool(settings.AI_CLASSIFIER_FALLBACK_ENABLED) if settings else True
            ),
            active_provider_id=active_provider_id,
            active_model_name=active_model_name,
            activity_code=act_code,
            requirement_code=req_code,
            criterion_catalog_supported=catalog_supported,
            criteria_specs=criteria_specs,
            evidence_id=ev.id,
            work_package_id=wp.id,
            latest_finding=dtos[-1] if dtos else None,
            findings=dtos,
        )

    def list_work_package_screening_summary(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        settings: Settings | None = None,
    ) -> WorkPackageAIScreeningResponse:
        """Return batched latest advisory AI findings across all stored evidence in a WP."""
        if (
            Permission.WORK_PACKAGE_READ not in auth.permissions
            or Permission.EVIDENCE_READ not in auth.permissions
        ):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing required permission 'evidence:read' for this project.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )

        stored_items = self._evidence_repo.list_stored_evidence_for_work_package_ai(
            session,
            work_package_id=wp.id,
            project_id=auth.project_id,
        )
        evidence_ids = [ev.id for ev in stored_items]
        if hasattr(self._ai_finding_repo, "list_for_evidence_ids"):
            all_findings = self._ai_finding_repo.list_for_evidence_ids(
                session,
                evidence_ids=evidence_ids,
            )
        else:
            all_findings = [
                f
                for eid in evidence_ids
                for f in self._ai_finding_repo.list_for_evidence(session, evidence_id=eid)
            ]

        findings_by_ev: dict[uuid.UUID, list[AIFinding]] = defaultdict(list)
        for row in all_findings:
            findings_by_ev[row.evidence_id].append(row)

        summary_items: list[WorkPackageEvidenceAISummaryItem] = []
        has_pending_runs = False
        for ev in stored_items:
            ev_rows = findings_by_ev.get(ev.id, [])
            latest_dto = self._to_finding_dto(ev_rows[-1]) if ev_rows else None
            if latest_dto is not None and latest_dto.status == AIExecutionStatus.PENDING:
                has_pending_runs = True
            act_code, req_code, catalog_supported, specs = self._resolve_criteria_specs(ev)
            summary_items.append(
                WorkPackageEvidenceAISummaryItem(
                    evidence_id=ev.id,
                    submission_id=ev.submission_id,
                    requirement_id=ev.requirement_id,
                    activity_code=act_code,
                    requirement_code=req_code,
                    criterion_catalog_supported=catalog_supported,
                    has_visual_criteria=any(
                        s.verification_method.value == "VISUAL" for s in specs
                    ),
                    has_non_visual_criteria=any(
                        s.verification_method.value != "VISUAL" for s in specs
                    ),
                    run_count=len(ev_rows),
                    latest_finding=latest_dto,
                )
            )

        active_provider_id, active_model_name = self._resolve_active_provider_metadata(settings)
        return WorkPackageAIScreeningResponse(
            ai_inspection_enabled=bool(settings.AI_INSPECTION_ENABLED) if settings else False,
            ai_explanations_enabled=bool(settings.AI_EXPLANATIONS_ENABLED) if settings else False,
            ai_classifier_fallback_enabled=(
                bool(settings.AI_CLASSIFIER_FALLBACK_ENABLED) if settings else True
            ),
            active_provider_id=active_provider_id,
            active_model_name=active_model_name,
            work_package_id=wp.id,
            has_pending_runs=has_pending_runs,
            items=summary_items,
        )

    async def screen_submission_evidence_background(
        self,
        *,
        session_factory: sessionmaker[Session],
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        submission_id: uuid.UUID,
        settings: Settings,
        http_client: httpx.AsyncClient | None = None,
        gemini_client: Any | None = None,
        http_request_id: str | None = None,
    ) -> None:
        """Screen newly submitted visual evidence asynchronously without blocking submission."""
        if not settings.AI_INSPECTION_ENABLED:
            return
        try:
            self._resolve_provider(
                settings,
                http_client=http_client,
                gemini_client=gemini_client,
            )
        except AppError as exc:
            logger.warning(
                "Skipping background submission AI screening work_package_id=%s: %s",
                work_package_id,
                exc.code,
            )
            return

        def _collect_eligible_evidence_ids() -> list[uuid.UUID]:
            with session_factory() as read_db:
                try:
                    stored = self._evidence_repo.list_stored_evidence_for_submission(
                        read_db,
                        work_package_id=work_package_id,
                        submission_id=submission_id,
                    )
                    eligible: list[uuid.UUID] = []
                    for ev in stored:
                        _, _, catalog_supported, specs = self._resolve_criteria_specs(ev)
                        if catalog_supported and any(
                            s.verification_method.value == "VISUAL" for s in specs
                        ):
                            eligible.append(ev.id)
                    return eligible
                finally:
                    read_db.rollback()

        eligible_ids = await run_in_threadpool(_collect_eligible_evidence_ids)
        if not eligible_ids:
            return

        sem = asyncio.Semaphore(max(1, settings.AI_MAX_CONCURRENCY))

        async def _screen_one(ev_id: uuid.UUID) -> None:
            async with sem:
                with session_factory() as item_db:
                    try:
                        await self.trigger_screening(
                            item_db,
                            auth=auth,
                            evidence_id=ev_id,
                            settings=settings,
                            http_client=http_client,
                            gemini_client=gemini_client,
                            http_request_id=http_request_id,
                            skip_if_already_completed=True,
                            trigger_source="SUBMISSION_AUTO_SCREENING",
                            allow_submission_auto_trigger=True,
                        )
                    except AppError as exc:
                        logger.warning(
                            "Submission AI screening did not complete evidence_id=%s code=%s",
                            ev_id,
                            exc.code,
                        )
                    except Exception:  # noqa: BLE001
                        logger.exception(
                            "Unexpected error in background AI screening evidence_id=%s",
                            ev_id,
                        )

        await asyncio.gather(*(_screen_one(eid) for eid in eligible_ids))
