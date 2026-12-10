"""Server-side parsing and clock-skew validation for Geo-02 evidence location metadata."""
from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import status
from pydantic import ValidationError

from app.api.v1.error_handlers import AppError
from app.schemas.evidence import EvidenceLocationMetadataInput

MAX_FUTURE_CLOCK_SKEW = timedelta(minutes=5)
MAX_PAST_SUBMISSION_AGE = timedelta(hours=24)


def _reject_non_finite_json_constant(constant: str) -> Any:
    raise ValueError(f"Non-finite JSON constant '{constant}' is not allowed.")


def _normalize_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def parse_and_validate_location_metadata(
    raw_payload: str | None,
    *,
    server_now: datetime,
) -> EvidenceLocationMetadataInput | None:
    """Parse optional multipart ``location_metadata`` JSON and enforce server tolerances.

    Never echoes raw coordinates or unredacted location payloads into error messages or logs.
    """
    if raw_payload is None:
        return None
    stripped = raw_payload.strip()
    if not stripped:
        return None

    try:
        parsed = json.loads(stripped, parse_constant=_reject_non_finite_json_constant)
    except ValueError as exc:
        raise AppError(
            code="INVALID_LOCATION_METADATA",
            message="location_metadata must be a valid JSON object without non-finite numbers.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        ) from exc

    if not isinstance(parsed, dict):
        raise AppError(
            code="INVALID_LOCATION_METADATA",
            message="location_metadata must be a JSON object.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )

    try:
        validated = EvidenceLocationMetadataInput.model_validate(parsed)
    except ValidationError as exc:
        details = [
            {
                "code": str(item.get("type", "validation_error")).upper(),
                "message": str(item.get("msg", "Invalid location metadata field.")),
                "field": ".".join(str(part) for part in item.get("loc", ())),
            }
            for item in exc.errors()
        ]
        raise AppError(
            code="INVALID_LOCATION_METADATA",
            message="Location metadata failed validation rules.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=details,
        ) from exc

    now_utc = _normalize_utc(server_now)
    earliest_allowed = now_utc - MAX_PAST_SUBMISSION_AGE
    latest_allowed = now_utc + MAX_FUTURE_CLOCK_SKEW

    for field_name, ts in (
        ("location_acquired_at", validated.location_acquired_at),
        ("photo_captured_at", validated.photo_captured_at),
    ):
        if ts is None:
            continue
        if ts > latest_allowed:
            raise AppError(
                code="INVALID_LOCATION_METADATA",
                message=(
                    f"{field_name} exceeds maximum allowed future clock skew "
                    f"({int(MAX_FUTURE_CLOCK_SKEW.total_seconds() // 60)} minutes)."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[
                    {
                        "code": "CLOCK_SKEW_FUTURE",
                        "message": (
                            "Timestamp is too far in the future relative to server UTC time."
                        ),
                        "field": field_name,
                    }
                ],
            )
        if ts < earliest_allowed:
            raise AppError(
                code="INVALID_LOCATION_METADATA",
                message=(
                    f"{field_name} is older than maximum allowed age "
                    f"({int(MAX_PAST_SUBMISSION_AGE.total_seconds() // 3600)} hours)."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                details=[
                    {
                        "code": "CLOCK_SKEW_STALE",
                        "message": "Timestamp is too old relative to server UTC time.",
                        "field": field_name,
                    }
                ],
            )

    return validated
