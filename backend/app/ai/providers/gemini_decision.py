"""Google AI Studio Gemini Decision 2 adapter implementing VisionProvider.

Official references:
- https://codelabs.developers.google.com/getting-started-with-gemini-decisions-api
- https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions
- https://docs.cloud.google.com/gemini/platform/models/capabilities/decisions/developer-guide
- https://googleapis.github.io/python-genai/

This adapter strictly implements the provider-independent :class:`VisionProvider`
protocol using the official ``google-genai`` Developer API (`v1beta`) Decisions
resource (``client.aio.decisions.create``). It sends only sanitized photographic
derivatives and catalog-derived criteria, normalizes outputs into InfraPulse
contracts, and never writes or modifies human inspection decisions.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import math
import random
import re
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from io import BytesIO
from typing import TYPE_CHECKING, Any

from google import genai
from google.genai import types as genai_types
from PIL import Image, UnidentifiedImageError
from pydantic import SecretStr

from app.ai.domain.vocabulary import EvidenceMediaMimeType, VisualAssessmentOutcome
from app.ai.providers._gemini_sdk_compat import (
    CONNECT_EXCEPTIONS as _CONNECT_EXCEPTIONS,
)
from app.ai.providers._gemini_sdk_compat import (
    CONNECT_TIMEOUT_EXCEPTIONS as _CONNECT_TIMEOUT_EXCEPTIONS,
)
from app.ai.providers._gemini_sdk_compat import (
    RESPONSE_VALIDATION_EXCEPTIONS as _RESPONSE_VALIDATION_EXCEPTIONS,
)
from app.ai.providers._gemini_sdk_compat import (
    TIMEOUT_EXCEPTIONS as _TIMEOUT_EXCEPTIONS,
)
from app.ai.providers._gemini_sdk_compat import (
    extract_retry_after_header as _extract_retry_after_header,
)
from app.ai.providers._gemini_sdk_compat import (
    extract_sdk_status_code as _extract_sdk_status_code,
)
from app.ai.providers._gemini_sdk_compat import (
    is_sdk_status_error as _is_sdk_status_error,
)
from app.ai.providers.base import (
    CriterionFinding,
    InspectionCriterionRequest,
    ProviderUsageMetadata,
    VisionInspectionRequest,
    VisionInspectionResult,
    extract_structured_finding_details,
)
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

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)

GEMINI_PROVIDER_ID = "google_gemini"
DEFAULT_GEMINI_DECISION_MODEL_ID = "gemini-decision-2"
GEMINI_API_VERSION = "v1beta"
GEMINI_PROMPT_VERSION = "gemini-decision-prompt-v3"

# Documented probability distribution tolerance matching CriterionFinding invariant.
PROBABILITY_SUM_TOLERANCE = 0.02

# Safety & payload limits aligned with InfraPulse evidence preparation contracts.
MAX_GEMINI_IMAGES = 4
MAX_GEMINI_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MiB raw image limit (derivative <= 2 MiB)
MAX_GEMINI_IMAGE_PIXELS = 40_000_000
MAX_GEMINI_QUESTIONS = 64

_QUESTION_KEY_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_API_KEY_QUERY_RE = re.compile(r"(?i)([?&]key=)[^&\s]+")
_GOOG_API_KEY_RE = re.compile(r"(?i)\bx-goog-api-key[:=]\s*\S+")
_AI_STUDIO_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{10,}\b")

_PLACEHOLDER_KEY_PREFIXES = (
    "replace_with_",
    "your_",
    "changeme",
    "example_",
)

_SUPPORTED_MIME_TO_PIL_FORMATS: dict[EvidenceMediaMimeType, tuple[str, ...]] = {
    EvidenceMediaMimeType.JPEG: ("JPEG", "MPO"),
    EvidenceMediaMimeType.PNG: ("PNG",),
}

_ALLOWED_VISUAL_OUTCOMES: frozenset[VisualAssessmentOutcome] = frozenset(
    {
        VisualAssessmentOutcome.VISIBLY_SATISFIED,
        VisualAssessmentOutcome.VISIBLE_ISSUE,
        VisualAssessmentOutcome.INCONCLUSIVE,
        VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
    }
)

_OUTCOME_CRITERIA_DESCRIPTIONS: dict[VisualAssessmentOutcome, str] = {
    VisualAssessmentOutcome.VISIBLY_SATISFIED: (
        "The required visual condition is clearly observable in the photo(s) and appears "
        "visibly satisfied without apparent defects. Do not rely on non-visual assumptions."
    ),
    VisualAssessmentOutcome.VISIBLE_ISSUE: (
        "A specific, identifiable visible condition in the photo(s) conflicts with the criterion "
        "(defect, missing required visible element, unfinished stage, or clear hazard). Never "
        "select this when the relevant area is ambiguous, occluded, or out of frame."
    ),
    VisualAssessmentOutcome.INCONCLUSIVE: (
        "Relevant visual information for the criterion is visible in the photo(s), but visual "
        "ambiguity (angle, lighting, distance, or partial view) prevents reliably determining "
        "whether the criterion is satisfied. Prefer this over inventing a defect."
    ),
    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE: (
        "Required visual detail is missing, obstructed, backfilled/concealed, poorly framed, "
        "blurry, or out of frame, making photographic verification unsuitable."
    ),
}


def _default_jitter() -> float:
    return random.uniform(0.5, 1.0)


def _extract_secret_value(token: SecretStr | str | None) -> str | None:
    if token is None:
        return None
    raw = token.get_secret_value() if isinstance(token, SecretStr) else token
    cleaned = raw.strip()
    return cleaned if cleaned else None


def _is_placeholder_key(value: str) -> bool:
    lowered = value.strip().lower()
    return any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_KEY_PREFIXES)


def _sanitize_gemini_error_text(raw_message: str) -> str:
    scrubbed = _API_KEY_QUERY_RE.sub(r"\1[REDACTED]", raw_message)
    scrubbed = _GOOG_API_KEY_RE.sub("x-goog-api-key=[REDACTED]", scrubbed)
    scrubbed = _AI_STUDIO_KEY_RE.sub("[REDACTED_API_KEY]", scrubbed)
    return sanitize_provider_error_message(scrubbed)


def _parse_retry_after_header(value: str | None) -> float | None:
    if value is None:
        return None
    stripped = value.strip()
    if not stripped:
        return None
    try:
        seconds = float(stripped)
        if math.isfinite(seconds):
            return max(0.0, seconds)
        return None
    except ValueError:
        pass
    try:
        target = parsedate_to_datetime(stripped)
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        delta = (target - datetime.now(UTC)).total_seconds()
        return max(0.0, delta)
    except (TypeError, ValueError, OverflowError):
        return None


def _read_field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _reject_bool_float(value: object, *, field_name: str, provider_id: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise VisionInvalidResponseError(
            f"Provider response field '{field_name}' must be numeric.",
            provider_id=provider_id,
        )
    numeric = float(value)
    if not math.isfinite(numeric):
        raise VisionInvalidResponseError(
            f"Provider response field '{field_name}' must be finite.",
            provider_id=provider_id,
        )
    return numeric


def build_gemini_sdk_client(
    *,
    api_key: SecretStr | str | None,
    api_version: str = GEMINI_API_VERSION,
) -> genai.Client:
    """Create one Google AI Studio ``google-genai`` client without network I/O."""
    cleaned_key = _extract_secret_value(api_key)
    if not cleaned_key or _is_placeholder_key(cleaned_key):
        raise VisionAuthenticationError(
            "Google Gemini API key is not configured.",
            provider_id=GEMINI_PROVIDER_ID,
        )
    try:
        # Disable hidden SDK retries (attempts=1) so bounded retry policy stays deterministic.
        return genai.Client(
            api_key=cleaned_key,
            http_options=genai_types.HttpOptions(
                api_version=api_version,
                retry_options=genai_types.HttpRetryOptions(attempts=1),
            ),
        )
    except Exception as exc:  # noqa: BLE001
        safe = _sanitize_gemini_error_text(str(exc))
        raise VisionProviderUnavailableError(
            f"Failed to initialize Google Gemini SDK client: {safe}",
            provider_id=GEMINI_PROVIDER_ID,
            retryable=False,
        ) from exc


class GeminiDecisionProvider:
    """Asynchronous Google AI Studio provider for ``gemini-decision-2``."""

    def __init__(
        self,
        *,
        client: Any | None,
        api_key: SecretStr | str | None = None,
        model_id: str = DEFAULT_GEMINI_DECISION_MODEL_ID,
        api_version: str = GEMINI_API_VERSION,
        connect_timeout_seconds: float = 5.0,
        read_timeout_seconds: float = 30.0,
        max_concurrency: int = 2,
        max_retries: int = 2,
        initial_backoff_seconds: float = 0.5,
        max_backoff_seconds: float = 8.0,
        max_retry_after_seconds: float = 30.0,
        use_noul_for_binary: bool = False,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter_fn: Callable[[], float] = _default_jitter,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1.")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative.")
        if connect_timeout_seconds <= 0.0 or read_timeout_seconds <= 0.0:
            raise ValueError("Timeouts must be positive.")
        if initial_backoff_seconds < 0.0 or max_backoff_seconds < 0.0:
            raise ValueError("Backoff durations must be non-negative.")
        if max_retry_after_seconds < 0.0:
            raise ValueError("max_retry_after_seconds must be non-negative.")

        cleaned_model = model_id.strip()
        if not cleaned_model:
            raise ValueError("model_id must not be blank.")
        cleaned_version = api_version.strip()
        if not cleaned_version:
            raise ValueError("api_version must not be blank.")

        self._client = client
        self._blank_key_supplied = isinstance(api_key, str) and not api_key.strip()
        if isinstance(api_key, SecretStr) and not api_key.get_secret_value().strip():
            self._blank_key_supplied = True
        self._api_key: SecretStr | None = (
            api_key
            if isinstance(api_key, SecretStr) and api_key.get_secret_value().strip()
            else (
                SecretStr(api_key.strip())
                if isinstance(api_key, str) and api_key.strip()
                else None
            )
        )
        self._model_id = cleaned_model
        self._api_version = cleaned_version
        self._connect_timeout_seconds = float(connect_timeout_seconds)
        self._read_timeout_seconds = float(read_timeout_seconds)
        self._max_concurrency = int(max_concurrency)
        self._max_retries = int(max_retries)
        self._initial_backoff_seconds = float(initial_backoff_seconds)
        self._max_backoff_seconds = float(max_backoff_seconds)
        self._max_retry_after_seconds = float(max_retry_after_seconds)
        self._use_noul_for_binary = bool(use_noul_for_binary)
        self._sleep_fn = sleep_fn
        self._jitter_fn = jitter_fn
        self._semaphore = asyncio.Semaphore(self._max_concurrency)

    @classmethod
    def from_settings(
        cls,
        settings: Settings,
        *,
        client: Any | None,
    ) -> GeminiDecisionProvider:
        """Build a GeminiDecisionProvider using application Settings and shared SDK client."""
        return cls(
            client=client,
            api_key=settings.GEMINI_API_KEY,
            model_id=settings.GEMINI_MODEL,
            connect_timeout_seconds=settings.AI_CONNECT_TIMEOUT_SECONDS,
            read_timeout_seconds=settings.AI_READ_TIMEOUT_SECONDS,
            max_concurrency=settings.AI_MAX_CONCURRENCY,
            max_retries=settings.AI_MAX_RETRIES,
        )

    @property
    def provider_id(self) -> str:
        return GEMINI_PROVIDER_ID

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def prompt_version(self) -> str:
        """Stable version identifier for Gemini Decisions criterion instructions."""
        return GEMINI_PROMPT_VERSION

    def _has_credentials(self) -> bool:
        if self._blank_key_supplied:
            return False
        secret_key = _extract_secret_value(self._api_key)
        if secret_key is not None:
            return not _is_placeholder_key(secret_key)
        return self._client is not None

    def __repr__(self) -> str:
        return (
            f"GeminiDecisionProvider(provider_id={self.provider_id!r}, "
            f"model_id={self._model_id!r}, api_version={self._api_version!r}, "
            f"max_concurrency={self._max_concurrency}, max_retries={self._max_retries}, "
            f"credentials_configured={self._has_credentials()!r}, "
            f"client_configured={self._client is not None!r})"
        )

    def __str__(self) -> str:
        return repr(self)

    def _require_ready_client(self) -> Any:
        if self._blank_key_supplied:
            raise VisionAuthenticationError(
                "Google Gemini API key must not be blank.",
                provider_id=self.provider_id,
            )
        secret_key = _extract_secret_value(self._api_key)
        if secret_key is not None and _is_placeholder_key(secret_key):
            raise VisionAuthenticationError(
                "Google Gemini API key uses an invalid placeholder value.",
                provider_id=self.provider_id,
            )
        if self._client is None:
            if secret_key is None:
                raise VisionAuthenticationError(
                    "Google Gemini API key is not configured.",
                    provider_id=self.provider_id,
                )
            raise VisionProviderUnavailableError(
                "Shared Gemini Decisions SDK client is unavailable.",
                provider_id=self.provider_id,
                retryable=False,
            )
        return self._client

    def _build_context_text(self, request: VisionInspectionRequest) -> str:
        # Strict privacy minimization: never include image_ref, DB primary keys,
        # SeaweedFS keys, GPS coordinates, contractor/user names, or credentials.
        lines = [
            "Advisory Infrastructure Photographic Inspection",
            f"Policy Version: {request.policy_version}",
            f"Work Activity Code: {request.activity_code}",
        ]
        if request.activity_name:
            lines.append(f"Work Activity Name: {request.activity_name}")
        lines.append(f"Evidence Requirement Code: {request.requirement_code}")
        if request.requirement_label:
            lines.append(f"Evidence Requirement Label: {request.requirement_label}")
        if request.requirement_description:
            lines.append(f"Evidence Requirement Description: {request.requirement_description}")
        if request.photo_guidance:
            lines.append(f"Photo Guidance: {request.photo_guidance}")
        lines.extend(
            [
                f"Image Count: {len(request.images)}",
                "Scope Note: Assess ONLY what is visibly observable in the supplied image(s) "
                "and where in the frame it appears relative to the criterion. Each question is "
                "independent. Clearly separate visible evidence from engineering properties "
                "that photographs cannot establish: never infer measured compaction density, "
                "material strength, pavement thickness, subsurface depth, mix grade, electrical "
                "continuity, or engineering compliance. If no reliable visual observation is "
                "possible, choose INCONCLUSIVE or INSUFFICIENT_EVIDENCE rather than inventing "
                "a defect. This decision classifier outputs categorical probabilities only "
                "(zero output tokens; no free-text rationale).",
            ]
        )
        return "\n".join(lines)

    def _validate_and_build_inputs(
        self,
        request: VisionInspectionRequest,
    ) -> tuple[
        list[dict[str, Any]],
        dict[str, dict[str, Any]],
        dict[str, tuple[InspectionCriterionRequest, str]],
    ]:
        if len(request.images) > MAX_GEMINI_IMAGES:
            raise VisionInvalidRequestError(
                f"Gemini Decision accepts at most {MAX_GEMINI_IMAGES} images per request "
                f"(received {len(request.images)}).",
                provider_id=self.provider_id,
            )
        if len(request.criteria) > MAX_GEMINI_QUESTIONS:
            raise VisionInvalidRequestError(
                f"Gemini Decision accepts at most {MAX_GEMINI_QUESTIONS} criteria per request "
                f"(received {len(request.criteria)}).",
                provider_id=self.provider_id,
            )

        input_blocks: list[dict[str, Any]] = [
            {"type": "text", "text": self._build_context_text(request)}
        ]

        for idx, image in enumerate(request.images, start=1):
            allowed_formats = _SUPPORTED_MIME_TO_PIL_FORMATS.get(image.content_type)
            if allowed_formats is None:
                raise VisionInvalidRequestError(
                    f"Unsupported image media type for image #{idx}.",
                    provider_id=self.provider_id,
                )
            if len(image.image_bytes) > MAX_GEMINI_IMAGE_BYTES:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_GEMINI_IMAGE_BYTES} byte limit.",
                    provider_id=self.provider_id,
                )

            try:
                with Image.open(BytesIO(image.image_bytes)) as pil_img:
                    fmt = (pil_img.format or "").upper()
                    width, height = pil_img.size
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise VisionInvalidRequestError(
                    f"Image #{idx} is not a readable supported image.",
                    provider_id=self.provider_id,
                ) from exc

            if fmt not in allowed_formats:
                raise VisionInvalidRequestError(
                    f"Image #{idx} container format does not match declared MIME type.",
                    provider_id=self.provider_id,
                )
            if width <= 0 or height <= 0 or (width * height) > MAX_GEMINI_IMAGE_PIXELS:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_GEMINI_IMAGE_PIXELS} pixel limit.",
                    provider_id=self.provider_id,
                )

            encoded = base64.b64encode(image.image_bytes).decode("ascii")
            input_blocks.append(
                {
                    "type": "image",
                    "data": encoded,
                    "mime_type": image.content_type.value,
                }
            )

        questions: dict[str, dict[str, Any]] = {}
        question_map: dict[str, tuple[InspectionCriterionRequest, str]] = {}
        seen_criteria: set[str] = set()

        for idx, criterion in enumerate(request.criteria, start=1):
            if criterion.criterion_id in seen_criteria:
                raise VisionInvalidRequestError(
                    f"Duplicate criterion_id '{criterion.criterion_id}' in request.",
                    provider_id=self.provider_id,
                )
            seen_criteria.add(criterion.criterion_id)

            outcomes = criterion.allowed_outcomes
            if any(outcome not in _ALLOWED_VISUAL_OUTCOMES for outcome in outcomes):
                raise VisionInvalidRequestError(
                    f"Criterion '{criterion.criterion_id}' includes a non-visual outcome.",
                    provider_id=self.provider_id,
                )

            qkey = f"criterion_{idx:03d}"
            if not _QUESTION_KEY_RE.match(qkey):  # pragma: no cover - defensive format guard
                raise VisionInvalidRequestError(
                    f"Generated Gemini question key '{qkey}' is invalid.",
                    provider_id=self.provider_id,
                )

            guidance_suffix = (
                f" Visual guidance: {criterion.inspection_guidance}"
                if criterion.inspection_guidance
                else ""
            )

            is_binary_noul = self._use_noul_for_binary and set(outcomes) == {
                VisualAssessmentOutcome.VISIBLY_SATISFIED,
                VisualAssessmentOutcome.VISIBLE_ISSUE,
            }
            if is_binary_noul:
                questions[qkey] = {
                    "type": "noul",
                    "instructions": (
                        f"Based strictly on visible evidence in the image(s), does the work "
                        f"visibly satisfy '{criterion.name}' ({criterion.criterion_id})? "
                        f"{criterion.description}{guidance_suffix} "
                        "Focus only on what is visibly observable and relevant to this criterion. "
                        "Do not claim measured compaction, material strength, thickness, depth, "
                        "or non-visual engineering compliance. Do not invent defects when visual "
                        "evidence is unclear."
                    ),
                    "criteria": {
                        "true_description": _OUTCOME_CRITERIA_DESCRIPTIONS[
                            VisualAssessmentOutcome.VISIBLY_SATISFIED
                        ],
                        "false_description": _OUTCOME_CRITERIA_DESCRIPTIONS[
                            VisualAssessmentOutcome.VISIBLE_ISSUE
                        ],
                    },
                }
                question_map[qkey] = (criterion, "noul")
                continue

            if len(outcomes) < 2:
                raise VisionInvalidRequestError(
                    f"Criterion '{criterion.criterion_id}' must permit at least 2 visual "
                    "outcomes for Gemini choice evaluation.",
                    provider_id=self.provider_id,
                )

            questions[qkey] = {
                "type": "choice",
                "instructions": (
                    f"Assess visual criterion '{criterion.name}' ({criterion.criterion_id}) "
                    f"from visible photographic evidence only: {criterion.description}"
                    f"{guidance_suffix} "
                    "Evaluate strictly what is visibly observable, where it appears in frame, "
                    "and why it matters to this visual criterion. Distinguish visible evidence "
                    "from engineering properties photographs cannot establish: never claim "
                    "measured compaction, material strength, layer thickness, exact depth, mix "
                    "grade, or engineering compliance. If the visual evidence is ambiguous or "
                    "unreliable, choose INCONCLUSIVE; if occluded, backfilled, blurry, or out "
                    "of frame, choose INSUFFICIENT_EVIDENCE rather than inventing a defect."
                ),
                "criteria": {
                    outcome.value: _OUTCOME_CRITERIA_DESCRIPTIONS[outcome]
                    for outcome in outcomes
                },
            }
            question_map[qkey] = (criterion, "choice")

        return input_blocks, questions, question_map

    def _compute_backoff_delay(
        self,
        *,
        attempt: int,
        retry_after_seconds: float | None = None,
    ) -> float:
        base_delay = min(self._max_backoff_seconds, self._initial_backoff_seconds * (2**attempt))
        jitter = max(0.0, min(1.0, float(self._jitter_fn())))
        delay = min(self._max_backoff_seconds, base_delay * jitter)
        if retry_after_seconds is not None:
            delay = min(self._max_retry_after_seconds, max(delay, max(0.0, retry_after_seconds)))
        return delay

    def _map_sdk_exception(self, exc: Exception) -> VisionProviderError:
        status_code = _extract_sdk_status_code(exc)

        # Distinguish connect-stage timeout/failure from already-sent read timeouts.
        cause = getattr(exc, "__cause__", None)
        if isinstance(exc, _CONNECT_TIMEOUT_EXCEPTIONS) or isinstance(
            cause, _CONNECT_TIMEOUT_EXCEPTIONS
        ):
            return VisionTimeoutError(
                "Timed out connecting to Google Gemini Decisions API.",
                provider_id=self.provider_id,
                retryable=True,
                status_code=status_code,
            )

        if isinstance(exc, _TIMEOUT_EXCEPTIONS) or isinstance(cause, _TIMEOUT_EXCEPTIONS):
            return VisionTimeoutError(
                "Timed out waiting for Google Gemini Decisions inference response.",
                provider_id=self.provider_id,
                retryable=False,
                status_code=status_code,
            )

        if isinstance(exc, _RESPONSE_VALIDATION_EXCEPTIONS):
            return VisionInvalidResponseError(
                "Google Gemini Decisions returned a malformed response payload.",
                provider_id=self.provider_id,
                status_code=status_code,
            )

        if isinstance(exc, _CONNECT_EXCEPTIONS) or isinstance(cause, _CONNECT_EXCEPTIONS):
            return VisionProviderUnavailableError(
                "Failed to connect to Google Gemini Decisions API.",
                provider_id=self.provider_id,
                retryable=True,
                status_code=status_code,
            )

        if _is_sdk_status_error(exc):
            raw_msg = getattr(exc, "message", None) or str(exc)
            safe_msg = _sanitize_gemini_error_text(str(raw_msg))
            if status_code == 401:
                return VisionAuthenticationError(
                    f"Google Gemini authentication failed: {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=401,
                )
            if status_code == 403:
                return VisionPermissionError(
                    f"Google Gemini permission denied: {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=403,
                )
            if status_code == 429:
                retry_after_raw = _extract_retry_after_header(exc)
                return VisionRateLimitError(
                    f"Google Gemini rate limit exceeded: {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=429,
                    retry_after_seconds=_parse_retry_after_header(retry_after_raw),
                )
            if status_code == 408:
                return VisionTimeoutError(
                    f"Google Gemini request timed out: {safe_msg}",
                    provider_id=self.provider_id,
                    retryable=False,
                    status_code=408,
                )
            if status_code is not None and 400 <= status_code < 500:
                return VisionInvalidRequestError(
                    f"Google Gemini rejected request (HTTP {status_code}): {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            if status_code is not None and 500 <= status_code < 600:
                # Never duplicate ambiguous upstream 5xx automatically in the adapter.
                return VisionTemporaryUpstreamError(
                    f"Google Gemini temporary upstream failure (HTTP {status_code}): {safe_msg}",
                    provider_id=self.provider_id,
                    retryable=False,
                    status_code=status_code,
                )
            return VisionProviderUnavailableError(
                f"Google Gemini API error: {safe_msg}",
                provider_id=self.provider_id,
                retryable=False,
                status_code=status_code,
            )

        if isinstance(exc, (TypeError, ValueError)):
            safe = _sanitize_gemini_error_text(str(exc))
            return VisionInvalidRequestError(
                f"Invalid Gemini Decisions request input: {safe}",
                provider_id=self.provider_id,
            )

        safe_other = _sanitize_gemini_error_text(str(exc))
        return VisionProviderUnavailableError(
            f"Google Gemini Decisions call failed: {safe_other}",
            provider_id=self.provider_id,
            retryable=False,
            status_code=status_code,
        )

    def _parse_choice_answer(
        self,
        *,
        qkey: str,
        answer: Any,
        criterion_req: InspectionCriterionRequest,
    ) -> CriterionFinding:
        choice_raw = _read_field(answer, "choice")
        if not isinstance(choice_raw, str) or not choice_raw.strip():
            raise VisionInvalidResponseError(
                f"Choice answer for '{qkey}' is missing 'choice' outcome.",
                provider_id=self.provider_id,
            )
        try:
            outcome = VisualAssessmentOutcome(choice_raw.strip())
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qkey}' returned an unknown outcome '{choice_raw}'.",
                provider_id=self.provider_id,
            ) from exc

        if outcome not in criterion_req.allowed_outcomes:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qkey}' returned unpermitted outcome '{outcome.value}'.",
                provider_id=self.provider_id,
            )

        confidence_raw = _read_field(answer, "confidence")
        if confidence_raw is None:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qkey}' is missing 'confidence'.",
                provider_id=self.provider_id,
            )
        confidence = _reject_bool_float(
            confidence_raw, field_name="confidence", provider_id=self.provider_id
        )
        if confidence < 0.0 or confidence > 1.0:
            raise VisionInvalidResponseError(
                f"Confidence for '{qkey}' must be within [0.0, 1.0].",
                provider_id=self.provider_id,
            )

        probs_raw = _read_field(answer, "probabilities")
        if not isinstance(probs_raw, Mapping) or not probs_raw:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qkey}' must provide non-empty 'probabilities'.",
                provider_id=self.provider_id,
            )

        expected_keys = {o.value for o in criterion_req.allowed_outcomes}
        if set(probs_raw.keys()) != expected_keys:
            raise VisionInvalidResponseError(
                f"Probability keys for '{qkey}' do not match requested options.",
                provider_id=self.provider_id,
            )

        parsed_probs: dict[VisualAssessmentOutcome, float] = {}
        total = 0.0
        for k, v in probs_raw.items():
            prob = _reject_bool_float(
                v, field_name=f"probabilities[{k}]", provider_id=self.provider_id
            )
            if prob < 0.0 or prob > 1.0:
                raise VisionInvalidResponseError(
                    f"Probability for '{qkey}.{k}' must be within [0.0, 1.0].",
                    provider_id=self.provider_id,
                )
            parsed_probs[VisualAssessmentOutcome(k)] = prob
            total += prob

        if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
            raise VisionInvalidResponseError(
                f"Probabilities for '{qkey}' do not sum to 1.0 (got {total:.4f}).",
                provider_id=self.provider_id,
            )

        details = extract_structured_finding_details(answer, provider_id=self.provider_id)
        try:
            return CriterionFinding(
                criterion_id=criterion_req.criterion_id,
                criterion_name=criterion_req.name if any(details.values()) else None,
                outcome=outcome,
                confidence=confidence,
                outcome_probabilities=parsed_probs,
                **details,
            )
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Normalized finding invalid for '{qkey}': {exc}",
                provider_id=self.provider_id,
            ) from exc

    def _parse_noul_answer(
        self,
        *,
        qkey: str,
        answer: Any,
        criterion_req: InspectionCriterionRequest,
    ) -> CriterionFinding:
        noul_raw = _read_field(answer, "noul")
        if noul_raw is None:
            raise VisionInvalidResponseError(
                f"Noul answer for '{qkey}' is missing 'noul' probability.",
                provider_id=self.provider_id,
            )
        prob_yes = _reject_bool_float(noul_raw, field_name="noul", provider_id=self.provider_id)
        if prob_yes < 0.0 or prob_yes > 1.0:
            raise VisionInvalidResponseError(
                f"Noul value for '{qkey}' must be within [0.0, 1.0].",
                provider_id=self.provider_id,
            )

        if not {
            VisualAssessmentOutcome.VISIBLY_SATISFIED,
            VisualAssessmentOutcome.VISIBLE_ISSUE,
        }.issubset(set(criterion_req.allowed_outcomes)):
            raise VisionInvalidResponseError(
                f"Noul answer for '{qkey}' cannot map cleanly to permitted criterion outcomes.",
                provider_id=self.provider_id,
            )

        confidence_raw = _read_field(answer, "confidence")
        if confidence_raw is None:
            raise VisionInvalidResponseError(
                f"Noul answer for '{qkey}' is missing 'confidence'.",
                provider_id=self.provider_id,
            )
        confidence = _reject_bool_float(
            confidence_raw, field_name="confidence", provider_id=self.provider_id
        )
        if confidence < 0.0 or confidence > 1.0:
            raise VisionInvalidResponseError(
                f"Confidence for '{qkey}' must be within [0.0, 1.0].",
                provider_id=self.provider_id,
            )

        details = extract_structured_finding_details(answer, provider_id=self.provider_id)
        outcome = (
            VisualAssessmentOutcome.VISIBLY_SATISFIED
            if prob_yes >= 0.5
            else VisualAssessmentOutcome.VISIBLE_ISSUE
        )
        probs = {
            VisualAssessmentOutcome.VISIBLY_SATISFIED: prob_yes,
            VisualAssessmentOutcome.VISIBLE_ISSUE: round(1.0 - prob_yes, 6),
        }
        return CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            criterion_name=criterion_req.name if any(details.values()) else None,
            outcome=outcome,
            confidence=confidence,
            outcome_probabilities=probs,
            **details,
        )

    def _parse_score_answer(
        self,
        *,
        qkey: str,
        answer: Any,
        criterion_req: InspectionCriterionRequest,
        ordered_outcomes: tuple[VisualAssessmentOutcome, ...] | None = None,
    ) -> CriterionFinding:
        """Validate a ScoreAnswer payload when explicitly mapping ordered criteria."""
        score_raw = _read_field(answer, "score")
        if score_raw is None:
            raise VisionInvalidResponseError(
                f"Score answer for '{qkey}' is missing 'score'.",
                provider_id=self.provider_id,
            )
        score_val = _reject_bool_float(score_raw, field_name="score", provider_id=self.provider_id)

        confidence_raw = _read_field(answer, "confidence")
        if confidence_raw is None:
            raise VisionInvalidResponseError(
                f"Score answer for '{qkey}' is missing 'confidence'.",
                provider_id=self.provider_id,
            )
        confidence = _reject_bool_float(
            confidence_raw, field_name="confidence", provider_id=self.provider_id
        )
        if confidence < 0.0 or confidence > 1.0:
            raise VisionInvalidResponseError(
                f"Confidence for '{qkey}' must be within [0.0, 1.0].",
                provider_id=self.provider_id,
            )

        probs_raw = _read_field(answer, "probabilities")
        legend_raw = _read_field(answer, "legend")
        if not isinstance(probs_raw, Mapping) or not probs_raw:
            raise VisionInvalidResponseError(
                f"Score answer for '{qkey}' must include non-empty 'probabilities'.",
                provider_id=self.provider_id,
            )
        if not isinstance(legend_raw, Mapping) or set(legend_raw.keys()) != set(probs_raw.keys()):
            raise VisionInvalidResponseError(
                f"Score answer for '{qkey}' must include 'legend' matching probability keys.",
                provider_id=self.provider_id,
            )

        scale = ordered_outcomes or criterion_req.allowed_outcomes
        expected_indices = {str(i) for i in range(len(scale))}
        if set(probs_raw.keys()) != expected_indices:
            raise VisionInvalidResponseError(
                f"Score probabilities for '{qkey}' do not match expected 0-based rubric indices.",
                provider_id=self.provider_id,
            )
        if score_val < 0.0 or score_val > float(len(scale) - 1):
            raise VisionInvalidResponseError(
                f"Score value for '{qkey}' is outside [0, {len(scale) - 1}].",
                provider_id=self.provider_id,
            )

        total = 0.0
        parsed_probs: dict[VisualAssessmentOutcome, float] = {}
        for idx_str, val in probs_raw.items():
            prob = _reject_bool_float(
                val, field_name=f"probabilities[{idx_str}]", provider_id=self.provider_id
            )
            if prob < 0.0 or prob > 1.0:
                raise VisionInvalidResponseError(
                    f"Score probability '{qkey}.{idx_str}' must be within [0.0, 1.0].",
                    provider_id=self.provider_id,
                )
            parsed_probs[scale[int(idx_str)]] = prob
            total += prob

        if abs(total - 1.0) > PROBABILITY_SUM_TOLERANCE:
            raise VisionInvalidResponseError(
                f"Score probabilities for '{qkey}' do not sum to 1.0 (got {total:.4f}).",
                provider_id=self.provider_id,
            )

        details = extract_structured_finding_details(answer, provider_id=self.provider_id)
        nearest_idx = min(len(scale) - 1, max(0, round(score_val)))
        return CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            criterion_name=criterion_req.name if any(details.values()) else None,
            outcome=scale[nearest_idx],
            confidence=confidence,
            outcome_probabilities=parsed_probs,
            **details,
        )

    def _parse_usage(self, usage_raw: Any) -> ProviderUsageMetadata | None:
        if usage_raw is None:
            return None
        if (
            not isinstance(usage_raw, Mapping)
            and not hasattr(usage_raw, "total_input_tokens")
            and not hasattr(usage_raw, "total_tokens")
        ):
            raise VisionInvalidResponseError(
                "Gemini response 'usage' field has an unexpected structure.",
                provider_id=self.provider_id,
            )

        def _opt_non_neg_int(val: Any) -> int | None:
            if val is None:
                return None
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise VisionInvalidResponseError(
                    "Gemini usage token counts must be non-negative integers.",
                    provider_id=self.provider_id,
                )
            return val

        input_tokens = _opt_non_neg_int(
            _read_field(usage_raw, "total_input_tokens")
            if _read_field(usage_raw, "total_input_tokens") is not None
            else _read_field(usage_raw, "input_tokens")
        )
        output_tokens = _opt_non_neg_int(
            _read_field(usage_raw, "total_output_tokens")
            if _read_field(usage_raw, "total_output_tokens") is not None
            else _read_field(usage_raw, "output_tokens")
        )
        total_tokens = _opt_non_neg_int(_read_field(usage_raw, "total_tokens"))
        if total_tokens is None and input_tokens is not None and output_tokens is not None:
            total_tokens = input_tokens + output_tokens
        cached_tokens = _opt_non_neg_int(_read_field(usage_raw, "total_cached_tokens"))

        if input_tokens is None and output_tokens is None and total_tokens is None:
            return None

        extra: dict[str, int | float | str] | None = (
            {"cached_tokens": cached_tokens} if cached_tokens is not None else None
        )
        return ProviderUsageMetadata(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            extra_metrics=extra,
        )

    def _parse_response(
        self,
        response: Any,
        *,
        request: VisionInspectionRequest,
        question_map: dict[str, tuple[InspectionCriterionRequest, str]],
        latency_ms: int,
    ) -> VisionInspectionResult:
        if response is None:
            raise VisionInvalidResponseError(
                "Google Gemini Decisions returned an empty response.",
                provider_id=self.provider_id,
            )

        prompt_feedback = _read_field(response, "prompt_feedback")
        if prompt_feedback is not None:
            block_reason = _read_field(prompt_feedback, "block_reason")
            if block_reason is not None and str(block_reason).strip():
                safe_reason = _sanitize_gemini_error_text(str(block_reason))
                raise VisionInvalidRequestError(
                    f"Google Gemini Decisions blocked request input (reason={safe_reason}).",
                    provider_id=self.provider_id,
                )

        answers = _read_field(response, "answers")
        if not isinstance(answers, Mapping) or not answers:
            raise VisionInvalidResponseError(
                "Google Gemini Decisions response is missing 'answers' mapping.",
                provider_id=self.provider_id,
            )

        expected_qkeys = set(question_map.keys())
        actual_qkeys = set(answers.keys())
        if actual_qkeys != expected_qkeys:
            missing = sorted(expected_qkeys - actual_qkeys)
            unexpected = sorted(actual_qkeys - expected_qkeys)
            raise VisionInvalidResponseError(
                f"Gemini Decisions answers mismatch expected questions "
                f"(missing={len(missing)}, unexpected={len(unexpected)}).",
                provider_id=self.provider_id,
            )

        findings: list[CriterionFinding] = []
        seen_criterion_ids: set[str] = set()
        for qkey, (criterion_req, expected_qtype) in question_map.items():
            if criterion_req.criterion_id in seen_criterion_ids:
                raise VisionInvalidResponseError(
                    f"Duplicate criterion mapping for '{criterion_req.criterion_id}'.",
                    provider_id=self.provider_id,
                )
            seen_criterion_ids.add(criterion_req.criterion_id)

            answer_raw = answers.get(qkey)
            if answer_raw is None or (
                not isinstance(answer_raw, Mapping) and not hasattr(answer_raw, "type")
            ):
                raise VisionInvalidResponseError(
                    f"Answer for question '{qkey}' is missing or invalid.",
                    provider_id=self.provider_id,
                )

            if _read_field(answer_raw, "is_unknown") is True:
                raise VisionInvalidResponseError(
                    f"Answer for question '{qkey}' returned unrecognized answer variant.",
                    provider_id=self.provider_id,
                )

            answer_type = _read_field(answer_raw, "type")
            if answer_type != expected_qtype:
                raise VisionInvalidResponseError(
                    f"Answer type mismatch for question '{qkey}' "
                    f"(expected '{expected_qtype}', got {answer_type!r}).",
                    provider_id=self.provider_id,
                )

            if expected_qtype == "choice":
                finding = self._parse_choice_answer(
                    qkey=qkey,
                    answer=answer_raw,
                    criterion_req=criterion_req,
                )
            elif expected_qtype == "noul":
                finding = self._parse_noul_answer(
                    qkey=qkey,
                    answer=answer_raw,
                    criterion_req=criterion_req,
                )
            elif expected_qtype == "score":
                finding = self._parse_score_answer(
                    qkey=qkey,
                    answer=answer_raw,
                    criterion_req=criterion_req,
                )
            else:  # pragma: no cover - defensive guard
                raise VisionInvalidResponseError(
                    f"Unsupported expected question type '{expected_qtype}'.",
                    provider_id=self.provider_id,
                )
            findings.append(finding)

        usage_meta = self._parse_usage(_read_field(response, "usage"))

        try:
            inspection_result = VisionInspectionResult(
                correlation_id=request.correlation_id,
                findings=tuple(findings),
                provider_id=self.provider_id,
                model_id=self._model_id,
                model_version=None,
                latency_ms=latency_ms,
                usage=usage_meta,
            )
            inspection_result.validate_against_request(request)
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Normalized Gemini result failed contract validation: {exc}",
                provider_id=self.provider_id,
            ) from exc

        return inspection_result

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        """Evaluate normalized visual criteria using Gemini Decision 2 (Decisions API)."""
        client = self._require_ready_client()
        input_blocks, questions, question_map = self._validate_and_build_inputs(request)

        decisions_resource = getattr(getattr(client, "aio", None), "decisions", None)
        if decisions_resource is None or not hasattr(decisions_resource, "create"):
            raise VisionProviderUnavailableError(
                "Gemini SDK client does not expose async 'aio.decisions.create'.",
                provider_id=self.provider_id,
                retryable=False,
            )

        async with self._semaphore:
            eval_start = time.monotonic()
            for attempt in range(self._max_retries + 1):
                try:
                    response = await decisions_resource.create(
                        model=self._model_id,
                        input=input_blocks,
                        questions=questions,
                        timeout=self._read_timeout_seconds,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    mapped_err = self._map_sdk_exception(exc)
                    if isinstance(mapped_err, VisionRateLimitError):
                        if (
                            mapped_err.retry_after_seconds is not None
                            and mapped_err.retry_after_seconds > self._max_retry_after_seconds
                        ):
                            raise mapped_err from exc
                        if attempt < self._max_retries:
                            delay = self._compute_backoff_delay(
                                attempt=attempt,
                                retry_after_seconds=mapped_err.retry_after_seconds,
                            )
                            logger.warning(
                                "Google Gemini Decisions rate limited (HTTP 429); retrying "
                                "correlation_id=%s attempt=%d delay_s=%.3f",
                                request.correlation_id,
                                attempt + 1,
                                delay,
                            )
                            await self._sleep_fn(delay)
                            continue
                    elif (
                        isinstance(mapped_err, (VisionTimeoutError, VisionProviderUnavailableError))
                        and mapped_err.retryable
                        and attempt < self._max_retries
                    ):
                        delay = self._compute_backoff_delay(attempt=attempt)
                        logger.warning(
                            "Google Gemini Decisions transient connect issue; retrying "
                            "correlation_id=%s attempt=%d delay_s=%.3f",
                            request.correlation_id,
                            attempt + 1,
                            delay,
                        )
                        await self._sleep_fn(delay)
                        continue
                    raise mapped_err from exc

                latency_ms = max(0, int((time.monotonic() - eval_start) * 1000))
                result = self._parse_response(
                    response,
                    request=request,
                    question_map=question_map,
                    latency_ms=latency_ms,
                )
                logger.info(
                    "Google Gemini Decisions evaluation completed "
                    "correlation_id=%s model=%s latency_ms=%d findings=%d",
                    request.correlation_id,
                    self._model_id,
                    latency_ms,
                    len(result.findings),
                )
                return result

        raise VisionProviderUnavailableError(
            "Google Gemini Decisions evaluation exhausted retry attempts.",
            provider_id=self.provider_id,
        )
