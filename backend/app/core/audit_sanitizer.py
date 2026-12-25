"""Validation and sanitization helpers for append-only AuditEvent metadata."""
from __future__ import annotations

import math
import re
from typing import Any

MAX_AUDIT_KEY_LENGTH = 100
MAX_AUDIT_STRING_LENGTH = 4000
MAX_AUDIT_DEPTH = 6

FORBIDDEN_EXACT_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "password_hash",
        "passcode",
        "secret",
        "secret_key",
        "client_secret",
        "private_key",
        "api_key",
        "token",
        "token_hash",
        "invitation_token",
        "invitation_url",
        "manual_fallback_url",
        "one_time_invitation_url",
        "smtp_password",
        "access_token",
        "refresh_token",
        "id_token",
        "jwt",
        "authorization",
        "cookie",
        "set_cookie",
        "presigned_url",
        "signed_url",
        "signature",
        "object_key",
        "storage_key",
        "bucket",
        "bucket_name",
        "endpoint_url",
        "s3_url",
        "raw_bytes",
        "file_bytes",
        "aws_access_key_id",
        "aws_secret_access_key",
        "account_number",
        "routing_number",
        "iban",
        "ifsc",
        "upi_id",
        "card_number",
        "cvv",
        "beneficiary_account",
        "bank_account",
        "aadhaar",
        "aadhaar_number",
        "pan",
        "pan_number",
        "otp",
        "kyc_document",
        "bank_credential",
        "webhook_secret",
        "client_id",
    }
)

FORBIDDEN_SUFFIXES: tuple[str, ...] = (
    "_password",
    "_password_hash",
    "_secret",
    "_token",
    "_token_hash",
    "_url",
    "_private_key",
    "_api_key",
    "_presigned_url",
    "_signed_url",
    "_object_key",
    "_storage_key",
    "_raw_bytes",
    "_file_bytes",
)

_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-_\.=]+")
_JWT_PATTERN = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_PRESIGNED_QUERY_PATTERN = re.compile(r"(?i)https?://[^\s]*(?:X-Amz-Signature|X-Amz-Credential)=")


def is_sensitive_audit_key(key: str) -> bool:
    """Return True if a metadata key carries storage internals, secrets, or tokens."""
    normalized = key.strip().lower()
    if normalized in FORBIDDEN_EXACT_KEYS:
        return True
    return normalized.endswith(FORBIDDEN_SUFFIXES)


def _looks_like_secret_string(value: str) -> bool:
    return bool(
        _PRESIGNED_QUERY_PATTERN.search(value)
        or _BEARER_PATTERN.search(value)
        or _JWT_PATTERN.search(value)
    )


def _scrub_string(value: str) -> str:
    if len(value) > MAX_AUDIT_STRING_LENGTH:
        value = value[:MAX_AUDIT_STRING_LENGTH] + "..."
    if _looks_like_secret_string(value):
        return "[REDACTED]"
    return value


def _validate_value_for_write(value: Any, *, depth: int, path: str) -> Any:
    if depth > MAX_AUDIT_DEPTH:
        raise ValueError(f"Audit metadata exceeds max nesting depth at '{path}'.")
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"Audit metadata contains non-finite float at '{path}'.")
        return value
    if isinstance(value, str):
        if "\x00" in value:
            raise ValueError(f"Audit metadata contains null byte at '{path}'.")
        if _looks_like_secret_string(value):
            raise ValueError(f"Audit metadata appears to contain sensitive token/URL at '{path}'.")
        return value[:MAX_AUDIT_STRING_LENGTH] if len(value) > MAX_AUDIT_STRING_LENGTH else value
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise ValueError(f"Audit metadata cannot contain binary bytes at '{path}'.")
    if isinstance(value, (list, tuple)):
        return [
            _validate_value_for_write(item, depth=depth + 1, path=f"{path}[{idx}]")
            for idx, item in enumerate(value)
        ]
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for raw_k, raw_v in value.items():
            if (
                not isinstance(raw_k, str)
                or not raw_k.strip()
                or len(raw_k.strip()) > MAX_AUDIT_KEY_LENGTH
            ):
                raise ValueError(f"Invalid audit metadata key at '{path}'.")
            clean_k = raw_k.strip()
            if is_sensitive_audit_key(clean_k):
                raise ValueError(
                    f"Sensitive metadata key '{clean_k}' is prohibited in audit_events."
                )
            cleaned[clean_k] = _validate_value_for_write(
                raw_v, depth=depth + 1, path=f"{path}.{clean_k}"
            )
        return cleaned
    raise ValueError(
        f"Unsupported audit metadata value type '{type(value).__name__}' at '{path}'."
    )


def validate_audit_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Validate and normalize structured metadata before inserting an AuditEvent."""
    if details is None:
        return {}
    if not isinstance(details, dict):
        raise ValueError("Audit metadata details must be a dictionary.")
    result = _validate_value_for_write(details, depth=0, path="details")
    assert isinstance(result, dict)
    return result


def sanitize_audit_details_for_read(details: dict[str, Any] | None) -> dict[str, Any]:
    """Recursively strip sensitive or internal storage fields before API serialization."""
    if not isinstance(details, dict):
        return {}
    return _sanitize_dict_for_read(details, depth=0)


def _sanitize_value_for_read(value: Any, *, depth: int) -> Any:
    if depth > MAX_AUDIT_DEPTH:
        return "[TRUNCATED]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return _scrub_string(value)
    if isinstance(value, list):
        return [_sanitize_value_for_read(item, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        return _sanitize_dict_for_read(value, depth=depth + 1)
    return str(value)


def _sanitize_dict_for_read(payload: dict[str, Any], *, depth: int) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for raw_k, raw_v in payload.items():
        if not isinstance(raw_k, str):
            continue
        if is_sensitive_audit_key(raw_k):
            continue
        sanitized[raw_k] = _sanitize_value_for_read(raw_v, depth=depth)
    return sanitized
