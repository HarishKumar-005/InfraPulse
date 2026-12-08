"""Pydantic schemas for evidence checklists, uploads, metadata, and inspection gating."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.inspection import HumanDecisionRead
from app.schemas.work_package import WorkPackageStatus

EvidenceMediaType = Literal["image/jpeg", "image/png"]
EvidenceSubmissionStatus = Literal["DRAFT", "SUBMITTED", "SUPERSEDED"]
EvidenceItemStatus = Literal["STORED", "REJECTED", "SUPERSEDED"]


class EvidenceItemRead(BaseModel):
    """Metadata and private storage reference for a persisted evidence photograph."""

    id: uuid.UUID
    submission_id: uuid.UUID
    work_package_id: uuid.UUID
    requirement_id: uuid.UUID
    object_key: str
    original_filename: str
    content_type: EvidenceMediaType
    size_bytes: int
    sha256: str
    width: int
    height: int
    uploaded_by: uuid.UUID
    uploaded_at: datetime
    status: EvidenceItemStatus


class EvidenceChecklistItemRead(BaseModel):
    """Single applicable requirement row with server-computed satisfaction state."""

    requirement_id: uuid.UUID
    code: str
    label: str
    description: str | None = None
    photo_guidance: str | None = None
    scope: Literal["GLOBAL", "PROJECT"] = "GLOBAL"
    overrides_global: bool = False
    is_required: bool
    display_order: int
    evidence_count: int
    is_satisfied: bool
    evidence_items: list[EvidenceItemRead]


class WorkPackageEvidenceChecklistResponse(BaseModel):
    """Authoritative work-package evidence checklist and completeness summary."""

    work_package_id: uuid.UUID
    project_id: uuid.UUID
    work_package_status: WorkPackageStatus
    activity_type_id: uuid.UUID
    activity_code: str
    activity_name: str
    active_submission_id: uuid.UUID | None
    active_submission_number: int | None
    active_submission_status: EvidenceSubmissionStatus | None
    supersedes_submission_id: uuid.UUID | None = None
    is_snapshot: bool = False
    is_checklist_configured: bool
    mandatory_total: int
    mandatory_satisfied: int
    completeness_percent: int
    is_complete: bool
    missing_requirement_ids: list[uuid.UUID]
    items: list[EvidenceChecklistItemRead]


class EvidenceUploadResponse(BaseModel):
    """Response returned after validated image storage and metadata commit."""

    evidence: EvidenceItemRead
    checklist: WorkPackageEvidenceChecklistResponse


class WorkPackageInspectionSubmissionResponse(BaseModel):
    """Authoritative outcome of EVIDENCE_PENDING -> UNDER_INSPECTION gate evaluation."""

    work_package_id: uuid.UUID
    previous_status: WorkPackageStatus
    status: WorkPackageStatus
    transitioned_at: datetime
    mutation_status: Literal["SUBMITTED_FOR_INSPECTION", "UNCHANGED"]
    submission_id: uuid.UUID | None = None
    submission_number: int | None = None
    completeness_percent: int


class ReopenForReworkRequest(BaseModel):
    """Explicit Field Engineer acknowledgement when reopening a REWORK_REQUIRED package."""

    model_config = ConfigDict(extra="forbid")

    reviewed_rework_reasons: bool = True
    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes")
    @classmethod
    def _clean_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def _require_acknowledgement(self) -> ReopenForReworkRequest:
        if not self.reviewed_rework_reasons:
            raise ValueError(
                "Field Engineer must confirm review of the Quality Inspector's rework reasons "
                "before reopening for fresh evidence."
            )
        return self


class WorkPackageReopenResponse(BaseModel):
    """Authoritative response for REWORK_REQUIRED -> EVIDENCE_PENDING reopen transition."""

    work_package_id: uuid.UUID
    previous_status: WorkPackageStatus
    status: WorkPackageStatus
    transitioned_at: datetime
    mutation_status: Literal["REOPENED_FOR_REWORK", "UNCHANGED"]
    previous_submission_id: uuid.UUID
    previous_submission_number: int
    previous_submission_status: EvidenceSubmissionStatus
    new_submission_id: uuid.UUID
    new_submission_number: int
    new_submission_status: EvidenceSubmissionStatus
    supersedes_submission_id: uuid.UUID
    rework_decision_id: uuid.UUID
    checklist: WorkPackageEvidenceChecklistResponse


class EvidenceCycleItemRead(EvidenceItemRead):
    """Evidence item enriched with its requirement code and label for multi-cycle review."""

    requirement_code: str
    requirement_label: str
    is_required: bool


class EvidenceSubmissionCycleRead(BaseModel):
    """Chronological submission cycle with its own evidence and optional human decision."""

    submission_id: uuid.UUID
    submission_number: int
    status: EvidenceSubmissionStatus
    supersedes_submission_id: uuid.UUID | None
    submitted_by: uuid.UUID
    submitted_at: datetime
    evidence_items: list[EvidenceCycleItemRead]
    human_decision: HumanDecisionRead | None = None


class WorkPackageSubmissionHistoryResponse(BaseModel):
    """Complete chronological submission and decision lineage for an authorized work package."""

    work_package_id: uuid.UUID
    project_id: uuid.UUID
    work_package_status: WorkPackageStatus
    active_submission_id: uuid.UUID | None
    submissions: list[EvidenceSubmissionCycleRead]


InspectionTimelineRecordKind = Literal[
    "WORK_PACKAGE_OPERATION",
    "EVIDENCE_SUBMISSION",
    "AUDIT_EVENT",
    "HUMAN_DECISION",
]


class InspectionTimelineEntryRead(BaseModel):
    """Single persisted chronological entry in a work package's inspection journey."""

    entry_id: str
    record_kind: InspectionTimelineRecordKind
    stage_code: str
    title: str
    description: str
    occurred_at: datetime
    actor_user_id: uuid.UUID | None = None
    actor_display_name: str | None = None
    actor_role_code: str | None = None
    submission_id: uuid.UUID | None = None
    submission_number: int | None = None
    supersedes_submission_id: uuid.UUID | None = None
    human_decision_id: uuid.UUID | None = None
    evidence_id: uuid.UUID | None = None
    audit_event_id: uuid.UUID | None = None
    previous_status: str | None = None
    new_status: str | None = None
    reason: str | None = None
    comments: str | None = None


