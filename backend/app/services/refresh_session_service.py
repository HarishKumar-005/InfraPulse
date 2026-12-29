"""Rotating HttpOnly refresh-token session lifecycle and cookie/CSRF helpers."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import timedelta
from urllib.parse import urlparse

from fastapi import Request, Response, status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.security import create_access_token
from app.db.base import utc_now
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.refresh_session_repository import RefreshSessionRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import LoginResponse, UserPublic
from app.services.auth_service import BEARER_CHALLENGE_HEADER
from app.services.authorization_service import AuthorizationService

_COOKIE_ERROR_CODES = frozenset(
    {
        "AUTH_REFRESH_MISSING",
        "AUTH_REFRESH_INVALID",
        "AUTH_REFRESH_EXPIRED",
        "AUTH_REFRESH_REVOKED",
        "INACTIVE_USER",
    }
)


def generate_refresh_token() -> str:
    """Return a high-entropy URL-safe opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest so plaintext refresh tokens are never persisted."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _normalize_origin(raw_url: str | None) -> str | None:
    if not raw_url:
        return None
    parsed = urlparse(raw_url.strip())
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _clear_cookie_headers(settings: Settings, *, include_bearer: bool = False) -> dict[str, str]:
    tmp = Response()
    tmp.delete_cookie(
        key=settings.AUTH_REFRESH_COOKIE_NAME,
        path=settings.AUTH_REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.refresh_cookie_secure,
        samesite=settings.AUTH_REFRESH_COOKIE_SAMESITE,
    )
    headers: dict[str, str] = {}
    set_cookie = tmp.headers.get("set-cookie")
    if set_cookie:
        headers["Set-Cookie"] = set_cookie
    if include_bearer:
        headers.update(BEARER_CHALLENGE_HEADER)
    return headers


@dataclass(frozen=True)
class RefreshedSessionResult:
    """Rotated access token, safe user profile, and new plaintext refresh token for cookie."""

    response_payload: LoginResponse
    raw_refresh_token: str


