"""Security primitives: Argon2id password hashing, password policy, and PyJWT tokens."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import Settings

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128
ACCESS_TOKEN_TYPE = "access"

# Precomputed valid Argon2id hash used when an account does not exist so login
# performs a full verification pass rather than returning immediately.
_DEFAULT_HASHER = PasswordHash((Argon2Hasher(time_cost=3, memory_cost=65536),))
DUMMY_PASSWORD_HASH = _DEFAULT_HASHER.hash("infrapulse-dummy-timing-guard-password")


class TokenValidationError(Exception):
    """Raised when an access token is missing required claims, expired, or invalid."""


@dataclass(frozen=True)
class AccessTokenClaims:
    """Validated claims extracted from an InfraPulse access JWT."""

    subject: uuid.UUID
    token_version: int
    issued_at: int
    expires_at: int


def normalize_email(email: str) -> str:
    """Normalize email addresses consistently for case-insensitive lookup and storage."""
    return email.strip().lower()


def validate_password_policy(password: str) -> None:
    """Validate password length bounds without modifying or trimming the input."""
    if len(password) < MIN_PASSWORD_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters."
        )


def _password_hasher(settings: Settings) -> PasswordHash:
    return PasswordHash(
        (
            Argon2Hasher(
                time_cost=settings.ARGON2_TIME_COST,
                memory_cost=settings.ARGON2_MEMORY_COST,
            ),
        )
    )


def hash_password(password: str, settings: Settings) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher(settings).hash(password)


def verify_password(plain_password: str, password_hash: str, settings: Settings) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher(settings).verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(
    *,
    user_id: uuid.UUID,
    token_version: int,
    settings: Settings,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    """Create a signed JWT access token and return ``(token, expires_in_seconds)``."""
    now = datetime.now(UTC)
    delta = expires_delta or timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    expires_at = now + delta
    payload: dict[str, str | int] = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "type": ACCESS_TOKEN_TYPE,
        "ver": token_version,
    }
    encoded = jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return encoded, max(1, int(delta.total_seconds()))


def decode_access_token(*, token: str, settings: Settings) -> AccessTokenClaims:
    """Decode and validate a JWT access token strictly."""
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "iat", "exp", "type", "ver"]},
        )
    except InvalidTokenError as exc:
        raise TokenValidationError("Invalid or expired access token.") from exc

    if payload.get("type") != ACCESS_TOKEN_TYPE:
        raise TokenValidationError("Invalid token type.")

    raw_sub = payload.get("sub")
    if not isinstance(raw_sub, str):
        raise TokenValidationError("Invalid token subject.")
    try:
        subject = uuid.UUID(raw_sub)
    except ValueError as exc:
        raise TokenValidationError("Malformed token subject.") from exc

    raw_ver = payload.get("ver")
    if not isinstance(raw_ver, int) or isinstance(raw_ver, bool) or raw_ver < 1:
        raise TokenValidationError("Invalid token version.")

    raw_iat = payload.get("iat")
    raw_exp = payload.get("exp")
    if (
        not isinstance(raw_iat, int)
        or isinstance(raw_iat, bool)
        or not isinstance(raw_exp, int)
        or isinstance(raw_exp, bool)
    ):
        raise TokenValidationError("Invalid token timestamps.")

    return AccessTokenClaims(
        subject=subject,
        token_version=raw_ver,
        issued_at=raw_iat,
        expires_at=raw_exp,
    )
