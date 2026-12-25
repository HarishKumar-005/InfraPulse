"""Pydantic DTOs for Platform Administration and project onboarding."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.permissions import PlatformRoleCode, RoleCode
from app.schemas.project import ProjectStatus

PlatformAdminMutationStatus = Literal["ASSIGNED", "DEACTIVATED", "UNCHANGED"]
FinanceApproverMutationStatus = Literal["ASSIGNED", "REACTIVATED", "DEACTIVATED"]
InvitationStatus = Literal["PENDING", "ACCEPTED", "REVOKED", "EXPIRED"]
EmailDeliveryStatus = Literal["NOT_APPLICABLE", "SENT", "FAILED", "NOT_CONFIGURED"]


class PlatformAdminUserSummary(BaseModel):
    """Active installation user eligible for initial Project Admin or Platform Admin assignment."""

    id: uuid.UUID
    email: EmailStr
    display_name: str
    is_active: bool
    is_platform_admin: bool
    is_finance_approver: bool = False
    created_at: datetime


class PlatformAdminUserListResponse(BaseModel):
    """Filtered installation user directory for Platform Administrators."""

    items: list[PlatformAdminUserSummary]
    total: int


class PlatformAdminAssignmentRead(BaseModel):
    """Server-side global Platform Administrator assignment summary."""

    id: uuid.UUID
    user_id: uuid.UUID
    user_email: EmailStr
    user_display_name: str
    user_is_active: bool
    role_code: PlatformRoleCode
    is_active: bool
    assigned_by_user_id: uuid.UUID | None
    assigned_at: datetime
    deactivated_at: datetime | None


class PlatformAdminListResponse(BaseModel):
    """List of active and historical Platform Administrator assignments."""

    items: list[PlatformAdminAssignmentRead]
    active_count: int
    total: int


class PlatformAdminAssignRequest(BaseModel):
    """Payload to grant PLATFORM_ADMINISTRATOR to an existing active user."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    email: EmailStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class PlatformAdminMutationResponse(BaseModel):
    """Outcome of granting or revoking Platform Administrator privileges."""

    assignment: PlatformAdminAssignmentRead
    mutation_status: PlatformAdminMutationStatus
    active_platform_admin_count: int


class PlatformProjectAdminMemberRead(BaseModel):
    """Project-scoped Administrator membership summary visible to Platform Admins."""

    membership_id: uuid.UUID
    user_id: uuid.UUID
    user_email: EmailStr
    user_display_name: str
    is_active: bool
    assigned_at: datetime


class PlatformProjectInvitationSummaryRead(BaseModel):
    """Sanitized project invitation summary (never exposes tokens or token hashes)."""

    id: uuid.UUID
    invited_email: EmailStr
    role_code: RoleCode
    status: InvitationStatus
    expires_at: datetime
    created_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


class PlatformProjectSummary(BaseModel):
    """Installation-wide project directory item for Platform Administrators."""

    id: uuid.UUID
    name: str
    description: str | None
    status: ProjectStatus
    created_by: uuid.UUID
    active_admin_count: int
    active_contractor_count: int
    active_member_count: int
    pending_invitation_count: int
    created_at: datetime
    updated_at: datetime


class PlatformProjectListResponse(BaseModel):
    """Paginated installation-wide project list."""

    items: list[PlatformProjectSummary]
    total: int
    limit: int
    offset: int


class PlatformProjectDetailResponse(BaseModel):
    """Platform-admin detail view of a project, its admins, and onboarding invitations."""

    project: PlatformProjectSummary
    project_admins: list[PlatformProjectAdminMemberRead]
    invitations: list[PlatformProjectInvitationSummaryRead]
    active_work_package_count: int
    confirmed_reservation_count: int


class PlatformProjectCreateRequest(BaseModel):
    """Create a project using actual Project model fields plus mandatory initial admin target."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    initial_admin_user_id: uuid.UUID | None = None
    initial_admin_email: EmailStr | None = None
    send_invitation: bool = False
    assign_creator_as_project_admin: bool = False

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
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

    @field_validator("initial_admin_email", mode="before")
    @classmethod
    def _clean_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _validate_initial_admin_target(self) -> PlatformProjectCreateRequest:
        if self.assign_creator_as_project_admin:
            if (
                self.send_invitation
                or self.initial_admin_user_id is not None
                or self.initial_admin_email is not None
            ):
                raise ValueError(
                    "Self-assignment cannot be combined with initial_admin_user_id, "
                    "initial_admin_email, or send_invitation."
                )
            return self
        if self.send_invitation:
            if self.initial_admin_email is None or self.initial_admin_user_id is not None:
                raise ValueError(
                    "Invitation onboarding requires initial_admin_email without "
                    "initial_admin_user_id."
                )
        elif self.initial_admin_user_id is None and self.initial_admin_email is None:
            raise ValueError(
                "An initial PROJECT_ADMINISTRATOR user (user_id or email) or invitation email "
                "is required."
            )
        return self


class PlatformProjectAssignAdminRequest(BaseModel):
    """Assign an existing active installation user as PROJECT_ADMINISTRATOR on a project."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID | None = None
    email: EmailStr | None = None

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _require_target(self) -> PlatformProjectAssignAdminRequest:
        if self.user_id is None and self.email is None:
            raise ValueError("Provide either user_id or email.")
        return self


class PlatformProjectCreateResponse(BaseModel):
    """Outcome of atomic project creation and initial administrator assignment/invitation."""

    project: PlatformProjectDetailResponse
    assignment_mode: Literal["DIRECT_MEMBERSHIP", "INVITATION_ISSUED"]
    creator_assigned_as_project_admin: bool = False
    invitation_delivery_status: EmailDeliveryStatus = "NOT_APPLICABLE"
    invitation_delivery_error: str | None = None
    one_time_invitation_url: str | None = None


def _require_non_blank_reason(value: str) -> str:
    stripped = value.strip()
    if not stripped:
        raise ValueError("Reason must not be blank.")
    return stripped


class FinanceApproverAssignRequest(BaseModel):
    """Payload for PLATFORM_ADMINISTRATOR assigning FINANCE_APPROVER on a project."""

    model_config = ConfigDict(extra="forbid")

    user_id: uuid.UUID
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return _require_non_blank_reason(value)


class FinanceApproverRevokeRequest(BaseModel):
    """Payload for PLATFORM_ADMINISTRATOR revoking FINANCE_APPROVER on a project."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _clean_reason(cls, value: str) -> str:
        return _require_non_blank_reason(value)


class FinanceApproverRead(BaseModel):
    """Project-scoped FINANCE_APPROVER membership summary."""

    membership_id: uuid.UUID
    project_id: uuid.UUID
    user_id: uuid.UUID
    user_email: EmailStr
    user_display_name: str
    user_is_active: bool
    role_code: RoleCode
    is_active: bool
    assigned_by_user_id: uuid.UUID | None
    assigned_at: datetime
    deactivated_at: datetime | None
    deactivated_by_user_id: uuid.UUID | None


class FinanceApproverListResponse(BaseModel):
    """List of active and historical FINANCE_APPROVER memberships for a project."""

    items: list[FinanceApproverRead]
    active_count: int
    total: int


class FinanceApproverMutationResponse(BaseModel):
    """Outcome of assigning, reactivating, or revoking a project FINANCE_APPROVER."""

    assignment: FinanceApproverRead
    mutation_status: FinanceApproverMutationStatus

