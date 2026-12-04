"""Pydantic DTOs for global contractors and project–contractor associations."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

ContractorStatus = Literal["ACTIVE", "INACTIVE"]


class ProjectContractorRead(BaseModel):
    """Safe representation of a contractor participating in a project."""

    association_id: uuid.UUID
    project_id: uuid.UUID
    contractor_id: uuid.UUID
    contractor_name: str
    contractor_status: ContractorStatus
    is_active: bool
    contact_name: str | None
    contact_email: str | None
    contact_phone: str | None
    added_by_user_id: uuid.UUID | None
    added_by_display_name: str | None
    created_at: datetime
    updated_at: datetime
    deactivated_at: datetime | None
    deactivated_by_user_id: uuid.UUID | None


class ProjectContractorListResponse(BaseModel):
    """Paginated contractor roster for an authorised project."""

    items: list[ProjectContractorRead]
    total: int
    limit: int
    offset: int


class AvailableContractorSummary(BaseModel):
    """Globally active contractor eligible to be attached to the project."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: ContractorStatus


class AttachProjectContractorRequest(BaseModel):
    """Attach an existing globally active contractor to a project."""

    model_config = ConfigDict(extra="forbid")

    contractor_id: uuid.UUID


class CreateAndAttachContractorRequest(BaseModel):
    """Create a new canonical contractor and associate it atomically with the project."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=150)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Contractor name must not be blank.")
        return stripped

    @field_validator("contact_name", "contact_phone")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @field_validator("contact_email", mode="before")
    @classmethod
    def _strip_contact_email(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip().lower()
            return stripped if stripped else None
        return value


class ProjectContractorStatusUpdateRequest(BaseModel):
    """Toggle project-level participation of an associated contractor."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class ContractorProfileUpdateRequest(BaseModel):
    """Update contractor metadata only when exclusively linked to a single project."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    contact_name: str | None = Field(default=None, max_length=150)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Contractor name must not be blank.")
        return stripped

    @field_validator("contact_name", "contact_phone")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None

    @field_validator("contact_email", mode="before")
    @classmethod
    def _strip_contact_email(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip().lower()
            return stripped if stripped else None
        return value

    @model_validator(mode="after")
    def _require_non_empty(self) -> ContractorProfileUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one contractor profile field must be provided.")
        return self
