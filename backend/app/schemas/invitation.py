"""Pydantic DTOs for single-use cryptographic project onboarding invitations."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.permissions import RoleCode
from app.schemas.auth import UserPublic
from app.schemas.platform_admin import (
    EmailDeliveryStatus,
    PlatformProjectInvitationSummaryRead,
)


class InvitationCreateRequest(BaseModel):
    """Issue a single-use PROJECT_ADMINISTRATOR onboarding invitation via email."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    expires_in_hours: int | None = Field(default=None, ge=1, le=336)

    @field_validator("email", mode="before")
    @classmethod
    def _clean_email(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value


class InvitationIssueResponse(BaseModel):
    """Invitation creation result; one_time_invitation_url is present only if SMTP != SENT."""

    invitation: PlatformProjectInvitationSummaryRead
    delivery_status: EmailDeliveryStatus
    delivery_error: str | None = None
    one_time_invitation_url: str | None = None


class InvitationRevokeResponse(BaseModel):
    """Result of revoking a pending project onboarding invitation."""

    invitation: PlatformProjectInvitationSummaryRead


class InvitationTokenRequest(BaseModel):
    """POST body submitting a raw single-use token (never via query parameters)."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)

    @field_validator("token")
    @classmethod
    def _clean_token(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Invitation token must not be blank.")
        return stripped


class InvitationPreviewResponse(BaseModel):
    """Non-disclosing summary of a valid pending invitation."""

    valid: bool
    project_id: uuid.UUID
    project_name: str
    role_code: RoleCode
    invited_email: EmailStr
    expires_at: datetime


class InvitationRegisterAndAcceptRequest(BaseModel):
    """Invitation-only new account creation fixed to invited email and PROJECT_ADMINISTRATOR."""

    model_config = ConfigDict(extra="forbid")

    token: str = Field(min_length=16, max_length=512)
    display_name: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("token")
    @classmethod
    def _clean_token(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Invitation token must not be blank.")
        return stripped

    @field_validator("display_name")
    @classmethod
    def _clean_display_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Display name must not be blank.")
        return stripped


class InvitationAcceptResponse(BaseModel):
    """Outcome of accepting an onboarding invitation (with optional JWT on registration)."""

    project_id: uuid.UUID
    project_name: str
    role_code: RoleCode
    access_token: str | None = None
    token_type: Literal["bearer"] | None = None
    expires_in: int | None = None
    user: UserPublic | None = None
