"""Pydantic API schemas for advisory AI evidence inspection screening."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ai.domain.vocabulary import (
    AIExecutionStatus,
    RequiredEvidenceKind,
    VerificationMethod,
)
from app.ai.providers.base import (
    AIRoutingMetadata,
    CriterionFinding,
    ProviderUsageMetadata,
)

ADVISORY_SCREENING_NOTICE = (
    "AI ADVISORY - NON-BINDING. Automated visual screening assists review only and never "
    "approves, rejects, or authorizes work packages or payments. Only an authorized Quality "
    "Inspector may record a final inspection decision."
)


class AIScreeningTriggerRequest(BaseModel):
    """Strict trigger payload rejecting client-supplied provider/image/prompt overrides."""

    model_config = ConfigDict(extra="forbid")

    skip_if_already_completed: bool = False
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=64)

    @field_validator("idempotency_key", mode="before")
    @classmethod
    def _clean_idempotency_key(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        return value


class InspectionCriterionSpecRead(BaseModel):
    """Sanitized catalog specification for a visual, instrument, or deterministic criterion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str
    name: str
    description: str
    verification_method: VerificationMethod
    required_evidence_type: RequiredEvidenceKind
    inspection_guidance: str | None = None


class AIFindingRead(BaseModel):
    """Sanitized, provider-independent advisory screening record returned by APIs."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: uuid.UUID
    evidence_id: uuid.UUID
    evaluation_sequence: int | None
    request_id: str | None
    status: AIExecutionStatus
    is_advisory: Literal[True] = True
    provider_id: str | None
    model_name: str
    model_version: str | None
    preprocessing_version: str
    policy_version: str | None
    prompt_version: str | None
    evidence_sha256: str | None
    latency_ms: int | None
    usage: ProviderUsageMetadata | None = None
    routing_metadata: AIRoutingMetadata | None = None
    criterion_findings: list[CriterionFinding] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class AIScreeningExecutionResponse(BaseModel):
    """API response after an explicit advisory AI screening request completes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_advisory: Literal[True] = True
    advisory_notice: str = ADVISORY_SCREENING_NOTICE
    ai_inspection_enabled: bool = False
    ai_explanations_enabled: bool = False
    ai_classifier_fallback_enabled: bool = True
    active_provider_id: str | None = None
    active_model_name: str | None = None
    activity_code: str = ""
    requirement_code: str = ""
    criterion_catalog_supported: bool = True
    criteria_specs: list[InspectionCriterionSpecRead] = Field(default_factory=list)
    evidence_id: uuid.UUID
    work_package_id: uuid.UUID
    execution_reused: bool = False
    finding: AIFindingRead


class AIScreeningHistoryResponse(BaseModel):
    """Deterministic history of advisory AI screening executions for one evidence record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_advisory: Literal[True] = True
    advisory_notice: str = ADVISORY_SCREENING_NOTICE
    ai_inspection_enabled: bool = False
    ai_explanations_enabled: bool = False
    ai_classifier_fallback_enabled: bool = True
    active_provider_id: str | None = None
    active_model_name: str | None = None
    activity_code: str = ""
    requirement_code: str = ""
    criterion_catalog_supported: bool = True
    criteria_specs: list[InspectionCriterionSpecRead] = Field(default_factory=list)
    evidence_id: uuid.UUID
    work_package_id: uuid.UUID
    latest_finding: AIFindingRead | None
    findings: list[AIFindingRead]


class WorkPackageEvidenceAISummaryItem(BaseModel):
    """Compact advisory AI status & latest finding summary for one evidence record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    evidence_id: uuid.UUID
    submission_id: uuid.UUID
    requirement_id: uuid.UUID
    activity_code: str
    requirement_code: str
    criterion_catalog_supported: bool
    has_visual_criteria: bool
    has_non_visual_criteria: bool
    run_count: int = 0
    latest_finding: AIFindingRead | None = None


class WorkPackageAIScreeningResponse(BaseModel):
    """Batched advisory AI status across stored evidence items in a work package."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_advisory: Literal[True] = True
    advisory_notice: str = ADVISORY_SCREENING_NOTICE
    ai_inspection_enabled: bool = False
    ai_explanations_enabled: bool = False
    ai_classifier_fallback_enabled: bool = True
    active_provider_id: str | None = None
    active_model_name: str | None = None
    work_package_id: uuid.UUID
    has_pending_runs: bool = False
    items: list[WorkPackageEvidenceAISummaryItem] = Field(default_factory=list)
