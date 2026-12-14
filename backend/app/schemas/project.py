"""Pydantic DTOs for project management endpoints."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.permissions import RoleCode

ProjectStatus = Literal["ACTIVE", "ARCHIVED"]
ProjectZoneMode = Literal["DYNAMIC", "STATIC"]


class ProjectSummary(BaseModel):
    """Project list item scoped to the caller's active membership."""

    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    zone_mode: ProjectZoneMode = "DYNAMIC"
    my_role_code: RoleCode
    active_contractor_count: int
    created_at: datetime
    updated_at: datetime


class ProjectListResponse(BaseModel):
    """Paginated list of accessible projects."""

    items: list[ProjectSummary]
    total: int
    limit: int
    offset: int


class ProjectDetailResponse(BaseModel):
    """Authorised project detail view with caller RBAC context summary."""

    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    zone_mode: ProjectZoneMode = "DYNAMIC"
    created_by: uuid.UUID
    my_role_code: RoleCode
    my_contractor_id: uuid.UUID | None
    my_permissions: list[str]
    active_contractor_count: int
    active_member_count: int | None
    created_at: datetime
    updated_at: datetime


class ProjectUpdateRequest(BaseModel):
    """Permitted project metadata updates (PROJECT_ADMINISTRATOR only)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Project name must not be blank.")
        return stripped

    @field_validator("description")
    @classmethod
    def _clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> ProjectUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one updatable field ('name' or 'description') is required.")
        return self


class CrossModeAllocationSummary(BaseModel):
    """Summary of an open work package or confirmed reservation from the non-target mode."""

    work_package_id: uuid.UUID
    title: str
    status: str
    assigned_zone_mode: ProjectZoneMode
    zone_id: uuid.UUID
    zone_name: str
    has_confirmed_reservation: bool


class ZoneModeSwitchValidationResponse(BaseModel):
    """Transactional or preflight diagnostic report for switching project zone mode."""

    project_id: uuid.UUID
    current_mode: ProjectZoneMode
    target_mode: ProjectZoneMode
    can_switch: bool
    requires_confirmation: bool
    target_zone_count: int
    active_cross_mode_packages: int
    confirmed_cross_mode_reservations: int
    blocking_reasons: list[str]
    warnings: list[str]
    cross_mode_allocations: list[CrossModeAllocationSummary]


class ZoneModeSwitchRequest(BaseModel):
    """Payload to switch a project between DYNAMIC and STATIC zone management modes."""

    model_config = ConfigDict(extra="forbid")

    zone_mode: ProjectZoneMode
    confirm_active_allocations: bool = False


class ZoneModeSwitchResponse(BaseModel):
    """Outcome of a persisted project zone-mode transition."""

    project: ProjectDetailResponse
    previous_mode: ProjectZoneMode
    current_mode: ProjectZoneMode
    mutation_status: Literal["SWITCHED", "UNCHANGED"]
    preserved_cross_mode_packages: int
    preserved_confirmed_reservations: int
