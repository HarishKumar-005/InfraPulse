"""Pydantic DTOs for effective project activity catalogue and compatibility rules."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ActivityScope = Literal["GLOBAL", "PROJECT"]
CompatibilityRuleValue = Literal["COMPATIBLE", "INCOMPATIBLE"]
CompatibilityResolutionStatus = Literal[
    "COMPATIBLE",
    "INCOMPATIBLE",
    "ACTIVITY_RULE_UNCONFIGURED",
]
CompatibilityMutationStatus = Literal["CREATED", "UPDATED", "UNCHANGED"]


class ActivityTypeRead(BaseModel):
    """Activity type exposed in a project's effective catalogue."""

    id: uuid.UUID
    code: str
    name: str
    description: str | None
    scope: ActivityScope
    project_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ProjectActivitiesListResponse(BaseModel):
    """Effective activity catalogue scoped to a specific project."""

    items: list[ActivityTypeRead]
    total: int


class ActivityCompatibilityRuleRead(BaseModel):
    """Project-scoped symmetric compatibility rule between canonicalized activities."""

    id: uuid.UUID
    project_id: uuid.UUID
    activity_a_id: uuid.UUID
    activity_a_code: str
    activity_a_name: str
    activity_b_id: uuid.UUID
    activity_b_code: str
    activity_b_name: str
    rule: CompatibilityRuleValue
    reason: str | None
    updated_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ActivityCompatibilityListResponse(BaseModel):
    """Configured compatibility rules for an authorised project."""

    items: list[ActivityCompatibilityRuleRead]
    total: int


class ActivityCompatibilityUpsertRequest(BaseModel):
    """Payload to create or update a project compatibility rule."""

    model_config = ConfigDict(extra="forbid")

    rule: CompatibilityRuleValue
    reason: str | None = Field(default=None, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class OverlappingReservationPairWarning(BaseModel):
    """Existing confirmed reservation pair that overlaps in space and UTC time."""

    reservation_a_id: uuid.UUID
    work_package_a_id: uuid.UUID
    work_package_a_title: str
    work_zone_a_name: str
    activity_a_code: str
    reservation_b_id: uuid.UUID
    work_package_b_id: uuid.UUID
    work_package_b_title: str
    work_zone_b_name: str
    activity_b_code: str
    overlap_start_at: datetime
    overlap_end_at: datetime


class ActivityCompatibilityUpsertResponse(ActivityCompatibilityRuleRead):
    """Response returned by idempotent PUT activity compatibility endpoint."""

    mutation_status: CompatibilityMutationStatus
    overlapping_reservations_count: int = 0
    overlapping_reservation_warnings: list[OverlappingReservationPairWarning] = Field(
        default_factory=list
    )
    warning_message: str | None = None


class ActivityCompatibilityDeleteResponse(BaseModel):
    """Confirmation payload after removing a configured project compatibility rule."""

    id: uuid.UUID
    project_id: uuid.UUID
    activity_a_id: uuid.UUID
    activity_a_code: str
    activity_a_name: str
    activity_b_id: uuid.UUID
    activity_b_code: str
    activity_b_name: str
    previous_rule: CompatibilityRuleValue
    deleted: bool = True
    overlapping_reservations_count: int = 0
    overlapping_reservation_warnings: list[OverlappingReservationPairWarning] = Field(
        default_factory=list
    )
    warning_message: str | None = None


class ActivityCompatibilityImpactResponse(BaseModel):
    """Read-only spatial-temporal overlap impact assessment for a symmetric pair."""

    project_id: uuid.UUID
    activity_a_id: uuid.UUID
    activity_a_code: str
    activity_a_name: str
    activity_b_id: uuid.UUID
    activity_b_code: str
    activity_b_name: str
    current_rule: CompatibilityRuleValue | None
    overlapping_reservations_count: int = 0
    overlapping_reservation_warnings: list[OverlappingReservationPairWarning] = Field(
        default_factory=list
    )
    warning_message: str | None = None


class CompatibilityResolutionResult(BaseModel):
    """Structured compatibility resolution result for conflict evaluation."""

    project_id: uuid.UUID
    status: CompatibilityResolutionStatus
    is_compatible: bool
    is_configured: bool
    rule: CompatibilityRuleValue | None
    reason_code: Literal["ACTIVITY_INCOMPATIBILITY", "ACTIVITY_RULE_UNCONFIGURED"] | None
    rule_id: uuid.UUID | None
    canonical_activity_a_id: uuid.UUID
    canonical_activity_b_id: uuid.UUID
    requested_activity_a_id: uuid.UUID
    requested_activity_b_id: uuid.UUID
    reason: str | None
    updated_at: datetime | None
