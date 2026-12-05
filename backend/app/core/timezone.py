"""Application IANA timezone helpers (UTC persistence vs. Asia/Kolkata display/scheduling)."""
from __future__ import annotations

from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DEFAULT_APP_TIMEZONE = "Asia/Kolkata"


def resolve_zoneinfo(timezone_name: str = DEFAULT_APP_TIMEZONE) -> ZoneInfo:
    """Validate and return an IANA ZoneInfo instance."""
    cleaned = timezone_name.strip()
    if not cleaned:
        raise ValueError("Timezone identifier must not be blank.")
    try:
        return ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone identifier: '{cleaned}'.") from exc


def to_app_timezone(dt: datetime, timezone_name: str = DEFAULT_APP_TIMEZONE) -> datetime:
    """Convert a timezone-aware datetime instant into the configured application timezone."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Naive datetimes are prohibited; supply a timezone-aware UTC datetime.")
    return dt.astimezone(resolve_zoneinfo(timezone_name))


def to_utc(dt: datetime, timezone_name: str = DEFAULT_APP_TIMEZONE) -> datetime:
    """Interpret a naive wall-clock or aware datetime in ``timezone_name`` and convert to UTC."""
    tz = resolve_zoneinfo(timezone_name)
    aware = dt.replace(tzinfo=tz) if dt.tzinfo is None or dt.utcoffset() is None else dt
    return aware.astimezone(UTC)
