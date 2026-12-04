"""Authentication and controlled user-provisioning business service."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    TokenValidationError,
    create_access_token,
    decode_access_token,
    hash_password,
    normalize_email,
    validate_password_policy,
    verify_password,
)
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.user_repository import UserRepository

BEARER_CHALLENGE_HEADER = {"WWW-Authenticate": "Bearer"}


@dataclass(frozen=True)
class AuthenticatedSession:
    """Result of successful credential verification."""

    access_token: str
    expires_in: int
    user: User


class AuthService:
    """Coordinates authentication, token invalidation, profile updates, and provisioning."""

    def __init__(
        self,
        *,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()

    def authenticate_user(
        self,
        session: Session,
        *,
        email: str,
        password: str,
        settings: Settings,
        request_id: str | None = None,
    ) -> AuthenticatedSession:
        """Verify credentials, enforce active status, mint JWT, and audit login."""
        normalized = normalize_email(email)
        user = self._user_repo.get_by_email(session, normalized)

        candidate_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
        password_ok = verify_password(password, candidate_hash, settings)

        if user is None or not password_ok or not user.is_active:
            raise AppError(
                code="INVALID_CREDENTIALS",
                message="Invalid email or password.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=BEARER_CHALLENGE_HEADER,
            )

        token, expires_in = create_access_token(
            user_id=user.id,
            token_version=user.token_version,
            settings=settings,
        )
        self._audit_repo.create_event(
            session,
            action="AUTH_LOGIN_SUCCEEDED",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            request_id=request_id,
            details={"email": user.email},
        )
        session.commit()
        session.refresh(user)
        return AuthenticatedSession(access_token=token, expires_in=expires_in, user=user)

    def authenticate_token(
        self,
        session: Session,
        *,
        token: str,
        settings: Settings,
    ) -> User:
        """Validate a Bearer access token against DB state and token_version."""
        try:
            claims = decode_access_token(token=token, settings=settings)
        except TokenValidationError as exc:
            raise AppError(
                code="UNAUTHENTICATED",
                message="Could not validate credentials.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=BEARER_CHALLENGE_HEADER,
            ) from exc

        user = self._user_repo.get_by_id(session, claims.subject)
        if user is None or not user.is_active or user.token_version != claims.token_version:
            raise AppError(
                code="UNAUTHENTICATED",
                message="Could not validate credentials.",
                status_code=status.HTTP_401_UNAUTHORIZED,
                headers=BEARER_CHALLENGE_HEADER,
            )
        return user

    def logout_user(
        self,
        session: Session,
        *,
        user: User,
        request_id: str | None = None,
    ) -> None:
        """Invalidate all existing access tokens for the user and audit logout."""
        self._user_repo.increment_token_version(session, user.id)
        self._audit_repo.create_event(
            session,
            action="AUTH_LOGOUT",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            request_id=request_id,
            details={"email": user.email},
        )
        session.commit()

    def update_profile(
        self,
        session: Session,
        *,
        user: User,
        display_name: str,
        request_id: str | None = None,
    ) -> User:
        """Update permitted self-service profile fields and audit the change."""
        previous_name = user.display_name
        updated = self._user_repo.update_display_name(session, user, display_name)
        self._audit_repo.create_event(
            session,
            action="AUTH_PROFILE_UPDATED",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            request_id=request_id,
            details={
                "updated_fields": ["display_name"],
                "changed": previous_name != updated.display_name,
            },
        )
        session.commit()
        session.refresh(updated)
        return updated

    def change_password(
        self,
        session: Session,
        *,
        user: User,
        current_password: str,
        new_password: str,
        confirm_new_password: str | None,
        settings: Settings,
        request_id: str | None = None,
    ) -> None:
        """Verify current password, enforce policy, update hash, and revoke prior tokens."""
        if not verify_password(current_password, user.password_hash, settings):
            raise AppError(
                code="INVALID_CURRENT_PASSWORD",
                message="Current password is incorrect.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if confirm_new_password is not None and new_password != confirm_new_password:
            raise AppError(
                code="PASSWORD_CONFIRMATION_MISMATCH",
                message="New password and confirmation do not match.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        try:
            validate_password_policy(new_password)
        except ValueError as exc:
            raise AppError(
                code="WEAK_PASSWORD",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

        new_hash = hash_password(new_password, settings)
        self._user_repo.update_password_and_increment_token_version(session, user.id, new_hash)
        self._audit_repo.create_event(
            session,
            action="AUTH_PASSWORD_CHANGED",
            entity_type="user",
            entity_id=str(user.id),
            actor_user_id=user.id,
            request_id=request_id,
            details={"tokens_revoked": True},
        )
        session.commit()

    def create_user_cli(
        self,
        session: Session,
        *,
        email: str,
        display_name: str,
        password: str,
        settings: Settings,
    ) -> User:
        """Provision a new active user via the controlled CLI workflow."""
        normalized = normalize_email(email)
        if not normalized or "@" not in normalized:
            raise ValueError("A valid email address is required.")

        cleaned_name = display_name.strip()
        if not cleaned_name:
            raise ValueError("Display name must not be blank.")

        validate_password_policy(password)

        existing = self._user_repo.get_by_email(session, normalized)
        if existing is not None:
            raise ValueError(f"A user account with email '{normalized}' already exists.")

        pw_hash = hash_password(password, settings)
        try:
            user = self._user_repo.create(
                session,
                email=normalized,
                password_hash=pw_hash,
                display_name=cleaned_name,
                is_active=True,
            )
            self._audit_repo.create_event(
                session,
                action="USER_CREATED_CLI",
                entity_type="user",
                entity_id=str(user.id),
                actor_user_id=user.id,
                details={"email": user.email, "is_active": user.is_active},
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise ValueError(f"A user account with email '{normalized}' already exists.") from exc

        session.refresh(user)
        return user