class RefreshSessionService:
    """Manages rotating HttpOnly refresh cookies, CSRF origin validation, and revocation."""

    def __init__(
        self,
        *,
        refresh_repo: RefreshSessionRepository | None = None,
        user_repo: UserRepository | None = None,
        authz_service: AuthorizationService | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._refresh_repo = refresh_repo or RefreshSessionRepository()
        self._user_repo = user_repo or UserRepository()
        self._authz_service = authz_service or AuthorizationService()
        self._audit_repo = audit_repo or AuditRepository()

    def set_refresh_cookie(
        self,
        response: Response,
        *,
        raw_refresh_token: str,
        settings: Settings,
    ) -> None:
        response.set_cookie(
            key=settings.AUTH_REFRESH_COOKIE_NAME,
            value=raw_refresh_token,
            max_age=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86_400,
            path=settings.AUTH_REFRESH_COOKIE_PATH,
            httponly=True,
            secure=settings.refresh_cookie_secure,
            samesite=settings.AUTH_REFRESH_COOKIE_SAMESITE,
        )

    def clear_refresh_cookie(self, response: Response, *, settings: Settings) -> None:
        response.delete_cookie(
            key=settings.AUTH_REFRESH_COOKIE_NAME,
            path=settings.AUTH_REFRESH_COOKIE_PATH,
            httponly=True,
            secure=settings.refresh_cookie_secure,
            samesite=settings.AUTH_REFRESH_COOKIE_SAMESITE,
        )

    def enforce_same_origin_csrf(self, request: Request, *, settings: Settings) -> None:
        """Validate Origin/Referer/Sec-Fetch-Site on cookie-authenticated auth endpoints."""
        sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
        explicit_allowed = set(settings.allowed_csrf_origins)
        origin_header = request.headers.get("origin")
        if sec_fetch_site == "cross-site":
            normalized_cross_site_origin = _normalize_origin(origin_header)
            allow_cross_site = (
                settings.AUTH_REFRESH_COOKIE_SAMESITE == "none"
                and settings.refresh_cookie_secure
                and normalized_cross_site_origin is not None
                and normalized_cross_site_origin in explicit_allowed
            )
            if not allow_cross_site:
                raise AppError(
                    code="CSRF_VALIDATION_FAILED",
                    message="Cross-site refresh requests are not permitted.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            return

        allowed = set(explicit_allowed)
        req_origin = _normalize_origin(str(request.base_url))
        if req_origin:
            allowed.add(req_origin)

        if origin_header is not None:
            normalized_origin = _normalize_origin(origin_header)
            if normalized_origin is None or normalized_origin not in allowed:
                raise AppError(
                    code="CSRF_VALIDATION_FAILED",
                    message="Request origin is not authorised for session refresh.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            return

        referer_header = request.headers.get("referer")
        if referer_header is not None:
            normalized_referer = _normalize_origin(referer_header)
            if normalized_referer is None or normalized_referer not in allowed:
                raise AppError(
                    code="CSRF_VALIDATION_FAILED",
                    message="Request referer is not authorised for session refresh.",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

    def issue_session(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        settings: Settings,
        family_id: uuid.UUID | None = None,
    ) -> str:
        """Persist a hashed refresh-session row and return its plaintext cookie token."""
        raw_token = generate_refresh_token()
        token_hash = hash_refresh_token(raw_token)
        now = utc_now()
        expires_at = now + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
        self._refresh_repo.create(
            session,
            user_id=user_id,
            family_id=family_id or uuid.uuid4(),
            token_hash=token_hash,
            expires_at=expires_at,
        )
        session.commit()
        return raw_token

    def issue_session_cookie(
        self,
        session: Session,
        *,
        response: Response,
        user_id: uuid.UUID,
        settings: Settings,
    ) -> str:
        raw_token = self.issue_session(session, user_id=user_id, settings=settings)
        self.set_refresh_cookie(response, raw_refresh_token=raw_token, settings=settings)
        return raw_token

    def rotate_and_refresh(
        self,
        session: Session,
        *,
        raw_refresh_token: str | None,
        settings: Settings,
        request_id: str | None = None,
    ) -> RefreshedSessionResult:
        """Validate cookie token, detect replay reuse, rotate atomically, and mint access JWT."""
        clear_headers = _clear_cookie_headers(settings, include_bearer=True)
        if not raw_refresh_token or not raw_refresh_token.strip():
            raise AppError(
                code="AUTH_REFRESH_MISSING",
                message="Session refresh cookie is missing.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=clear_headers,
            )

        token_hash = hash_refresh_token(raw_refresh_token)
        current = self._refresh_repo.get_by_token_hash(session, token_hash, for_update=True)
        if current is None:
            raise AppError(
                code="AUTH_REFRESH_INVALID",
                message="Refresh session is invalid or has been revoked.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=clear_headers,
            )

        now = utc_now()
        if current.revoked_at is not None:
            self._refresh_repo.revoke_family(session, family_id=current.family_id, revoked_at=now)
            self._audit_repo.create_event(
                session,
                action="AUTH_REFRESH_REPLAY_DETECTED",
                entity_type="user",
                entity_id=str(current.user_id),
                actor_user_id=current.user_id,
                request_id=request_id,
                details={"family_id": str(current.family_id)},
            )
            session.commit()
            raise AppError(
                code="AUTH_REFRESH_REVOKED",
                message="Refresh session has already been rotated or revoked.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=clear_headers,
            )

        if current.expires_at <= now:
            current.revoked_at = now
            session.commit()
            raise AppError(
                code="AUTH_REFRESH_EXPIRED",
                message="Refresh session has expired. Please sign in again.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=clear_headers,
            )

        user: User | None = self._user_repo.get_by_id(session, current.user_id)
        if user is None or not user.is_active:
            self._refresh_repo.revoke_family(session, family_id=current.family_id, revoked_at=now)
            session.commit()
            raise AppError(
                code="INACTIVE_USER",
                message="Account is inactive or unavailable.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=clear_headers,
            )

        new_raw_token = generate_refresh_token()
        new_session = self._refresh_repo.create(
            session,
            user_id=user.id,
            family_id=current.family_id,
            token_hash=hash_refresh_token(new_raw_token),
            expires_at=now + timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        )
        current.revoked_at = now
        current.last_used_at = now
        current.replaced_by_id = new_session.id
        session.commit()

        platform_roles = self._authz_service.get_active_platform_roles_for_user(
            session, user=user
        )
        access_token, expires_in = create_access_token(
            user_id=user.id,
            token_version=user.token_version,
            settings=settings,
        )
        return RefreshedSessionResult(
            response_payload=LoginResponse(
                access_token=access_token,
                token_type="bearer",
                expires_in=expires_in,
                user=UserPublic(
                    id=user.id,
                    email=user.email,
                    display_name=user.display_name,
                    is_active=user.is_active,
                    is_platform_admin=len(platform_roles) > 0,
                    platform_roles=platform_roles,
                    created_at=user.created_at,
                    updated_at=user.updated_at,
                ),
            ),
            raw_refresh_token=new_raw_token,
        )

    def revoke_user_sessions(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        response: Response | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._refresh_repo.revoke_all_for_user(session, user_id=user_id, revoked_at=utc_now())
        session.commit()
        if response is not None and settings is not None:
            self.clear_refresh_cookie(response, settings=settings)

    def revoke_by_cookie(
        self,
        session: Session,
        *,
        raw_refresh_token: str | None,
        response: Response,
        settings: Settings,
        request_id: str | None = None,
    ) -> bool:
        """Revoke refresh family from cookie during fallback logout."""
        if not raw_refresh_token or not raw_refresh_token.strip():
            self.clear_refresh_cookie(response, settings=settings)
            return False
        record = self._refresh_repo.get_by_token_hash(
            session,
            hash_refresh_token(raw_refresh_token),
            for_update=True,
        )
        self.clear_refresh_cookie(response, settings=settings)
        if record is None:
            return False
        now = utc_now()
        self._refresh_repo.revoke_family(session, family_id=record.family_id, revoked_at=now)
        self._audit_repo.create_event(
            session,
            action="AUTH_LOGOUT",
            entity_type="user",
            entity_id=str(record.user_id),
            actor_user_id=record.user_id,
            request_id=request_id,
            details={"mode": "refresh_cookie"},
        )
        session.commit()
        return True
