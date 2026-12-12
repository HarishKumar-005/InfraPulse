"""Provider-independent exception hierarchy for external and local vision providers.

Exception messages must remain safe for structured logging and operator UI display:
never include API tokens, Bearer headers, raw upstream response payloads, or image bytes.
"""
from __future__ import annotations

import re

_MAX_ERROR_MESSAGE_LENGTH = 500
_BEARER_RE = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-_\.=]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_DATA_URI_RE = re.compile(r"(?i)data:image/[a-z0-9+.-]+;base64,[A-Za-z0-9+/=]+")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_provider_error_message(raw_message: str) -> str:
    """Scrub tokens, base64 image URIs, and control characters from error messages."""
    cleaned = _CONTROL_RE.sub(" ", raw_message).strip()
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", cleaned)
    cleaned = _JWT_RE.sub("[REDACTED_TOKEN]", cleaned)
    cleaned = _DATA_URI_RE.sub("[REDACTED_IMAGE_DATA]", cleaned)
    if not cleaned:
        return "Vision provider operation failed."
    if len(cleaned) > _MAX_ERROR_MESSAGE_LENGTH:
        return cleaned[: _MAX_ERROR_MESSAGE_LENGTH - 3] + "..."
    return cleaned


class VisionProviderError(Exception):
    """Base exception for all vision provider failures."""

    default_code: str = "vision_provider_error"
    default_retryable: bool = False

    def __init__(
        self,
        message: str = "Vision provider operation failed.",
        *,
        code: str | None = None,
        provider_id: str | None = None,
        retryable: bool | None = None,
        status_code: int | None = None,
    ) -> None:
        self.code = (code or self.default_code).strip() or self.default_code
        self.message = sanitize_provider_error_message(message)
        self.provider_id = provider_id.strip() if provider_id and provider_id.strip() else None
        self.retryable = self.default_retryable if retryable is None else bool(retryable)
        self.status_code = status_code
        super().__init__(self.message)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(code={self.code!r}, provider_id={self.provider_id!r}, "
            f"retryable={self.retryable!r}, message={self.message!r})"
        )


class VisionAuthenticationError(VisionProviderError):
    """Raised when provider credentials are missing, malformed, or rejected (e.g. HTTP 401)."""

    default_code = "vision_authentication_failed"
    default_retryable = False


class VisionPermissionError(VisionProviderError):
    """Raised when authenticated credentials lack permission for the requested model/account."""

    default_code = "vision_permission_denied"
    default_retryable = False


class VisionRateLimitError(VisionProviderError):
    """Raised when the upstream provider rejects a request due to rate or quota limits."""

    default_code = "vision_rate_limited"
    default_retryable = True

    def __init__(
        self,
        message: str = "Vision provider rate limit exceeded.",
        *,
        code: str | None = None,
        provider_id: str | None = None,
        retryable: bool | None = None,
        status_code: int | None = 429,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(
            message,
            code=code,
            provider_id=provider_id,
            retryable=retryable,
            status_code=status_code,
        )
        self.retry_after_seconds = retry_after_seconds


class VisionTimeoutError(VisionProviderError):
    """Raised when connecting to or awaiting a response from the provider times out."""

    default_code = "vision_timeout"
    default_retryable = True


class VisionInvalidRequestError(VisionProviderError):
    """Raised when the normalized request violates provider payload/input limits."""

    default_code = "vision_invalid_request"
    default_retryable = False


class VisionInvalidResponseError(VisionProviderError):
    """Raised when provider output is malformed, unparseable, or violates contract invariants."""

    default_code = "vision_invalid_response"
    default_retryable = False


class VisionTemporaryUpstreamError(VisionProviderError):
    """Raised on transient upstream 5xx or transport errors safe for bounded retry."""

    default_code = "vision_temporary_upstream_error"
    default_retryable = True


class VisionProviderUnavailableError(VisionProviderError):
    """Raised when the provider endpoint, service, or runtime is unreachable or disabled."""

    default_code = "vision_provider_unavailable"
    default_retryable = True
