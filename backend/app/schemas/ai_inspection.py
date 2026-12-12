"""Pydantic API schemas for advisory AI evidence inspection screening."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ai.domain.vocabulary import (
    AIExecutionStatus,
    RequiredEvidenceKind,
    VerificationMethod,
)
from app.ai.providers.base import CriterionFinding, ProviderUsageMetadata

ADVISORY_SCREENING_NOTICE = (
    "AI ADVISORY - NON-BINDING. Automated visual screening assists review only and never "
    "approves, rejects, or authorizes work packages or payments. Only an authorized Quality "
    "Inspector may record a final inspection decision."
)


class AIScreeningTriggerRequest(BaseModel):
    """Strict empty trigger payload rejecting client-supplied provider/image/prompt overrides."""

    model_config = ConfigDict(extra="forbid")


class InspectionCriterionSpecRead(BaseModel):
    """Sanitized catalog specification for a visual, instrument, or deterministic criterion."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str
    name: str
    description: str
    verification_method: VerificationMethod
    required_evidence_type: RequiredEvidenceKind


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
    activity_code: str = ""
    requirement_code: str = ""
    criterion_catalog_supported: bool = True
    criteria_specs: list[InspectionCriterionSpecRead] = Field(default_factory=list)
    evidence_id: uuid.UUID
    work_package_id: uuid.UUID
    finding: AIFindingRead


class AIScreeningHistoryResponse(BaseModel):
    """Deterministic history of advisory AI screening executions for one evidence record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    is_advisory: Literal[True] = True
    advisory_notice: str = ADVISORY_SCREENING_NOTICE
    ai_inspection_enabled: bool = False
    activity_code: str = ""
    requirement_code: str = ""
    criterion_catalog_supported: bool = True
    criteria_specs: list[InspectionCriterionSpecRead] = Field(default_factory=list)
    evidence_id: uuid.UUID
    work_package_id: uuid.UUID
    latest_finding: AIFindingRead | None
    findings: list[AIFindingRead]
