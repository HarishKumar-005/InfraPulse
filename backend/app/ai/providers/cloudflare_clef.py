"""Cloudflare Workers AI adapter for the ``@cf/cloudflare/clef-flash`` decision model.

Official references:
- https://developers.cloudflare.com/workers-ai/models/clef-flash/
- https://developers.cloudflare.com/workers-ai/concepts/decision-models/
- https://developers.cloudflare.com/api/resources/ai/methods/run/

This adapter strictly implements the provider-independent :class:`VisionProvider`
protocol, sends only sanitized photographic derivatives and catalog-derived visual
criteria, and returns advisory :class:`VisionInspectionResult` records. It never makes
engineering compliance, Quality Inspector acceptance, or payment decisions.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
import random
import re
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from io import BytesIO
from typing import TYPE_CHECKING, Any

import httpx
from PIL import Image, UnidentifiedImageError
from pydantic import SecretStr

from app.ai.domain.vocabulary import EvidenceMediaMimeType, VisualAssessmentOutcome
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

CLOUDFLARE_PROVIDER_ID = "cloudflare_workers_ai"
DEFAULT_CLOUDFLARE_CLEF_MODEL_ID = "@cf/cloudflare/clef-flash"
CLEF_FLASH_REQUEST_MODEL = "clef-flash"
CLEF_2_MODEL_ID = "@cf/cloudflare/clef-2"
CLEF_2_REQUEST_MODEL = "clef-2"
_CLEF_REQUEST_MODELS: dict[str, str] = {
    DEFAULT_CLOUDFLARE_CLEF_MODEL_ID: CLEF_FLASH_REQUEST_MODEL,
    CLEF_2_MODEL_ID: CLEF_2_REQUEST_MODEL,
    "@cf/cloudflare/clef": "clef",
    "@cf/cloudflare/clef-omni": "clef-omni",
}
CLEF_PROMPT_VERSION = "clef-prompt-v3"
DEFAULT_CLOUDFLARE_API_BASE_URL = "https://api.cloudflare.com/client/v4"

# Clef-flash documented limits
MAX_CLEF_IMAGES = 4
MAX_CLEF_IMAGE_BYTES = 4 * 1024 * 1024  # 4 MiB per image
MAX_CLEF_IMAGE_PIXELS = 16_000_000  # 16 megapixels per image
MAX_CLEF_TOTAL_DECODED_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MiB total decoded images
MAX_CLEF_REQUEST_BODY_BYTES = 13 * 1024 * 1024  # 13 MiB total request JSON body
MAX_CLEF_QUESTIONS = 64

_ACCOUNT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_CLEF_QID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")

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


def _extract_safe_cloudflare_error_summary(response: httpx.Response) -> str:
    """Return a short sanitized summary from a Cloudflare error response without raw bodies."""
    try:
        payload = response.json()
    except (ValueError, TypeError):
        return f"Cloudflare Workers AI returned HTTP {response.status_code}."

    if not isinstance(payload, dict):
        return f"Cloudflare Workers AI returned HTTP {response.status_code}."

    errors = payload.get("errors")
    if isinstance(errors, list) and errors:
        first = errors[0]
        if isinstance(first, dict):
            code = first.get("code")
            msg = first.get("message")
            is_int_code = isinstance(code, int) and not isinstance(code, bool)
            code_part = f"code={code}" if is_int_code else ""
            if isinstance(msg, str) and msg.strip():
                safe_msg = sanitize_provider_error_message(msg[:220])
                prefix = f" ({code_part})" if code_part else ""
                return (
                    f"Cloudflare Workers AI error HTTP {response.status_code}{prefix}: {safe_msg}"
                )
            if code_part:
                return f"Cloudflare Workers AI error HTTP {response.status_code} ({code_part})."

    return f"Cloudflare Workers AI returned HTTP {response.status_code}."


def _build_clef_question_id(criterion_id: str, existing: set[str]) -> str:
    """Convert a domain criterion_id to a valid, unique Clef question key (<=100 chars)."""
    candidate = re.sub(r"[^A-Za-z0-9_.-]", "_", criterion_id.strip())
    if not candidate:
        candidate = "criterion"
    if len(candidate) <= 100 and _CLEF_QID_RE.match(candidate) and candidate not in existing:
        return candidate

    digest = hashlib.sha256(criterion_id.encode("utf-8")).hexdigest()[:10]
    base = candidate[:88].rstrip("._-") or "criterion"
    qid = f"{base}_{digest}"
    counter = 1
    while qid in existing:
        suffix = f"_{digest}_{counter}"
        qid = f"{candidate[: 100 - len(suffix)]}{suffix}"
        counter += 1
    return qid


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


class CloudflareClefProvider:
    """Asynchronous Cloudflare Workers AI provider for ``@cf/cloudflare/clef-flash``."""

    def __init__(
        self,
        *,
        http_client: httpx.AsyncClient,
        account_id: str | None,
        api_token: SecretStr | str | None,
        model_id: str = DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
        base_url: str = DEFAULT_CLOUDFLARE_API_BASE_URL,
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
        cleaned_base = base_url.strip().rstrip("/")
        if not cleaned_base:
            raise ValueError("base_url must not be blank.")

        self._http_client = http_client
        self._account_id = account_id.strip() if account_id and account_id.strip() else None
        self._api_token = (
            api_token
            if isinstance(api_token, SecretStr)
            else (SecretStr(api_token.strip()) if api_token and api_token.strip() else None)
        )
        self._model_id = cleaned_model
        self._request_model = _CLEF_REQUEST_MODELS.get(
            cleaned_model, CLEF_FLASH_REQUEST_MODEL
        )
        self._base_url = cleaned_base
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
        http_client: httpx.AsyncClient,
    ) -> CloudflareClefProvider:
        """Build a CloudflareClefProvider using application Settings and shared HTTP client."""
        return cls(
            http_client=http_client,
            account_id=settings.CLOUDFLARE_ACCOUNT_ID,
            api_token=settings.CLOUDFLARE_API_TOKEN,
            model_id=settings.AI_MODEL_ID,
            connect_timeout_seconds=settings.AI_CONNECT_TIMEOUT_SECONDS,
            read_timeout_seconds=settings.AI_READ_TIMEOUT_SECONDS,
            max_concurrency=settings.AI_MAX_CONCURRENCY,
            max_retries=settings.AI_MAX_RETRIES,
        )

    @property
    def provider_id(self) -> str:
        return CLOUDFLARE_PROVIDER_ID

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def prompt_version(self) -> str:
        """Stable version identifier for Clef typed-question mapping & instructions."""
        return CLEF_PROMPT_VERSION

    def __repr__(self) -> str:
        return (
            f"CloudflareClefProvider(provider_id={self.provider_id!r}, "
            f"model_id={self._model_id!r}, max_concurrency={self._max_concurrency}, "
            f"max_retries={self._max_retries}, credentials_configured={self._has_credentials()!r})"
        )

    def __str__(self) -> str:
        return repr(self)

    def _has_credentials(self) -> bool:
        return bool(
            self._account_id
            and _ACCOUNT_ID_RE.match(self._account_id)
            and _extract_secret_value(self._api_token)
        )

    def _require_endpoint_and_token(self) -> tuple[str, str]:
        account_id = self._account_id
        token = _extract_secret_value(self._api_token)
        if not account_id or not _ACCOUNT_ID_RE.match(account_id) or not token:
            raise VisionAuthenticationError(
                "Cloudflare Workers AI credentials are not configured.",
                provider_id=self.provider_id,
            )
        endpoint = f"{self._base_url}/accounts/{account_id}/ai/run/{self._model_id}"
        return endpoint, token

    def _validate_and_build_payload(
        self,
        request: VisionInspectionRequest,
    ) -> tuple[bytes, dict[str, tuple[InspectionCriterionRequest, str]]]:
        """Validate request limits/safety and build serialized JSON payload + question map.

        Returns ``(serialized_body_bytes, {clef_qid: (criterion_req, clef_question_type)})``.
        """
        if len(request.images) > MAX_CLEF_IMAGES:
            raise VisionInvalidRequestError(
                f"Clef-flash accepts at most {MAX_CLEF_IMAGES} images per request "
                f"(received {len(request.images)}).",
                provider_id=self.provider_id,
            )

        if len(request.criteria) > MAX_CLEF_QUESTIONS:
            raise VisionInvalidRequestError(
                f"Clef-flash accepts at most {MAX_CLEF_QUESTIONS} questions per request "
                f"(received {len(request.criteria)}).",
                provider_id=self.provider_id,
            )

        total_decoded_bytes = 0
        encoded_images: list[str] = []
        for idx, image in enumerate(request.images, start=1):
            allowed_formats = _SUPPORTED_MIME_TO_PIL_FORMATS.get(image.content_type)
            if allowed_formats is None:
                raise VisionInvalidRequestError(
                    f"Unsupported image media type for image #{idx}.",
                    provider_id=self.provider_id,
                )

            byte_len = len(image.image_bytes)
            if byte_len > MAX_CLEF_IMAGE_BYTES:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_CLEF_IMAGE_BYTES} byte limit.",
                    provider_id=self.provider_id,
                )
            total_decoded_bytes += byte_len
            if total_decoded_bytes > MAX_CLEF_TOTAL_DECODED_IMAGE_BYTES:
                raise VisionInvalidRequestError(
                    f"Total decoded image size exceeds {MAX_CLEF_TOTAL_DECODED_IMAGE_BYTES} bytes.",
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
            if width <= 0 or height <= 0 or (width * height) > MAX_CLEF_IMAGE_PIXELS:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_CLEF_IMAGE_PIXELS} pixel limit.",
                    provider_id=self.provider_id,
                )

            b64_payload = base64.b64encode(image.image_bytes).decode("ascii")
            encoded_images.append(f"data:{image.content_type.value};base64,{b64_payload}")

        questions: dict[str, dict[str, Any]] = {}
        question_map: dict[str, tuple[InspectionCriterionRequest, str]] = {}
        seen_qids: set[str] = set()

        for criterion in request.criteria:
            outcomes = criterion.allowed_outcomes
            if any(outcome not in _ALLOWED_VISUAL_OUTCOMES for outcome in outcomes):
                raise VisionInvalidRequestError(
                    f"Criterion '{criterion.criterion_id}' includes a non-visual outcome.",
                    provider_id=self.provider_id,
                )

            qid = _build_clef_question_id(criterion.criterion_id, seen_qids)
            seen_qids.add(qid)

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
                questions[qid] = {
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
                }
                question_map[qid] = (criterion, "noul")
                continue

            if len(outcomes) < 2:
                raise VisionInvalidRequestError(
                    f"Criterion '{criterion.criterion_id}' must define at least 2 permitted "
                    "visual outcomes for Clef choice evaluation.",
                    provider_id=self.provider_id,
                )

            questions[qid] = {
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
            question_map[qid] = (criterion, "choice")

        # Only minimal sanitized inspection context enters state. Never include image_ref,
        # DB IDs, storage keys, GPS, PII, contractor names, project details, or credentials.
        state: dict[str, Any] = {
            "work_activity_code": request.activity_code,
            "evidence_requirement_code": request.requirement_code,
            "policy_version": request.policy_version,
            "image_count": len(request.images),
            "inspection_scope_note": (
                "Advisory photographic screening only. Assess ONLY what is visibly observable "
                "in the supplied images. Clearly distinguish visible evidence from engineering "
                "properties photographs cannot establish (compaction density, material strength, "
                "layer thickness, exact depth, mix grade, or electrical continuity). Do not "
                "invent defects when visual evidence is ambiguous or missing. This decision "
                "classifier outputs categorical probabilities only (zero output tokens)."
            ),
        }
        if request.activity_name:
            state["work_activity_name"] = request.activity_name
        if request.requirement_label:
            state["evidence_requirement_label"] = request.requirement_label
        if request.requirement_description:
            state["evidence_requirement_description"] = request.requirement_description
        if request.photo_guidance:
            state["photo_guidance"] = request.photo_guidance

        payload = {
            "model": self._request_model,
            "state": state,
            "images": encoded_images,
            "questions": questions,
        }
        serialized = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(serialized) > MAX_CLEF_REQUEST_BODY_BYTES:
            raise VisionInvalidRequestError(
                f"Serialized request body exceeds {MAX_CLEF_REQUEST_BODY_BYTES} bytes.",
                provider_id=self.provider_id,
            )
        return serialized, question_map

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

    def _map_http_error(self, response: httpx.Response) -> VisionProviderError:
        status = response.status_code
        summary = _extract_safe_cloudflare_error_summary(response)
        if status == 401:
            return VisionAuthenticationError(
                summary, provider_id=self.provider_id, status_code=status
            )
        if status == 403:
            return VisionPermissionError(
                summary, provider_id=self.provider_id, status_code=status
            )
        if status == 429:
            retry_after = _parse_retry_after_header(response.headers.get("Retry-After"))
            return VisionRateLimitError(
                summary,
                provider_id=self.provider_id,
                retry_after_seconds=retry_after,
            )
        if status in (400, 404, 413, 422):
            return VisionInvalidRequestError(
                summary, provider_id=self.provider_id, status_code=status
            )
        if 400 <= status < 500:
            return VisionInvalidRequestError(
                summary, provider_id=self.provider_id, status_code=status
            )
        # Ambiguous 5xx failures may occur after the provider accepted inference/billing;
        # mark retryable=False at this adapter layer so we never blindly duplicate inference.
        return VisionTemporaryUpstreamError(
            summary,
            provider_id=self.provider_id,
            retryable=False,
            status_code=status,
        )

    def _parse_response(
        self,
        response: httpx.Response,
        *,
        request: VisionInspectionRequest,
        question_map: dict[str, tuple[InspectionCriterionRequest, str]],
        latency_ms: int,
    ) -> VisionInspectionResult:
        try:
            body = response.json()
        except (ValueError, TypeError) as exc:
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI returned invalid JSON.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            ) from exc

        if not isinstance(body, dict):
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI response payload must be a JSON object.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        success = body.get("success")
        if not isinstance(success, bool):
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI response is missing boolean 'success'.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )
        if not success:
            summary = _extract_safe_cloudflare_error_summary(response)
            errors = body.get("errors")
            first_code: int | None = None
            if isinstance(errors, list) and errors and isinstance(errors[0], dict):
                raw_code = errors[0].get("code")
                if isinstance(raw_code, int) and not isinstance(raw_code, bool):
                    first_code = raw_code
            if first_code in (10000, 9109):
                raise VisionAuthenticationError(
                    summary, provider_id=self.provider_id, status_code=response.status_code
                )
            raise VisionInvalidResponseError(
                summary,
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        result_obj = body.get("result")
        if not isinstance(result_obj, dict):
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI response is missing 'result' object.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        returned_model = result_obj.get("model")
        if returned_model is not None and (
            not isinstance(returned_model, str)
            or returned_model.strip().lower()
            not in {self._request_model.lower(), self._model_id.lower()}
        ):
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI response reported an unexpected model identifier.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        answers = result_obj.get("answers")
        if not isinstance(answers, dict) or not answers:
            raise VisionInvalidResponseError(
                "Cloudflare Workers AI response is missing 'answers' mapping.",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        expected_qids = set(question_map.keys())
        actual_qids = set(answers.keys())
        if actual_qids != expected_qids:
            missing = sorted(expected_qids - actual_qids)
            unexpected = sorted(actual_qids - expected_qids)
            raise VisionInvalidResponseError(
                f"Clef answers mismatch expected questions "
                f"(missing={len(missing)}, unexpected={len(unexpected)}).",
                provider_id=self.provider_id,
                status_code=response.status_code,
            )

        findings: list[CriterionFinding] = []
        for qid, (criterion_req, expected_qtype) in question_map.items():
            answer_raw = answers.get(qid)
            if not isinstance(answer_raw, dict):
                raise VisionInvalidResponseError(
                    f"Answer for question '{qid}' must be an object.",
                    provider_id=self.provider_id,
                    status_code=response.status_code,
                )

            answer_type = answer_raw.get("type")
            if answer_type is not None and answer_type != expected_qtype:
                raise VisionInvalidResponseError(
                    f"Answer type mismatch for question '{qid}'.",
                    provider_id=self.provider_id,
                    status_code=response.status_code,
                )

            if expected_qtype == "choice":
                finding = self._parse_choice_answer(
                    qid=qid,
                    answer=answer_raw,
                    criterion_req=criterion_req,
                    status_code=response.status_code,
                )
            else:
                finding = self._parse_noul_answer(
                    qid=qid,
                    answer=answer_raw,
                    criterion_req=criterion_req,
                    status_code=response.status_code,
                )
            findings.append(finding)

        usage_meta = self._parse_usage(result_obj.get("usage"), status_code=response.status_code)
        raw_version = result_obj.get("model_version")
        model_version = (
            raw_version.strip()[:64]
            if isinstance(raw_version, str) and raw_version.strip()
            else None
        )

        try:
            inspection_result = VisionInspectionResult(
                correlation_id=request.correlation_id,
                findings=tuple(findings),
                provider_id=self.provider_id,
                model_id=self._model_id,
                model_version=model_version,
                latency_ms=latency_ms,
                usage=usage_meta,
            )
            inspection_result.validate_against_request(request)
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Normalized result failed contract validation: {exc}",
                provider_id=self.provider_id,
                status_code=response.status_code,
            ) from exc

        return inspection_result

    def _parse_choice_answer(
        self,
        *,
        qid: str,
        answer: dict[str, Any],
        criterion_req: InspectionCriterionRequest,
        status_code: int,
    ) -> CriterionFinding:
        choice_field = answer.get("choice")
        selected_field = answer.get("selected")
        if (
            isinstance(choice_field, str)
            and isinstance(selected_field, str)
            and choice_field.strip()
            and selected_field.strip()
            and choice_field.strip() != selected_field.strip()
        ):
            raise VisionInvalidResponseError(
                f"Choice answer for '{qid}' returned conflicting 'choice' and 'selected' values.",
                provider_id=self.provider_id,
                status_code=status_code,
            )
        selected_raw = choice_field if choice_field is not None else selected_field
        if not isinstance(selected_raw, str) or not selected_raw.strip():
            raise VisionInvalidResponseError(
                f"Choice answer for '{qid}' is missing 'choice' outcome.",
                provider_id=self.provider_id,
                status_code=status_code,
            )
        try:
            outcome = VisualAssessmentOutcome(selected_raw.strip())
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qid}' returned an invalid outcome value.",
                provider_id=self.provider_id,
                status_code=status_code,
            ) from exc

        if outcome not in criterion_req.allowed_outcomes:
            raise VisionInvalidResponseError(
                f"Choice answer for '{qid}' returned an unpermitted outcome.",
                provider_id=self.provider_id,
                status_code=status_code,
            )

        confidence: float | None = None
        if answer.get("confidence") is not None:
            confidence = _reject_bool_float(
                answer["confidence"], field_name="confidence", provider_id=self.provider_id
            )
            if confidence < 0.0 or confidence > 1.0:
                raise VisionInvalidResponseError(
                    f"Confidence for '{qid}' must be between 0.0 and 1.0.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )

        probabilities_mapped: dict[VisualAssessmentOutcome, float] | None = None
        if answer.get("probabilities") is not None:
            probs_raw = answer["probabilities"]
            if not isinstance(probs_raw, dict) or not probs_raw:
                raise VisionInvalidResponseError(
                    f"Probabilities for '{qid}' must be a non-empty object.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            expected_keys = {o.value for o in criterion_req.allowed_outcomes}
            if set(probs_raw.keys()) != expected_keys:
                raise VisionInvalidResponseError(
                    f"Probabilities keys for '{qid}' do not match allowed outcomes.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            parsed_probs: dict[VisualAssessmentOutcome, float] = {}
            total = 0.0
            for k, v in probs_raw.items():
                prob = _reject_bool_float(
                    v, field_name=f"probabilities[{k}]", provider_id=self.provider_id
                )
                if prob < 0.0 or prob > 1.0:
                    raise VisionInvalidResponseError(
                        f"Probability for '{qid}.{k}' must be between 0.0 and 1.0.",
                        provider_id=self.provider_id,
                        status_code=status_code,
                    )
                parsed_probs[VisualAssessmentOutcome(k)] = prob
                total += prob
            if abs(total - 1.0) > 0.02:
                raise VisionInvalidResponseError(
                    f"Probabilities for '{qid}' do not sum to 1.0.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            probabilities_mapped = parsed_probs

        details = extract_structured_finding_details(answer, provider_id=self.provider_id)
        try:
            return CriterionFinding(
                criterion_id=criterion_req.criterion_id,
                criterion_name=criterion_req.name if any(details.values()) else None,
                outcome=outcome,
                confidence=confidence,
                outcome_probabilities=probabilities_mapped,
                **details,
            )
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Invalid criterion finding for '{qid}': {exc}",
                provider_id=self.provider_id,
                status_code=status_code,
            ) from exc

    def _parse_noul_answer(
        self,
        *,
        qid: str,
        answer: dict[str, Any],
        criterion_req: InspectionCriterionRequest,
        status_code: int,
    ) -> CriterionFinding:
        if "noul" not in answer:
            raise VisionInvalidResponseError(
                f"Noul answer for '{qid}' is missing 'noul' probability.",
                provider_id=self.provider_id,
                status_code=status_code,
            )
        prob_yes = _reject_bool_float(
            answer["noul"], field_name="noul", provider_id=self.provider_id
        )
        if prob_yes < 0.0 or prob_yes > 1.0:
            raise VisionInvalidResponseError(
                f"Noul value for '{qid}' must be between 0.0 and 1.0.",
                provider_id=self.provider_id,
                status_code=status_code,
            )

        if {
            VisualAssessmentOutcome.VISIBLY_SATISFIED,
            VisualAssessmentOutcome.VISIBLE_ISSUE,
        }.issubset(set(criterion_req.allowed_outcomes)):
            outcome = (
                VisualAssessmentOutcome.VISIBLY_SATISFIED
                if prob_yes >= 0.5
                else VisualAssessmentOutcome.VISIBLE_ISSUE
            )
            outcome_probabilities: dict[VisualAssessmentOutcome, float] | None = {
                VisualAssessmentOutcome.VISIBLY_SATISFIED: prob_yes,
                VisualAssessmentOutcome.VISIBLE_ISSUE: round(1.0 - prob_yes, 6),
            }
        else:
            raise VisionInvalidResponseError(
                f"Noul answer for '{qid}' cannot map cleanly to permitted criterion outcomes.",
                provider_id=self.provider_id,
                status_code=status_code,
            )

        confidence: float | None = None
        if answer.get("confidence") is not None:
            confidence = _reject_bool_float(
                answer["confidence"], field_name="confidence", provider_id=self.provider_id
            )
            if confidence < 0.0 or confidence > 1.0:
                raise VisionInvalidResponseError(
                    f"Confidence for '{qid}' must be between 0.0 and 1.0.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )

        details = extract_structured_finding_details(answer, provider_id=self.provider_id)
        return CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            criterion_name=criterion_req.name if any(details.values()) else None,
            outcome=outcome,
            confidence=confidence,
            outcome_probabilities=outcome_probabilities,
            **details,
        )

    def _parse_usage(
        self, usage_raw: object, *, status_code: int
    ) -> ProviderUsageMetadata | None:
        if usage_raw is None:
            return None
        if not isinstance(usage_raw, dict):
            raise VisionInvalidResponseError(
                "Provider response 'usage' field must be an object.",
                provider_id=self.provider_id,
                status_code=status_code,
            )

        def _opt_non_neg_int(val: object) -> int | None:
            if val is None:
                return None
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise VisionInvalidResponseError(
                    "Provider usage token counts must be non-negative integers.",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            return val

        input_tokens = _opt_non_neg_int(
            usage_raw.get("input_tokens")
            if "input_tokens" in usage_raw
            else usage_raw.get("prompt_tokens")
        )
        output_tokens = _opt_non_neg_int(
            usage_raw.get("output_tokens")
            if "output_tokens" in usage_raw
            else usage_raw.get("completion_tokens")
        )
        total_tokens = _opt_non_neg_int(usage_raw.get("total_tokens"))
        if (
            input_tokens is None
            and output_tokens is None
            and total_tokens is None
        ):
            return None

        return ProviderUsageMetadata(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        """Evaluate normalized visual criteria using Cloudflare Workers AI Clef-flash."""
        endpoint, token = self._require_endpoint_and_token()
        body_bytes, question_map = self._validate_and_build_payload(request)

        timeout = httpx.Timeout(
            connect=self._connect_timeout_seconds,
            read=self._read_timeout_seconds,
            write=self._connect_timeout_seconds,
            pool=self._connect_timeout_seconds,
        )
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        async with self._semaphore:
            eval_start = time.monotonic()
            for attempt in range(self._max_retries + 1):
                try:
                    response = await self._http_client.post(
                        endpoint,
                        headers=headers,
                        content=body_bytes,
                        timeout=timeout,
                    )
                except asyncio.CancelledError:
                    raise
                except httpx.ConnectTimeout as exc:
                    err = VisionTimeoutError(
                        "Timed out establishing connection to Cloudflare Workers AI.",
                        provider_id=self.provider_id,
                        retryable=True,
                    )
                    if attempt < self._max_retries:
                        delay = self._compute_backoff_delay(attempt=attempt)
                        logger.warning(
                            "Cloudflare Workers AI connect timeout; retrying "
                            "correlation_id=%s attempt=%d delay_s=%.3f",
                            request.correlation_id,
                            attempt + 1,
                            delay,
                        )
                        await self._sleep_fn(delay)
                        continue
                    raise err from exc
                except httpx.ReadTimeout as exc:
                    # Request already transmitted; do NOT blindly retry to avoid duplicate calls.
                    raise VisionTimeoutError(
                        "Timed out waiting for Cloudflare Workers AI inference response.",
                        provider_id=self.provider_id,
                        retryable=False,
                    ) from exc
                except (httpx.WriteTimeout, httpx.PoolTimeout) as exc:
                    is_pool = isinstance(exc, httpx.PoolTimeout)
                    timeout_err = VisionTimeoutError(
                        "Timed out acquiring HTTP connection or sending request.",
                        provider_id=self.provider_id,
                        retryable=is_pool,
                    )
                    if is_pool and attempt < self._max_retries:
                        delay = self._compute_backoff_delay(attempt=attempt)
                        await self._sleep_fn(delay)
                        continue
                    raise timeout_err from exc
                except httpx.ConnectError as exc:
                    unavail_err = VisionProviderUnavailableError(
                        "Failed to connect to Cloudflare Workers AI.",
                        provider_id=self.provider_id,
                        retryable=True,
                    )
                    if attempt < self._max_retries:
                        delay = self._compute_backoff_delay(attempt=attempt)
                        logger.warning(
                            "Cloudflare Workers AI connect error; retrying "
                            "correlation_id=%s attempt=%d delay_s=%.3f",
                            request.correlation_id,
                            attempt + 1,
                            delay,
                        )
                        await self._sleep_fn(delay)
                        continue
                    raise unavail_err from exc
                except httpx.HTTPError as exc:
                    raise VisionTemporaryUpstreamError(
                        "HTTP transport error while communicating with Cloudflare Workers AI.",
                        provider_id=self.provider_id,
                        retryable=False,
                    ) from exc

                if response.status_code == 200:
                    latency_ms = max(0, int((time.monotonic() - eval_start) * 1000))
                    result = self._parse_response(
                        response,
                        request=request,
                        question_map=question_map,
                        latency_ms=latency_ms,
                    )
                    logger.info(
                        "Cloudflare Workers AI evaluation completed "
                        "correlation_id=%s model=%s latency_ms=%d findings=%d",
                        request.correlation_id,
                        self._model_id,
                        latency_ms,
                        len(result.findings),
                    )
                    return result

                mapped_err = self._map_http_error(response)
                if isinstance(mapped_err, VisionRateLimitError):
                    if (
                        mapped_err.retry_after_seconds is not None
                        and mapped_err.retry_after_seconds > self._max_retry_after_seconds
                    ):
                        raise mapped_err
                    if attempt < self._max_retries:
                        delay = self._compute_backoff_delay(
                            attempt=attempt,
                            retry_after_seconds=mapped_err.retry_after_seconds,
                        )
                        logger.warning(
                            "Cloudflare Workers AI rate limited (HTTP 429); retrying "
                            "correlation_id=%s attempt=%d delay_s=%.3f",
                            request.correlation_id,
                            attempt + 1,
                            delay,
                        )
                        await self._sleep_fn(delay)
                        continue
                raise mapped_err

        raise VisionProviderUnavailableError(
            "Cloudflare Workers AI evaluation exhausted retry attempts.",
            provider_id=self.provider_id,
        )
