"""Pydantic schemas for evidence checklists, uploads, metadata, and inspection gating."""
from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.capture import Assessment
from app.schemas.inspection import HumanDecisionRead
from app.schemas.work_package import WorkPackageStatus

EvidenceMediaType = Literal["image/jpeg", "image/png"]
EvidenceSubmissionStatus = Literal["DRAFT", "SUBMITTED", "SUPERSEDED"]
EvidenceItemStatus = Literal["STORED", "REJECTED", "SUPERSEDED"]

EvidenceCaptureMethod = Literal["IN_APP_CAMERA", "EXISTING_PHOTO"]
LocationProvenance = Literal[
    "CAPTURE_TIME_DEVICE_FIX",
    "SUBMISSION_TIME_DEVICE_FIX",
    "NONE",
]
LocationStatus = Literal[
    "ACQUIRED",
    "POOR_ACCURACY",
    "PERMISSION_DENIED",
    "PERMISSION_UNAVAILABLE",
    "TIMEOUT",
    "POSITION_UNAVAILABLE",
    "UNSUPPORTED",
    "INSECURE_CONTEXT",
    "SKIPPED",
    "INVALID",
    "STALE",
]
GeofenceStatus = Literal[
    "WITHIN_ZONE",
    "OUTSIDE_ZONE",
    "BOUNDARY_UNCERTAIN",
    "LOW_ACCURACY",
    "NOT_CHECKED",
    "INVALID_LOCATION",
    "ZONE_UNAVAILABLE",
    "CHECK_FAILED",
]
GeofenceTriggerSource = Literal["UPLOAD", "RE_EVALUATION"]

MAX_LOCATION_ACCURACY_M = 100_000.0
POOR_ACCURACY_THRESHOLD_M = 100.0
MAX_CAPTURE_AFTER_FIX_MS = 300_000
MAX_FIX_AFTER_CAPTURE_MS = 60_000
MAX_CLIENT_DELTA_DRIFT_MS = 1_000


