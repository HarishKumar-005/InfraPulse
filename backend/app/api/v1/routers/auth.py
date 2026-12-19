"""Authentication and self-service profile endpoints under /api/v1/auth."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    bearer_scheme,
    get_app_settings,
    get_auth_service,
    get_authorization_service,
    get_current_user,
    get_db_session,
    get_rate_limiter,
    get_refresh_session_service,
    get_request_id,
)
from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.rate_limiter import SlidingWindowRateLimiter, extract_client_ip
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LoginResponse,
    StatusMessageResponse,
    UpdateProfileRequest,
    UserPublic,
)
from app.services.auth_service import BEARER_CHALLENGE_HEADER, AuthService
from app.services.authorization_service import AuthorizationService
from app.services.refresh_session_service import RefreshSessionService

router = APIRouter(prefix="/auth", tags=["auth"])


def _to_user_public(
    db: Session,
    authz_service: AuthorizationService,
    user: User,
) -> UserPublic:
    roles = authz_service.get_active_platform_roles_for_user(db, user=user)
    return UserPublic(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_active=user.is_active,
        is_platform_admin=bool(roles),
        platform_roles=roles,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


@router.post(
    "/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Authenticate user and issue JWT access token",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    rate_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    refresh_service: Annotated[RefreshSessionService, Depends(get_refresh_session_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> LoginResponse:
    rate_limiter.check(
        bucket="auth_login",
        key=extract_client_ip(request),
        max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    result = auth_service.authenticate_user(
        db,
        email=str(payload.email),
        password=payload.password,
        settings=settings,
        request_id=request_id,
    )
    refresh_service.issue_session_cookie(
        db,
        response=response,
        user_id=result.user.id,
        settings=settings,
    )
    return LoginResponse(
        access_token=result.access_token,
        token_type="bearer",
        expires_in=result.expires_in,
        user=_to_user_public(db, authz_service, result.user),
    )


@router.post(
    "/refresh",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    summary="Rotate HttpOnly refresh session cookie and issue a fresh JWT access token",
)
def refresh_session(
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    rate_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    refresh_service: Annotated[RefreshSessionService, Depends(get_refresh_session_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> LoginResponse:
    refresh_service.enforce_same_origin_csrf(request, settings=settings)
    rate_limiter.check(
        bucket="auth_refresh",
        key=extract_client_ip(request),
        max_attempts=settings.AUTH_RATE_LIMIT_MAX_ATTEMPTS * 2,
        window_seconds=settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
    )
    raw_cookie = request.cookies.get(settings.AUTH_REFRESH_COOKIE_NAME)
    refreshed = refresh_service.rotate_and_refresh(
        db,
        raw_refresh_token=raw_cookie,
        settings=settings,
        request_id=request_id,
    )
    refresh_service.set_refresh_cookie(
        response,
        raw_refresh_token=refreshed.raw_refresh_token,
        settings=settings,
    )
    return refreshed.response_payload


@router.get(
    "/me",
    response_model=UserPublic,
    status_code=status.HTTP_200_OK,
    summary="Return currently authenticated user profile",
)
def read_current_user(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
) -> UserPublic:
    return _to_user_public(db, authz_service, current_user)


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
    authz_service: Annotated[AuthorizationService, Depends(get_authorization_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> UserPublic:
    updated = auth_service.update_profile(
        db,
        user=current_user,
        display_name=payload.display_name,
        request_id=request_id,
    )
    return _to_user_public(db, authz_service, updated)


@router.post(
    "/logout",
    response_model=StatusMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Revoke active access tokens and refresh sessions for current user",
)
def logout(
    request: Request,
    response: Response,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    refresh_service: Annotated[RefreshSessionService, Depends(get_refresh_session_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> StatusMessageResponse:
    if (
        credentials is not None
        and credentials.scheme.lower() == "bearer"
        and credentials.credentials.strip()
    ):
        current_user = auth_service.authenticate_token(
            db,
            token=credentials.credentials,
            settings=settings,
        )
        auth_service.logout_user(db, user=current_user, request_id=request_id)
        refresh_service.revoke_user_sessions(
            db,
            user_id=current_user.id,
            response=response,
            settings=settings,
        )
        return StatusMessageResponse(message="Logged out successfully.")

    raw_cookie = request.cookies.get(settings.AUTH_REFRESH_COOKIE_NAME)
    if raw_cookie and raw_cookie.strip():
        refresh_service.enforce_same_origin_csrf(request, settings=settings)
        refresh_service.revoke_by_cookie(
            db,
            raw_refresh_token=raw_cookie,
            response=response,
            settings=settings,
            request_id=request_id,
        )
        return StatusMessageResponse(message="Logged out successfully.")

    raise AppError(
        code="UNAUTHENTICATED",
        message="Authentication credentials were not provided.",
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers=BEARER_CHALLENGE_HEADER,
    )


@router.post(
    "/change-password",
    response_model=StatusMessageResponse,
    status_code=status.HTTP_200_OK,
    summary="Change current user password and revoke prior access tokens",
)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    auth_service: Annotated[AuthService, Depends(get_auth_service)],
    refresh_service: Annotated[RefreshSessionService, Depends(get_refresh_session_service)],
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
    refresh_service.revoke_user_sessions(
        db,
        user_id=current_user.id,
        response=response,
        settings=settings,
    )
    return StatusMessageResponse(
        message="Password updated successfully. Please sign in again."
    )