class WorkPackageInspectionTimelineResponse(BaseModel):
    """Persisted, cycle-aware chronological inspection timeline for an authorized package."""

    work_package_id: uuid.UUID
    project_id: uuid.UUID
    work_package_status: WorkPackageStatus
    active_submission_id: uuid.UUID | None
    total_cycles: int
    timeline: list[InspectionTimelineEntryRead]


RequirementScope = Literal["GLOBAL", "PROJECT"]


class EvidenceRequirementAdminRead(BaseModel):
    """Global baseline or project-specific evidence requirement record."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    activity_type_id: uuid.UUID
    scope: RequirementScope
    code: str
    label: str
    description: str | None = None
    photo_guidance: str | None = None
    is_required: bool
    display_order: int
    is_active: bool
    overrides_global: bool = False
    is_overridden_by_project: bool = False
    project_override_active: bool | None = None
    created_at: datetime
    updated_at: datetime


class ActivityEvidenceChecklistConfigResponse(BaseModel):
    """Inherited baseline, project overrides/additions, and effective active checklist."""

    project_id: uuid.UUID
    activity_type_id: uuid.UUID
    activity_code: str
    activity_name: str
    activity_scope: RequirementScope
    inherited_global_items: list[EvidenceRequirementAdminRead]
    project_items: list[EvidenceRequirementAdminRead]
    effective_items: list[EvidenceRequirementAdminRead]


class ProjectEvidenceRequirementCreateRequest(BaseModel):
    """Project Administrator request to add or override an activity evidence requirement."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=2, max_length=64)
    label: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    photo_guidance: str | None = Field(default=None, max_length=1000)
    is_required: bool = True
    display_order: int = Field(default=1, ge=1, le=1000)
    override_global: bool = False

    @field_validator("code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        import re

        normalized = value.strip().upper()
        if not re.match(r"^[A-Z0-9][A-Z0-9_]{1,63}$", normalized):
            raise ValueError(
                "Requirement code must be 2-64 characters of uppercase letters, digits, or '_' "
                "starting with an alphanumeric character."
            )
        return normalized

    @field_validator("label")
    @classmethod
    def _clean_label(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Requirement label must not be blank.")
        return stripped

    @field_validator("description", "photo_guidance")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class ProjectEvidenceRequirementUpdateRequest(BaseModel):
    """Project Administrator request to update or toggle a project-scoped requirement."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    photo_guidance: str | None = Field(default=None, max_length=1000)
    is_required: bool | None = None
    display_order: int | None = Field(default=None, ge=1, le=1000)
    is_active: bool | None = None

    @field_validator("label")
    @classmethod
    def _clean_optional_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Requirement label must not be blank.")
        return stripped

    @field_validator("description", "photo_guidance")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def _require_any_field(self) -> ProjectEvidenceRequirementUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("Provide at least one requirement field to update.")
        return self


class EvidenceRequirementMutationResponse(BaseModel):
    """Result of creating, updating, or deactivating a project-specific requirement."""

    requirement: EvidenceRequirementAdminRead
    mutation_status: Literal["CREATED", "UPDATED", "DEACTIVATED", "REACTIVATED", "UNCHANGED"]
    config: ActivityEvidenceChecklistConfigResponse
