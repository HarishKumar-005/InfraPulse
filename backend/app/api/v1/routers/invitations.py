"""Project onboarding invitation preview and single-use acceptance endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_invitation_service,
    get_rate_limiter,
    get_refresh_session_service,
    get_request_id,
)
from app.core.config import Settings
from app.core.rate_limiter import SlidingWindowRateLimiter, extract_client_ip
from app.models.user import User
from app.schemas.invitation import (
    InvitationAcceptResponse,
    InvitationPreviewResponse,
    InvitationRegisterAndAcceptRequest,
    InvitationTokenRequest,
)
from app.services.invitation_service import InvitationService
from app.services.refresh_session_service import RefreshSessionService

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post(
    "/preview",
    response_model=InvitationPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Preview a pending onboarding invitation using POST body token",
)
def preview_invitation(
    payload: InvitationTokenRequest,
    request: Request,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    rate_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    invitation_service: Annotated[InvitationService, Depends(get_invitation_service)],
) -> InvitationPreviewResponse:
    rate_limiter.check(
        bucket="invitation_preview",
        key=extract_client_ip(request),
        max_attempts=settings.INVITATION_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.INVITATION_RATE_LIMIT_WINDOW_SECONDS,
    )
    return invitation_service.preview_invitation(db, raw_token=payload.token)


@router.post(
    "/accept",
    response_model=InvitationAcceptResponse,
    status_code=status.HTTP_200_OK,
    summary="Accept a project administrator invitation as the authenticated matching user",
)
def accept_invitation(
    payload: InvitationTokenRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    rate_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    invitation_service: Annotated[InvitationService, Depends(get_invitation_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> InvitationAcceptResponse:
    rate_limiter.check(
        bucket="invitation_accept",
        key=extract_client_ip(request),
        max_attempts=settings.INVITATION_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.INVITATION_RATE_LIMIT_WINDOW_SECONDS,
    )
    return invitation_service.accept_invitation(
        db,
        user=current_user,
        raw_token=payload.token,
        request_id=request_id,
    )


@router.post(
    "/register-and-accept",
    response_model=InvitationAcceptResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an invitation-only operator account and accept PROJECT_ADMINISTRATOR",
)
def register_and_accept_invitation(
    payload: InvitationRegisterAndAcceptRequest,
    request: Request,
    response: Response,
    db: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    rate_limiter: Annotated[SlidingWindowRateLimiter, Depends(get_rate_limiter)],
    invitation_service: Annotated[InvitationService, Depends(get_invitation_service)],
    refresh_service: Annotated[RefreshSessionService, Depends(get_refresh_session_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> InvitationAcceptResponse:
    rate_limiter.check(
        bucket="invitation_register",
        key=extract_client_ip(request),
        max_attempts=settings.INVITATION_RATE_LIMIT_MAX_ATTEMPTS,
        window_seconds=settings.INVITATION_RATE_LIMIT_WINDOW_SECONDS,
    )
    accepted = invitation_service.register_and_accept_invitation(
        db,
        payload=payload,
        settings=settings,
        request_id=request_id,
    )
    if accepted.user is not None:
        refresh_service.issue_session_cookie(
            db,
            response=response,
            user_id=accepted.user.id,
            settings=settings,
        )
    return accepted
