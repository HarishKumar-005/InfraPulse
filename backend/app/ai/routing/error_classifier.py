"""Structured quota and operational error classification for AI model-chain routing.

Distinguishes model-specific quota exhaustion (RPM, TPM, RPD), transient overload (503),
and malformed model outputs (failover-eligible) from terminal configuration, auth,
billing, invalid-model, and request-validation errors (must NOT fail over).
"""
from __future__ import annotations

import contextlib
import json
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from zoneinfo import ZoneInfo

from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionProviderError,
    VisionProviderUnavailableError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
    VisionTimeoutError,
    sanitize_provider_error_message,
)

_RETRY_DELAY_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*s\s*$", re.IGNORECASE)
_PACIFIC_TZ = ZoneInfo("America/Los_Angeles")


class FailureCategory(StrEnum):
    """Sanitized failure taxonomy controlling retry and model-failover decisions."""

    # Eligible for bounded retry and/or failover
    QUOTA_RPM_LIMITED = "QUOTA_RPM_LIMITED"
    QUOTA_TPM_LIMITED = "QUOTA_TPM_LIMITED"
    QUOTA_RPD_EXHAUSTED = "QUOTA_RPD_EXHAUSTED"
    RATE_LIMITED = "RATE_LIMITED"
    PROVIDER_OVERLOAD = "PROVIDER_OVERLOAD"
    TIMEOUT = "TIMEOUT"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    MALFORMED_RESPONSE = "MALFORMED_RESPONSE"

    # Circuit / budget skips recorded without invoking upstream
    CIRCUIT_OPEN = "CIRCUIT_OPEN"
    LOCAL_BUDGET_EXCEEDED = "LOCAL_BUDGET_EXCEEDED"
    UNCONFIGURED = "UNCONFIGURED"

    # Terminal / non-failover operational failures
    AUTH_FAILURE = "AUTH_FAILURE"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    BILLING_RESTRICTED = "BILLING_RESTRICTED"
    INVALID_MODEL = "INVALID_MODEL"
    INVALID_REQUEST = "INVALID_REQUEST"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


NON_FAILOVER_CATEGORIES: frozenset[FailureCategory] = frozenset(
    {
        FailureCategory.AUTH_FAILURE,
        FailureCategory.PERMISSION_DENIED,
        FailureCategory.BILLING_RESTRICTED,
        FailureCategory.INVALID_REQUEST,
    }
)


@dataclass(frozen=True)
class GeminiQuotaDetails:
    """Sanitized fields parsed from Google API error ``details[]`` payloads."""

    quota_id: str | None = None
    quota_metric: str | None = None
    quota_model: str | None = None
    quota_value: str | None = None
    retry_delay_seconds: float | None = None


@dataclass(frozen=True)
class ClassifiedProviderError:
    """Routing decision metadata derived from a provider exception."""

    category: FailureCategory
    is_failover_eligible: bool
    is_retryable_same_model: bool
    retry_delay_seconds: float | None
    cooldown_seconds: float
    safe_message: str
    quota_metric: str | None = None
    quota_id: str | None = None
    quota_model: str | None = None
    mark_daily_exhausted: bool = False


