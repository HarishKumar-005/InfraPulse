"""Pydantic DTOs for work-request submission, work packages, and reservation conflicts."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

WorkPackageStatus = Literal[
    "DRAFT",
    "REQUESTED",
    "RESERVED",
    "BLOCKED",
    "READY_TO_START",
    "IN_PROGRESS",
    "EVIDENCE_PENDING",
    "UNDER_INSPECTION",
    "REWORK_REQUIRED",
    "ACCEPTED",
    "CANCELLED",
]

ReservationStatus = Literal["CONFIRMED", "CANCELLED"]
ConflictOutcome = Literal["CLEAR", "BLOCKED"]
ConflictReasonCode = Literal["ACTIVITY_INCOMPATIBILITY", "ACTIVITY_RULE_UNCONFIGURED"]
ZoneMode = Literal["DYNAMIC", "STATIC"]


def _require_timezone_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must include a timezone offset or trailing 'Z' (UTC).")
    return value.astimezone(UTC)


UtcDatetime = Annotated[datetime, AfterValidator(_require_timezone_aware_utc)]


class WorkPackageCreateRequest(BaseModel):
    """Payload submitted by a CONTRACTOR_SUPERVISOR to request a work reservation."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(
        min_length=1,
        max_length=200,
        validation_alias=AliasChoices("title", "package_title"),
    )
    description: str | None = Field(default=None, max_length=2000)
    work_zone_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None
    zone_mode: ZoneMode | None = None
    activity_type_id: uuid.UUID
    assigned_engineer_id: uuid.UUID | None = None
    planned_start_at: UtcDatetime
    planned_end_at: UtcDatetime

    @property
    def resolved_zone_id(self) -> uuid.UUID:
        target = self.zone_id or self.work_zone_id
        assert target is not None
        return target

    @field_validator("title")
    @classmethod
    def _clean_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Work-package title must not be blank.")
        return stripped

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def _validate_window_and_zone_ref(self) -> WorkPackageCreateRequest:
        if self.zone_id is None and self.work_zone_id is None:
            raise ValueError("Either 'zone_id' (preferred) or 'work_zone_id' is required.")
        if (
            self.zone_id is not None
            and self.work_zone_id is not None
            and self.zone_id != self.work_zone_id
        ):
            raise ValueError("'zone_id' and 'work_zone_id' must match when both are provided.")
        if self.planned_start_at >= self.planned_end_at:
            raise ValueError("planned_start_at must be strictly earlier than planned_end_at.")
        return self


class WorkPackageRead(BaseModel):
    """Authorised view of a persisted WorkPackage."""

    id: uuid.UUID
    project_id: uuid.UUID
    contractor_id: uuid.UUID
    contractor_name: str
    assigned_zone_mode: ZoneMode = "DYNAMIC"
    zone_id: uuid.UUID
    work_zone_id: uuid.UUID
    work_zone_name: str
    zone_code: str | None = None
    activity_type_id: uuid.UUID
    activity_code: str
    activity_name: str
    assigned_engineer_id: uuid.UUID | None
    assigned_engineer_name: str | None = None
    title: str
    description: str | None
    status: WorkPackageStatus
    planned_start_at: datetime
    planned_end_at: datetime
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class WorkPackageListResponse(BaseModel):
    """Paginated list of authorised work packages within a project."""

    items: list[WorkPackageRead]
    total: int
    limit: int
    offset: int


class ReservationRead(BaseModel):
    """Confirmed or cancelled reservation allocation for a project work package."""

    id: uuid.UUID
    project_id: uuid.UUID
    work_package_id: uuid.UUID
    assigned_zone_mode: ZoneMode = "DYNAMIC"
    zone_id: uuid.UUID
    work_zone_id: uuid.UUID
    work_zone_name: str
    zone_code: str | None = None
    activity_type_id: uuid.UUID
    activity_code: str
    activity_name: str
    start_at: datetime
    end_at: datetime
    status: ReservationStatus
    cancellation_reason: str | None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ReservationListResponse(BaseModel):
    """Paginated list of reservations scoped to an authorised project."""

    items: list[ReservationRead]
    total: int
    limit: int
    offset: int


class ReservationConflictDetail(BaseModel):
    """Actionable details for a single competing CONFIRMED reservation blocking a request."""

    reservation_id: uuid.UUID
    work_package_id: uuid.UUID
    work_package_title: str
    assigned_zone_mode: ZoneMode = "DYNAMIC"
    zone_id: uuid.UUID
    work_zone_id: uuid.UUID
    work_zone_name: str
    zone_code: str | None = None
    activity_type_id: uuid.UUID
    activity_code: str
    activity_name: str
    start_at: datetime
    end_at: datetime
    reason_code: ConflictReasonCode
    compatibility_rule: Literal["INCOMPATIBLE"] | None
    message: str


