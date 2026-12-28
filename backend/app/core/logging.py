"""Structured logging, secret/storage redaction, and request correlation context."""
from __future__ import annotations

import json
import logging
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")

_REDACTION_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)postgres(?:ql)?(?:\+\w+)?://[^\s\"'`,;)]+"), "[REDACTED_DSN]"),
    (re.compile(r"\b(?:nak_live|nak_test|napi)_[A-Za-z0-9_-]{8,}\b"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-_\.=]+"), "Bearer [REDACTED]"),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b"),
        "[REDACTED_JWT]",
    ),
    (
        re.compile(r"(?i)https?://[a-z0-9.-]*\.storage\.[^\s\"'`,;)]+"),
        "[REDACTED_STORAGE_URL]",
    ),
    (
        re.compile(
            r"(?i)projects/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/"
            r"work-packages/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}/[^\s\"'`,;)]+"
        ),
        "[REDACTED_OBJECT_KEY]",
    ),
    (
        re.compile(
            r"(?i)\b(password|aws_secret_access_key|aws_access_key_id|"
            r"s3_secret_access_key|s3_access_key_id|secret_key|bucket|object_key)"
            r"\s*[:=]\s*[^\s\"'`,;)]+"
        ),
        r"\1=[REDACTED]",
    ),
    (
        re.compile(r"(?i)(X-Amz-(?:Signature|Credential)=)[^&\s\"']+"),
        r"\1[REDACTED]",
    ),
)


def redact_sensitive_text(value: str) -> str:
    """Scrub DSNs, tokens, credentials, storage endpoints, bucket labels, and object keys."""
    scrubbed = value
    for pattern, replacement in _REDACTION_PATTERNS:
        scrubbed = pattern.sub(replacement, scrubbed)
    return scrubbed


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line JSON with UTC timestamp, request ID, and redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "request_id": request_id_ctx.get(),
            "message": redact_sensitive_text(record.getMessage()),
        }
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger for structured non-secret output."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(handler)
    root_logger.setLevel(level.upper())
