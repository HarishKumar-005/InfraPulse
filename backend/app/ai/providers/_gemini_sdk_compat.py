"""SDK exception & transport compatibility isolation for ``google-genai``.

Verified against pinned SDK version ``google-genai==3.11.0``
(declared source range ``google-genai>=3.2.0,<4.0``).

In ``google-genai==3.11.0``, ``client.aio.decisions.create(...)`` dispatches via
the SDK's next-generation transport (``google.genai._gaos``) and raises
exceptions defined in the internal module ``google.genai._interactions_errors``
rather than inheriting from public ``google.genai.errors.APIError``.

This module isolates that private SDK dependency in a single place so domain,
orchestration, and API modules never import internal SDK modules, and provides a
safe structural fallback if a future 3.x patch renames or removes
``_interactions_errors``.
"""
from __future__ import annotations

import asyncio
from importlib import import_module
from typing import Any

import httpx
from google.genai import errors as public_genai_errors

PINNED_GOOGLE_GENAI_VERSION = "3.11.0"

try:
    import httpx2 as _httpx2
except ImportError:  # pragma: no cover - installed with google-genai 3.x
    _httpx2 = None  # type: ignore[assignment]


def _load_interactions_errors_module() -> Any | None:
    """Safely load ``google.genai._interactions_errors`` if present in installed SDK."""
    try:
        return import_module("google.genai._interactions_errors")
    except ImportError:
        return None


_interactions_errors = _load_interactions_errors_module()


def _pick_error_types(
    module: Any | None,
    names: tuple[str, ...],
) -> tuple[type[BaseException], ...]:
    collected: list[type[BaseException]] = []
    if module is None:
        return ()
    for name in names:
        candidate = getattr(module, name, None)
        if isinstance(candidate, type) and issubclass(candidate, BaseException):
            collected.append(candidate)
    return tuple(collected)


NEXTGEN_API_STATUS_ERROR: type[BaseException] | None = (
    getattr(_interactions_errors, "APIStatusError", None)
    if isinstance(getattr(_interactions_errors, "APIStatusError", None), type)
    else None
)

TIMEOUT_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        (
            asyncio.TimeoutError,
            httpx.TimeoutException,
            *_pick_error_types(_httpx2, ("TimeoutException",)),
            *_pick_error_types(_interactions_errors, ("APITimeoutError",)),
        )
    )
)

CONNECT_TIMEOUT_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        (
            httpx.ConnectTimeout,
            *_pick_error_types(_httpx2, ("ConnectTimeout",)),
        )
    )
)

CONNECT_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        (
            httpx.ConnectError,
            *_pick_error_types(_httpx2, ("ConnectError",)),
            *_pick_error_types(_interactions_errors, ("APIConnectionError",)),
        )
    )
)

RESPONSE_VALIDATION_EXCEPTIONS: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        (
            *_pick_error_types(public_genai_errors, ("UnknownApiResponseError",)),
            *_pick_error_types(_interactions_errors, ("APIResponseValidationError",)),
        )
    )
)

STATUS_ERROR_BASE_TYPES: tuple[type[BaseException], ...] = tuple(
    dict.fromkeys(
        (
            *_pick_error_types(public_genai_errors, ("APIError",)),
            *_pick_error_types(_interactions_errors, ("APIStatusError",)),
        )
    )
)


def extract_sdk_status_code(exc: BaseException) -> int | None:
    """Return integer HTTP status code from a public or compat SDK exception."""
    for attr in ("status_code", "code"):
        raw = getattr(exc, attr, None)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return raw
    response = getattr(exc, "response", None)
    resp_status = getattr(response, "status_code", None)
    if isinstance(resp_status, int) and not isinstance(resp_status, bool):
        return resp_status
    return None


def is_sdk_status_error(exc: BaseException) -> bool:
    """Identify SDK HTTP status exceptions via public/compat bases or status contract.

    If a future ``google-genai`` patch moves Decisions API exceptions off
    ``_interactions_errors`` without inheriting from ``google.genai.errors.APIError``,
    an exception originating from a ``google.genai`` module that carries an integer
    HTTP ``status_code`` (or ``response.status_code``) still resolves cleanly without
    class-name substring heuristics.
    """
    if isinstance(exc, STATUS_ERROR_BASE_TYPES):
        return True
    exc_module = getattr(type(exc), "__module__", "") or ""
    if exc_module.startswith("google.genai"):
        return extract_sdk_status_code(exc) is not None
    return False


def extract_retry_after_header(exc: BaseException) -> str | None:
    """Read raw ``Retry-After`` header string from an SDK exception response if present."""
    response_obj = getattr(exc, "response", None)
    headers = getattr(response_obj, "headers", None)
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if raw is None:
        raw = headers.get("retry-after")
    return raw if isinstance(raw, str) else None


__all__ = [
    "CONNECT_EXCEPTIONS",
    "CONNECT_TIMEOUT_EXCEPTIONS",
    "NEXTGEN_API_STATUS_ERROR",
    "PINNED_GOOGLE_GENAI_VERSION",
    "RESPONSE_VALIDATION_EXCEPTIONS",
    "STATUS_ERROR_BASE_TYPES",
    "TIMEOUT_EXCEPTIONS",
    "extract_retry_after_header",
    "extract_sdk_status_code",
    "is_sdk_status_error",
]