class ConflictCheckSummary(BaseModel):
    """Aggregate 3D spatial/time/activity conflict evaluation outcome."""

    outcome: ConflictOutcome
    reason_code: ConflictReasonCode | None
    conflicts: list[ReservationConflictDetail]


class WorkPackageSubmissionResponse(BaseModel):
    """Atomic result of submitting a work request through the Day 9 conflict engine."""

    work_package: WorkPackageRead
    reservation: ReservationRead | None
    conflict_check: ConflictCheckSummary


class WorkPackageReserveSlotRequest(BaseModel):
    """Payload to reserve an alternative schedule slot for an existing REQUESTED package."""

    model_config = ConfigDict(extra="forbid")

    work_zone_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None
    zone_mode: ZoneMode | None = None
    activity_type_id: uuid.UUID | None = None
    planned_start_at: UtcDatetime
    planned_end_at: UtcDatetime

    @property
    def resolved_zone_id(self) -> uuid.UUID | None:
        return self.zone_id or self.work_zone_id

    @model_validator(mode="after")
    def _validate_window_and_optional_zone_ref(self) -> WorkPackageReserveSlotRequest:
        if (
            self.zone_id is not None
            and self.work_zone_id is not None
            and self.zone_id != self.work_zone_id
        ):
            raise ValueError("'zone_id' and 'work_zone_id' must match when both are provided.")
        if self.planned_start_at >= self.planned_end_at:
            raise ValueError("planned_start_at must be strictly earlier than planned_end_at.")
        return self


class ReservationCheckRequest(BaseModel):
    """Advisory conflict preview request without creating persistent records."""

    model_config = ConfigDict(extra="forbid")

    work_zone_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None
    zone_mode: ZoneMode | None = None
    activity_type_id: uuid.UUID
    assigned_engineer_id: uuid.UUID | None = None
    planned_start_at: UtcDatetime
    planned_end_at: UtcDatetime

    @property
    def resolved_zone_id(self) -> uuid.UUID:
        target = self.zone_id or self.work_zone_id
        assert target is not None
        return target

    @model_validator(mode="after")
    def _validate_window_and_zone_ref(self) -> ReservationCheckRequest:
        if self.zone_id is None and self.work_zone_id is None:
            raise ValueError("Either 'zone_id' (preferred) or 'work_zone_id' is required.")
        if (
            self.zone_id is not None
            and self.work_zone_id is not None
            and self.zone_id != self.work_zone_id
        ):
            raise ValueError("'zone_id' and 'work_zone_id' must match when both are provided.")
        if self.planned_start_at >= self.planned_end_at:
            raise ValueError("planned_start_at must be strictly earlier than planned_end_at.")
        return self


class ReservationCheckResponse(BaseModel):
    """Non-persistent advisory preview outcome using live Day 9 conflict semantics."""

    outcome: ConflictOutcome
    reason_code: ConflictReasonCode | None
    conflicts: list[ReservationConflictDetail]
    is_advisory: bool = True


class ReservationCancelRequest(BaseModel):
    """Explicit command payload to cancel an eligible confirmed reservation."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Cancellation reason must not be blank.")
        return stripped


class ReservationCancelResponse(BaseModel):
    """Atomic result of explicit reservation cancellation (or idempotent repeat)."""

    reservation_id: uuid.UUID
    reservation_status: ReservationStatus
    work_package_id: uuid.UUID
    work_package_status: WorkPackageStatus
    mutation_status: Literal["CANCELLED", "ALREADY_CANCELLED"]
    cancellation_reason: str | None = None


class WorkPackageTransitionResponse(BaseModel):
    """Server-authoritative outcome of an execution lifecycle command."""

    work_package_id: uuid.UUID
    previous_status: WorkPackageStatus
    status: WorkPackageStatus
    transitioned_at: datetime
    mutation_status: Literal["STARTED", "SUBMITTED_FOR_EVIDENCE", "UNCHANGED"]


AssignmentMutationStatus = Literal["ASSIGNED", "UNASSIGNED", "UNCHANGED"]


class WorkPackageAssignEngineerRequest(BaseModel):
    """Payload to assign, reassign, or clear a Field Engineer on a work package."""

    model_config = ConfigDict(extra="forbid")

    assigned_engineer_id: uuid.UUID | None = None
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class AssignableEngineerRead(BaseModel):
    """Eligible active Field Engineer within the caller's project/contractor scope."""

    model_config = ConfigDict(from_attributes=True)

    user_id: uuid.UUID
    display_name: str
    email: str
    contractor_id: uuid.UUID
    contractor_name: str


class AssignableEngineersListResponse(BaseModel):
    """Scoped list of active Field Engineers eligible for work-package assignment."""

    items: list[AssignableEngineerRead]


class WorkPackageAssignEngineerResponse(BaseModel):
    """Server-authoritative outcome of a work-package Field Engineer assignment change."""

    work_package: WorkPackageRead
    previous_assigned_engineer_id: uuid.UUID | None
    assigned_engineer_id: uuid.UUID | None
    mutation_status: AssignmentMutationStatus
