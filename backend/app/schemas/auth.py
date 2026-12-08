"""Pydantic request and response DTOs for authentication and self-service profile."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.permissions import PlatformRoleCode


class UserPublic(BaseModel):
    """Safe user profile schema excluding password_hash and token_version."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: EmailStr
    display_name: str
    is_active: bool
    is_platform_admin: bool = False
    platform_roles: list[PlatformRoleCode] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class LoginRequest(BaseModel):
    """JSON login credential payload."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email", mode="before")
    @classmethod
    def _strip_email(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class LoginResponse(BaseModel):
    """Authenticated bearer token and safe user profile."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    user: UserPublic


class UpdateProfileRequest(BaseModel):
    """Self-service profile update payload (display_name only)."""

    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=150)

    @field_validator("display_name")
    @classmethod
    def _validate_display_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Display name must not be blank.")
        return stripped


class ChangePasswordRequest(BaseModel):
    """Authenticated password change payload."""

    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=1, max_length=128)
    confirm_new_password: str | None = Field(default=None, max_length=128)


class StatusMessageResponse(BaseModel):
    """Simple structured status confirmation response."""

    message: str