def parse_retry_delay_string(raw: object) -> float | None:
    """Parse Google RPC RetryInfo ``retryDelay`` strings such as ``'16s'`` or ``'1.5s'``."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        val = float(raw)
        return max(0.0, val) if math.isfinite(val) else None
    if not isinstance(raw, str):
        return None
    match = _RETRY_DELAY_RE.match(raw)
    if match:
        val = float(match.group(1))
        return max(0.0, val) if math.isfinite(val) else None
    return None


def compute_seconds_until_pacific_midnight(now_utc: datetime | None = None) -> float:
    """Compute conservative seconds until Google AI Studio daily quota reset (00:00 PT)."""
    ref = now_utc or datetime.now(UTC)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=UTC)
    now_pt = ref.astimezone(_PACIFIC_TZ)
    next_midnight_pt = (now_pt + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    delta = (next_midnight_pt - now_pt).total_seconds()
    return max(60.0, delta)


def _extract_details_list_from_payload(payload: object) -> list[Mapping[str, Any]]:
    if not isinstance(payload, Mapping):
        return []
    raw_details = payload.get("details")
    if isinstance(raw_details, list):
        return [d for d in raw_details if isinstance(d, Mapping)]
    error_obj = payload.get("error")
    if isinstance(error_obj, Mapping):
        nested = error_obj.get("details")
        if isinstance(nested, list):
            return [d for d in nested if isinstance(d, Mapping)]
    return []


def inspect_gemini_error_details(exc: BaseException) -> GeminiQuotaDetails:
    """Extract sanitized ``QuotaFailure`` and ``RetryInfo`` details from a Gemini SDK error."""
    details: list[Mapping[str, Any]] = []

    raw_details_attr = getattr(exc, "details", None)
    if callable(raw_details_attr):
        try:
            maybe = raw_details_attr()
            if isinstance(maybe, list):
                details.extend(d for d in maybe if isinstance(d, Mapping))
        except Exception:  # noqa: BLE001
            pass
    elif isinstance(raw_details_attr, list):
        details.extend(d for d in raw_details_attr if isinstance(d, Mapping))

    body_attr = getattr(exc, "body", None)
    if isinstance(body_attr, Mapping):
        details.extend(_extract_details_list_from_payload(body_attr))
    elif isinstance(body_attr, str):
        with contextlib.suppress(ValueError, TypeError):
            details.extend(_extract_details_list_from_payload(json.loads(body_attr)))

    response_attr = getattr(exc, "response", None)
    if response_attr is not None:
        json_fn = getattr(response_attr, "json", None)
        if callable(json_fn):
            with contextlib.suppress(Exception):
                details.extend(_extract_details_list_from_payload(json_fn()))

    quota_id: str | None = None
    quota_metric: str | None = None
    quota_model: str | None = None
    quota_value: str | None = None
    retry_delay: float | None = None

    for item in details:
        item_type = str(item.get("@type") or "")
        if item_type.endswith("RetryInfo") and retry_delay is None:
            retry_delay = parse_retry_delay_string(item.get("retryDelay"))
        elif item_type.endswith("QuotaFailure") and quota_id is None:
            violations = item.get("violations")
            if isinstance(violations, list) and violations:
                first = violations[0]
                if isinstance(first, Mapping):
                    qid = first.get("quotaId")
                    qmetric = first.get("quotaMetric")
                    qval = first.get("quotaValue")
                    qdims = first.get("quotaDimensions")
                    if isinstance(qid, str) and qid.strip():
                        quota_id = qid.strip()[:160]
                    if isinstance(qmetric, str) and qmetric.strip():
                        quota_metric = qmetric.strip()[:200]
                    if qval is not None:
                        quota_value = str(qval).strip()[:64]
                    if isinstance(qdims, Mapping):
                        qmodel = qdims.get("model")
                        if isinstance(qmodel, str) and qmodel.strip():
                            quota_model = qmodel.strip()[:128]

    return GeminiQuotaDetails(
        quota_id=quota_id,
        quota_metric=quota_metric,
        quota_model=quota_model,
        quota_value=quota_value,
        retry_delay_seconds=retry_delay,
    )


def _is_billing_or_project_restriction(message_lower: str, quota: GeminiQuotaDetails) -> bool:
    if quota.quota_value == "0":
        return True
    if any(
        needle in message_lower
        for needle in (
            "billing",
            "limit: 0",
            "free_tier_requests",
            "free tier is not available",
            "account has been",
            "spending cap",
            "prepayment",
        )
    ):
        return True
    return bool(quota.quota_id and "limit0" in quota.quota_id.lower())


def _is_invalid_model_error(message_lower: str, status_code: int | None) -> bool:
    if status_code == 404:
        return True
    return any(
        needle in message_lower
        for needle in (
            "model not found",
            "is not found for api version",
            "is not supported for generatecontent",
            "unknown model",
            "invalid model",
            "model unavailable",
            "model is unavailable",
            "model is not available",
        )
    )


def _is_oversized_or_schema_request_error(message_lower: str, status_code: int | None) -> bool:
    if status_code in (413, 415, 422):
        return True
    return any(
        needle in message_lower
        for needle in (
            "invalid json schema",
            "unsupported image",
            "unsupported media type",
            "exceeds the",
            "payload too large",
            "request payload",
            "invalid argument",
            "malformed",
        )
    )


def classify_provider_error(
    exc: BaseException,
    *,
    now_utc: datetime | None = None,
) -> ClassifiedProviderError:
    """Map a provider or SDK exception to a sanitized, routing-aware classification."""
    safe_msg = sanitize_provider_error_message(
        getattr(exc, "message", None) or str(exc) or "Provider request failed."
    )
    msg_lower = safe_msg.lower()
    status_code = getattr(exc, "status_code", None)
    quota = inspect_gemini_error_details(exc)

    explicit_retry = getattr(exc, "retry_after_seconds", None)
    retry_delay = (
        float(explicit_retry)
        if isinstance(explicit_retry, (int, float)) and not isinstance(explicit_retry, bool)
        else quota.retry_delay_seconds
    )

    if isinstance(exc, VisionAuthenticationError) or status_code == 401:
        return ClassifiedProviderError(
            category=FailureCategory.AUTH_FAILURE,
            is_failover_eligible=False,
            is_retryable_same_model=False,
            retry_delay_seconds=None,
            cooldown_seconds=0.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionPermissionError) or status_code == 403:
        is_billing = _is_billing_or_project_restriction(msg_lower, quota)
        return ClassifiedProviderError(
            category=(
                FailureCategory.BILLING_RESTRICTED
                if is_billing
                else FailureCategory.PERMISSION_DENIED
            ),
            is_failover_eligible=False,
            is_retryable_same_model=False,
            retry_delay_seconds=None,
            cooldown_seconds=0.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionRateLimitError) or status_code == 429:
        if _is_billing_or_project_restriction(msg_lower, quota):
            return ClassifiedProviderError(
                category=FailureCategory.BILLING_RESTRICTED,
                is_failover_eligible=False,
                is_retryable_same_model=False,
                retry_delay_seconds=None,
                cooldown_seconds=0.0,
                safe_message=safe_msg,
                quota_metric=quota.quota_metric,
                quota_id=quota.quota_id,
                quota_model=quota.quota_model,
            )
        qid_lower = (quota.quota_id or "").lower()
        qmetric_lower = (quota.quota_metric or "").lower()
        combined = f"{qid_lower} {qmetric_lower} {msg_lower}"

        if "perday" in combined or "per_day" in combined or "rpd" in combined:
            cooldown = compute_seconds_until_pacific_midnight(now_utc)
            if retry_delay is not None and retry_delay > 0:
                cooldown = max(retry_delay, min(cooldown, 86_400.0))
            return ClassifiedProviderError(
                category=FailureCategory.QUOTA_RPD_EXHAUSTED,
                is_failover_eligible=True,
                is_retryable_same_model=False,
                retry_delay_seconds=retry_delay,
                cooldown_seconds=cooldown,
                safe_message=safe_msg,
                quota_metric=quota.quota_metric,
                quota_id=quota.quota_id,
                quota_model=quota.quota_model,
                mark_daily_exhausted=True,
            )

        if "token" in combined or "tpm" in combined:
            cooldown = max(15.0, retry_delay if retry_delay is not None else 60.0)
            return ClassifiedProviderError(
                category=FailureCategory.QUOTA_TPM_LIMITED,
                is_failover_eligible=True,
                is_retryable_same_model=True,
                retry_delay_seconds=retry_delay,
                cooldown_seconds=min(cooldown, 300.0),
                safe_message=safe_msg,
                quota_metric=quota.quota_metric,
                quota_id=quota.quota_id,
                quota_model=quota.quota_model,
            )

        if "perminute" in combined or "per_minute" in combined or "rpm" in combined:
            cooldown = max(15.0, retry_delay if retry_delay is not None else 60.0)
            return ClassifiedProviderError(
                category=FailureCategory.QUOTA_RPM_LIMITED,
                is_failover_eligible=True,
                is_retryable_same_model=True,
                retry_delay_seconds=retry_delay,
                cooldown_seconds=min(cooldown, 300.0),
                safe_message=safe_msg,
                quota_metric=quota.quota_metric,
                quota_id=quota.quota_id,
                quota_model=quota.quota_model,
            )

        cooldown = max(15.0, retry_delay if retry_delay is not None else 60.0)
        return ClassifiedProviderError(
            category=FailureCategory.RATE_LIMITED,
            is_failover_eligible=True,
            is_retryable_same_model=True,
            retry_delay_seconds=retry_delay,
            cooldown_seconds=min(cooldown, 300.0),
            safe_message=safe_msg,
            quota_metric=quota.quota_metric,
            quota_id=quota.quota_id,
            quota_model=quota.quota_model,
        )

    if _is_invalid_model_error(msg_lower, status_code):
        # Model-specific 404 / unavailable model skips to next candidate; does NOT halt
        # the chain or mark daily quota exhausted. Shared auth/permission/billing remain terminal.
        return ClassifiedProviderError(
            category=FailureCategory.INVALID_MODEL,
            is_failover_eligible=True,
            is_retryable_same_model=False,
            retry_delay_seconds=None,
            cooldown_seconds=300.0,
            safe_message=safe_msg,
            mark_daily_exhausted=False,
        )

    if isinstance(exc, VisionInvalidRequestError) or status_code == 400 or (
        _is_oversized_or_schema_request_error(msg_lower, status_code)
    ):
        return ClassifiedProviderError(
            category=FailureCategory.INVALID_REQUEST,
            is_failover_eligible=False,
            is_retryable_same_model=False,
            retry_delay_seconds=None,
            cooldown_seconds=0.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionTimeoutError) or status_code == 408:
        return ClassifiedProviderError(
            category=FailureCategory.TIMEOUT,
            is_failover_eligible=True,
            is_retryable_same_model=bool(getattr(exc, "retryable", False)),
            retry_delay_seconds=None,
            cooldown_seconds=20.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionTemporaryUpstreamError) or (
        isinstance(status_code, int) and 500 <= status_code < 600
    ):
        # Transient overload (e.g. 503): short cooldown only — NEVER mark daily quota exhausted.
        return ClassifiedProviderError(
            category=FailureCategory.PROVIDER_OVERLOAD,
            is_failover_eligible=True,
            is_retryable_same_model=True,
            retry_delay_seconds=retry_delay,
            cooldown_seconds=30.0,
            safe_message=safe_msg,
            mark_daily_exhausted=False,
        )

    if isinstance(exc, VisionProviderUnavailableError):
        return ClassifiedProviderError(
            category=FailureCategory.CONNECTION_ERROR,
            is_failover_eligible=True,
            is_retryable_same_model=bool(getattr(exc, "retryable", False)),
            retry_delay_seconds=None,
            cooldown_seconds=30.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionInvalidResponseError):
        return ClassifiedProviderError(
            category=FailureCategory.MALFORMED_RESPONSE,
            is_failover_eligible=True,
            is_retryable_same_model=False,
            retry_delay_seconds=None,
            cooldown_seconds=10.0,
            safe_message=safe_msg,
        )

    if isinstance(exc, VisionProviderError):
        return ClassifiedProviderError(
            category=FailureCategory.UNKNOWN_ERROR,
            is_failover_eligible=bool(exc.retryable),
            is_retryable_same_model=bool(exc.retryable),
            retry_delay_seconds=None,
            cooldown_seconds=15.0 if exc.retryable else 0.0,
            safe_message=safe_msg,
        )

    return ClassifiedProviderError(
        category=FailureCategory.UNKNOWN_ERROR,
        is_failover_eligible=False,
        is_retryable_same_model=False,
        retry_delay_seconds=None,
        cooldown_seconds=0.0,
        safe_message=safe_msg,
    )
