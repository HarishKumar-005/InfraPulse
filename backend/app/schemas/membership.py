"""Pydantic DTOs for project-scoped RBAC and membership management."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.permissions import RoleCode


class MembershipRead(BaseModel):
    """Safe representation of a project-scoped user role membership."""

    id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    user_display_name: str
    user_email: EmailStr
    user_is_active: bool
    role_code: RoleCode
    role_name: str
    contractor_id: uuid.UUID | None
    contractor_name: str | None
    contractor_status: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    assigned_by_user_id: uuid.UUID | None
    assigned_by_display_name: str | None
    deactivated_at: datetime | None
    deactivated_by_user_id: uuid.UUID | None


class MembershipListResponse(BaseModel):
    """Paginated list of project memberships."""

    items: list[MembershipRead]
    total: int
    limit: int
    offset: int


class MembershipAssignRequest(BaseModel):
    """Payload to assign an existing user to a project with one official role."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    email: EmailStr | None = None
    role_code: RoleCode
    contractor_id: uuid.UUID | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _strip_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_target_user_locator(self) -> MembershipAssignRequest:
        if (self.user_id is None and self.email is None) or (
            self.user_id is not None and self.email is not None
        ):
            raise ValueError("Provide exactly one of 'user_id' or 'email'.")
        return self


class MembershipUpdateRequest(BaseModel):
    """Payload to update an existing project membership lifecycle state or role."""

    model_config = ConfigDict(extra="forbid")

    role_code: RoleCode | None = None
    contractor_id: uuid.UUID | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def _validate_non_empty_patch(self) -> MembershipUpdateRequest:
        if not self.model_fields_set:
            raise ValueError(
                "At least one field ('role_code', 'contractor_id', or 'is_active') "
                "must be provided."
            )
        return self


class AssignableUserSummary(BaseModel):
    """Safe read-only user lookup item for Project Administrator assignment UI."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    email: EmailStr


class AssignableContractorSummary(BaseModel):
    """Safe read-only contractor lookup item for Project Administrator assignment UI."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    status: str = Field(pattern="^(ACTIVE|INACTIVE)$")
