"""Typed, sanitized exceptions for private evidence retrieval and AI preparation."""
from __future__ import annotations

from fastapi import status

from app.ai.providers.errors import sanitize_provider_error_message


class EvidencePreparationError(Exception):
    """Base sanitized failure raised during evidence retrieval, prep, or context assembly."""

    default_code: str = "EVIDENCE_PREPARATION_FAILED"
    default_status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        self.code = (code or self.default_code).strip() or self.default_code
        self.message = sanitize_provider_error_message(message)
        self.status_code = self.default_status_code if status_code is None else status_code
        super().__init__(self.message)

    def __repr__(self) -> str:
        return (
            f"{type(self).__name__}(code={self.code!r}, "
            f"status_code={self.status_code!r}, message={self.message!r})"
        )


class EvidenceNotFoundError(EvidencePreparationError):
    """Raised when the requested evidence record does not exist in project scope."""

    default_code = "EVIDENCE_NOT_FOUND"
    default_status_code = status.HTTP_404_NOT_FOUND


class EvidenceAccessDeniedError(EvidencePreparationError):
    """Raised when the caller lacks permission/scope or evidence status is unavailable."""

    default_code = "EVIDENCE_ACCESS_DENIED"
    default_status_code = status.HTTP_403_FORBIDDEN


class EvidenceStorageUnavailableError(EvidencePreparationError):
    """Raised when private SeaweedFS storage is unreachable or the object cannot be read."""

    default_code = "EVIDENCE_STORAGE_UNAVAILABLE"
    default_status_code = status.HTTP_503_SERVICE_UNAVAILABLE


class EvidenceIntegrityError(EvidencePreparationError):
    """Raised when retrieved object bytes fail stored size or SHA-256 verification."""

    default_code = "EVIDENCE_INTEGRITY_MISMATCH"
    default_status_code = status.HTTP_409_CONFLICT


class UnsupportedEvidenceMediaTypeError(EvidencePreparationError):
    """Raised when evidence media type or binary signature is not JPEG or PNG."""

    default_code = "UNSUPPORTED_EVIDENCE_MEDIA_TYPE"
    default_status_code = status.HTTP_422_UNPROCESSABLE_CONTENT


class InvalidEvidenceImageError(EvidencePreparationError):
    """Raised when image bytes are empty, corrupt, malformed, or exceed pixel safety bounds."""

    default_code = "INVALID_EVIDENCE_IMAGE"
    default_status_code = status.HTTP_422_UNPROCESSABLE_CONTENT


class ImageDerivativePreparationError(EvidencePreparationError):
    """Raised when an in-memory derivative cannot be produced within configured bounds."""

    default_code = "IMAGE_PREPARATION_FAILED"
    default_status_code = status.HTTP_422_UNPROCESSABLE_CONTENT


class UnsupportedInspectionContextError(EvidencePreparationError):
    """Raised when an activity/requirement has no governed visual criteria (fail-closed)."""

    default_code = "UNSUPPORTED_INSPECTION_CONTEXT"
    default_status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
