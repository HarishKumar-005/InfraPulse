"""Authentication and self-service profile endpoints under /api/v1/auth."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_app_settings,
    get_auth_service,
    get_current_user,
    get_db_session,
    get_request_id,
)
from app.core.config import Settings
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    StatusMessageResponse,
    UpdateProfileRequest,
    UserPublic,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT access token",
)
def login(
    payload: LoginRequest,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> LoginResponse:
    result = auth_service.authenticate_user(
        db,
        email=str(payload.email),
        password=payload.password,
        settings=settings,
        request_id=request_id,
    )
    return LoginResponse(
        access_token=result.access_token,
        token_type="bearer",
        expires_in=result.expires_in,
        user=UserPublic.model_validate(result.user),
    )


@router.get(
    "/me",
    response_model=UserPublic,
    status_code=status.HTTP_200_OK,
    summary="Return currently authenticated user profile",
)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> UserPublic:
    return UserPublic.model_validate(current_user)


@router.patch(
    "/me",
    response_model=UserPublic,
    status_code=status.HTTP_200_OK,
    summary="Update permitted profile fields for current user",
)
def update_current_user_profile(
    payload: UpdateProfileRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> UserPublic:
    updated = auth_service.update_profile(
        db,
        user=current_user,
        display_name=payload.display_name,
        request_id=request_id,
    )
    return UserPublic.model_validate(updated)


@router.post(
    "/logout",
    response_model=StatusMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke all active access tokens for current user",
)
def logout(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> StatusMessageResponse:
    auth_service.logout_user(db, user=current_user, request_id=request_id)
    return StatusMessageResponse(message="Logged out successfully.")


@router.post(
    "/change-password",
    response_model=StatusMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change current user password and revoke prior access tokens",
)
def change_password(
    payload: ChangePasswordRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> StatusMessageResponse:
    auth_service.change_password(
        db,
        user=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        confirm_new_password=payload.confirm_new_password,
        settings=settings,
        request_id=request_id,
    )
    return StatusMessageResponse(
        message="Password updated successfully. Please sign in again."
    )