class EvidenceLocationMetadataInput(BaseModel):
    """Strict validated schema for Geo-01 per-photo location metadata."""

    model_config = ConfigDict(extra="forbid")

    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    location_acquired_at: datetime | None = None
    photo_captured_at: datetime | None = None
    capture_method: EvidenceCaptureMethod
    location_provenance: LocationProvenance
    location_status: LocationStatus
    timestamp_delta_ms: int | None = None
    status_detail: str | None = Field(default=None, max_length=500)

    @field_validator("latitude", "longitude", "accuracy_m", mode="before")
    @classmethod
    def _reject_bool_numeric(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("Numeric location fields cannot be booleans.")
        return value

    @field_validator("timestamp_delta_ms", mode="before")
    @classmethod
    def _reject_bool_delta(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("timestamp_delta_ms cannot be a boolean.")
        return value

    @field_validator("latitude")
    @classmethod
    def _validate_latitude(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value) or value < -90.0 or value > 90.0:
            raise ValueError("latitude must be a finite WGS84 value between -90 and 90.")
        return float(value)

    @field_validator("longitude")
    @classmethod
    def _validate_longitude(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value) or value < -180.0 or value > 180.0:
            raise ValueError("longitude must be a finite WGS84 value between -180 and 180.")
        return float(value)

    @field_validator("accuracy_m")
    @classmethod
    def _validate_accuracy(cls, value: float | None) -> float | None:
        if value is None:
            return None
        if not math.isfinite(value) or value <= 0.0 or value > MAX_LOCATION_ACCURACY_M:
            raise ValueError(
                f"accuracy_m must be finite, > 0, and <= {int(MAX_LOCATION_ACCURACY_M)} metres."
            )
        return float(value)

    @field_validator("location_acquired_at", "photo_captured_at")
    @classmethod
    def _require_utc_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timestamps must include explicit timezone information (UTC).")
        return value.astimezone(UTC)

    @field_validator("status_detail")
    @classmethod
    def _clean_status_detail(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def _validate_location_semantics(self) -> EvidenceLocationMetadataInput:
        fix_statuses = {"ACQUIRED", "POOR_ACCURACY"}
        no_fix_statuses = {
            "PERMISSION_DENIED",
            "PERMISSION_UNAVAILABLE",
            "TIMEOUT",
            "POSITION_UNAVAILABLE",
            "UNSUPPORTED",
            "INSECURE_CONTEXT",
            "SKIPPED",
            "INVALID",
            "STALE",
        }

        if self.capture_method == "IN_APP_CAMERA" and (
            self.location_provenance == "SUBMISSION_TIME_DEVICE_FIX"
        ):
            raise ValueError(
                "IN_APP_CAMERA uploads cannot claim SUBMISSION_TIME_DEVICE_FIX provenance."
            )
        if self.capture_method == "EXISTING_PHOTO" and (
            self.location_provenance == "CAPTURE_TIME_DEVICE_FIX"
        ):
            raise ValueError(
                "EXISTING_PHOTO uploads cannot claim CAPTURE_TIME_DEVICE_FIX provenance."
            )

        if self.location_provenance == "NONE":
            if self.location_status not in no_fix_statuses:
                raise ValueError(
                    "NONE provenance requires a non-acquired location_status "
                    "(e.g. SKIPPED or TIMEOUT)."
                )
            if any(
                v is not None
                for v in (
                    self.latitude,
                    self.longitude,
                    self.accuracy_m,
                    self.location_acquired_at,
                    self.timestamp_delta_ms,
                )
            ):
                raise ValueError(
                    "Coordinates, accuracy_m, location_acquired_at, and timestamp_delta_ms must "
                    "be null when location_provenance is NONE."
                )
        else:
            if self.location_status not in fix_statuses:
                raise ValueError(
                    "Device-fix provenance requires location_status to be "
                    "ACQUIRED or POOR_ACCURACY."
                )
            if (
                self.latitude is None
                or self.longitude is None
                or self.accuracy_m is None
                or self.location_acquired_at is None
            ):
                raise ValueError(
                    "latitude, longitude, accuracy_m, and location_acquired_at are required when "
                    "a device-location fix is provided."
                )
            # Server enforces poor-accuracy threshold independently of client badge claims.
            if self.accuracy_m > POOR_ACCURACY_THRESHOLD_M and self.location_status == "ACQUIRED":
                self.location_status = "POOR_ACCURACY"

        if self.capture_method == "EXISTING_PHOTO":
            if self.photo_captured_at is not None:
                raise ValueError(
                    "EXISTING_PHOTO uploads must not set photo_captured_at "
                    "(capture time is not established)."
                )
            if self.timestamp_delta_ms is not None:
                raise ValueError("EXISTING_PHOTO uploads must not set timestamp_delta_ms.")
        else:
            if self.photo_captured_at is None:
                raise ValueError("IN_APP_CAMERA uploads require photo_captured_at.")
            if self.location_provenance == "CAPTURE_TIME_DEVICE_FIX":
                assert self.location_acquired_at is not None
                computed_delta_ms = round(
                    (self.photo_captured_at - self.location_acquired_at).total_seconds() * 1000
                )
                if (
                    computed_delta_ms > MAX_CAPTURE_AFTER_FIX_MS
                    or computed_delta_ms < -MAX_FIX_AFTER_CAPTURE_MS
                ):
                    raise ValueError(
                        "Time difference between location_acquired_at and photo_captured_at "
                        "exceeds allowed capture window tolerances."
                    )
                if (
                    self.timestamp_delta_ms is not None
                    and abs(self.timestamp_delta_ms - computed_delta_ms) > MAX_CLIENT_DELTA_DRIFT_MS
                ):
                    raise ValueError(
                        "timestamp_delta_ms does not match location_acquired_at "
                        "and photo_captured_at."
                    )
                self.timestamp_delta_ms = computed_delta_ms
            else:
                if self.timestamp_delta_ms is not None:
                    raise ValueError(
                        "timestamp_delta_ms must be null when no location fix was acquired."
                    )

        return self


class EvidenceLocationRead(BaseModel):
    """Persisted self-reported device location record linked 1:1 with an evidence photo."""

    id: uuid.UUID
    evidence_id: uuid.UUID
    latitude: float | None
    longitude: float | None
    accuracy_m: float | None
    location_acquired_at: datetime | None
    photo_captured_at: datetime | None
    capture_method: EvidenceCaptureMethod
    location_provenance: LocationProvenance
    location_status: LocationStatus
    timestamp_delta_ms: int | None
    status_detail: str | None = None
    created_at: datetime


class EvidenceGeofenceCheckRead(BaseModel):
    """Advisory PostGIS geofence verification check linked to an evidence photograph."""

    id: uuid.UUID
    evidence_id: uuid.UUID
    assigned_zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC"
    work_zone_id: uuid.UUID | None
    work_zone_name: str | None = None
    evaluation_sequence: int
    geofence_status: GeofenceStatus
    location_provenance: LocationProvenance | None = None
    reported_accuracy_m: float | None = None
    max_accuracy_threshold_m: float
    distance_to_boundary_m: float | None = None
    is_point_within_geometry: bool | None = None
    zone_geometry_sha256: str | None = None
    trigger_source: GeofenceTriggerSource
    evaluated_by_user_id: uuid.UUID | None = None
    evaluated_at: datetime
    reason: str
    is_advisory: bool = True
    is_stale: bool = False
    stale_reason: str | None = None


class GeofenceReevaluateRequest(BaseModel):
    """Strict empty-body request rejecting client attempts to specify a target zone."""

    model_config = ConfigDict(extra="forbid")


class EvidenceGeofenceEvaluationResponse(BaseModel):
    """Latest geofence verification check plus preserved historical evaluations."""

    evidence_id: uuid.UUID
    work_package_id: uuid.UUID
    assigned_zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC"
    assigned_work_zone_id: uuid.UUID
    assigned_work_zone_name: str | None = None
    latest_check: EvidenceGeofenceCheckRead | None
    history: list[EvidenceGeofenceCheckRead]


class EvidenceItemRead(BaseModel):
    """Metadata and private storage reference for a persisted evidence photograph."""

    id: uuid.UUID
    submission_id: uuid.UUID
    work_package_id: uuid.UUID
    requirement_id: uuid.UUID
    capture: Assessment | None = None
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
    location: EvidenceLocationRead | None = None
    geofence: EvidenceGeofenceCheckRead | None = None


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
    capture_policy: dict[str, object] | None = None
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
    ai_screening_queued: bool = False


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
