"""Google Gemini multimodal generative vision adapter producing grounded explanations.

Implements the provider-independent :class:`ExplanationProvider` protocol using the
existing ``google-genai`` SDK (``client.aio.models.generate_content``) with strict
JSON schema outputs. Strictly separate from Decision classifiers (Chain A):

- Receives private validated evidence image bytes directly via ``Part.from_bytes``
  (never public SeaweedFS URLs).
- Batches applicable criteria for one submission photo into a single request to
  conserve model quota.
- Treats the classifier outcome solely as an unverified hypothesis to evaluate
  independently; explicitly reports ``CONTRADICTS_CLASSIFICATION`` or
  ``UNABLE_TO_VERIFY`` when visible evidence disagrees or is insufficient.
- Never invents defects and never claims non-visual engineering compliance.
"""
from __future__ import annotations

import json
import logging
import time
from collections.abc import Mapping
from io import BytesIO
from typing import Any

from google.genai import types as genai_types
from PIL import Image, UnidentifiedImageError

from app.ai.domain.vocabulary import EvidenceMediaMimeType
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
    ClassificationConsistency,
    CriterionExplanation,
    ProviderUsageMetadata,
    VisionExplanationRequest,
    VisionExplanationResult,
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
)
from app.ai.providers.gemini_decision import (
    GEMINI_PROVIDER_ID,
    _parse_retry_after_header,
    _sanitize_gemini_error_text,
)
from app.ai.routing.error_classifier import inspect_gemini_error_details

logger = logging.getLogger(__name__)

GEMINI_EXPLANATION_PROMPT_VERSION = "gemini-explanation-prompt-v3"

MAX_EXPLANATION_IMAGES = 4
MAX_EXPLANATION_IMAGE_BYTES = 10 * 1024 * 1024
MAX_EXPLANATION_IMAGE_PIXELS = 40_000_000

_SUPPORTED_MIME_TO_PIL_FORMATS: dict[EvidenceMediaMimeType, tuple[str, ...]] = {
    EvidenceMediaMimeType.JPEG: ("JPEG", "MPO"),
    EvidenceMediaMimeType.PNG: ("PNG",),
}

_EXPLANATION_SYSTEM_INSTRUCTION = (
    "You are an advisory civil-infrastructure visual inspection assistant for InfraPulse. "
    "You inspect ONLY what is visibly observable in the supplied site photograph(s) and "
    "produce a concise, independent AI-generated visual interpretation. "
    "Mandatory grounding rules:\n"
    "1. Describe strictly what appears visible in the photograph(s) and where in the "
    "frame it appears when identifiable, using tentative observational language (e.g. "
    "'appears to show'). Cite the exact opaque evidence_refs provided. Never state "
    "interpretations as verified site facts.\n"
    "2. Avoid visual overinterpretation:\n"
    "   - Do NOT describe a damaged, cracked, or potholed asphalt road as 'unpaved'.\n"
    "   - Do NOT infer sub-base condition, structural integrity, or soil support from "
    "surface appearance alone.\n"
    "   - Do NOT assume a safety feature (e.g. cones, barriers, warning tape, signage) is "
    "absent merely because it lies outside the visible frame. Distinguish strictly between "
    "'not visible in frame', 'appears missing', and 'confirmed absent' (never claim "
    "'confirmed absent' from a photo alone).\n"
    "   - State explicitly when lighting, framing, angle, or occlusion prevents a reliable "
    "visual conclusion.\n"
    "3. Treat every supplied unverified_classifier_hypothesis ONLY as an unverified outcome "
    "to evaluate independently. NEVER claim to know why the classifier chose that outcome "
    "and NEVER write 'The classifier returned X because ...'. In reason_flagged, describe "
    "YOUR OWN interpretation of why the visible elements may matter to the criterion.\n"
    "4. Set classification_consistency accurately:\n"
    "   - SUPPORTS_CLASSIFICATION when your visual interpretation is consistent with the "
    "classifier hypothesis (consistency is NOT independent proof or verification).\n"
    "   - CONTRADICTS_CLASSIFICATION when visible evidence appears to disagree with it.\n"
    "   - UNABLE_TO_VERIFY when lighting, framing, occlusion, blur, or angle prevents reliable "
    "visual interpretation.\n"
    "5. Never claim exact dimensions or non-visual engineering properties from a photograph: "
    "do NOT claim measured compaction density (pass or fail), material strength, pavement "
    "thickness, asphalt grade, subsurface depth, pipeline pressure, electrical continuity, "
    "or code compliance.\n"
    "6. Keep every field concise and decision-oriented for a Quality Inspector (preserve "
    "important safety qualifications and uncertainty):\n"
    "   - visual_observation: one sentence, target 15-25 words.\n"
    "   - reason_flagged: one short sentence, target under 20 words.\n"
    "   - suggested_inspection_focus: one actionable sentence, target under 20 words.\n"
    "   - uncertainty_or_limitation: one concise sentence, target under 20 words.\n"
    "7. Recommend what the human Quality Inspector should verify directly on site or via "
    "the original photo. Never issue acceptance, rejection, or approval decisions.\n"
    "8. Respond ONLY with valid JSON matching the required response schema."
)

_EXPLANATION_RESPONSE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["explanations"],
    "additionalProperties": False,
    "properties": {
        "explanations": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": [
                    "criterion_id",
                    "criterion_name",
                    "visual_observation",
                    "reason_flagged",
                    "suggested_inspection_focus",
                    "uncertainty_or_limitation",
                    "evidence_refs",
                    "classification_consistency",
                ],
                "additionalProperties": False,
                "properties": {
                    "criterion_id": {"type": "string"},
                    "criterion_name": {"type": "string"},
                    "visual_observation": {"type": "string"},
                    "reason_flagged": {"type": "string"},
                    "suggested_inspection_focus": {"type": "string"},
                    "uncertainty_or_limitation": {"type": "string"},
                    "evidence_refs": {
                        "type": "array",
                        "minItems": 1,
                        "items": {"type": "string"},
                    },
                    "classification_consistency": {
                        "type": "string",
                        "enum": [
                            "SUPPORTS_CLASSIFICATION",
                            "CONTRADICTS_CLASSIFICATION",
                            "UNABLE_TO_VERIFY",
                        ],
                    },
                },
            },
        }
    },
}


def _sanitized_quota_details_list(exc: BaseException) -> list[dict[str, Any]]:
    """Build a secret-free QuotaFailure/RetryInfo list for downstream routing."""
    info = inspect_gemini_error_details(exc)
    out: list[dict[str, Any]] = []
    if info.quota_id or info.quota_metric or info.quota_value:
        violation: dict[str, Any] = {}
        if info.quota_id:
            violation["quotaId"] = info.quota_id
        if info.quota_metric:
            violation["quotaMetric"] = info.quota_metric
        if info.quota_value is not None:
            violation["quotaValue"] = info.quota_value
        if info.quota_model:
            violation["quotaDimensions"] = {"model": info.quota_model}
        out.append(
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [violation],
            }
        )
    if info.retry_delay_seconds is not None:
        out.append(
            {
                "@type": "type.googleapis.com/google.rpc.RetryInfo",
                "retryDelay": f"{info.retry_delay_seconds}s",
            }
        )
    return out


class GeminiExplanationProvider:
    """Asynchronous multimodal explanation adapter backed by ``google-genai``."""

    def __init__(
        self,
        *,
        client: Any | None,
        model_id: str,
        max_output_tokens: int = 1200,
        thinking_level: str = "LOW",
        temperature: float = 0.1,
    ) -> None:
        cleaned_model = model_id.strip()
        if not cleaned_model:
            raise ValueError("model_id must not be blank.")
        self._client = client
        self._model_id = cleaned_model
        self._max_output_tokens = int(max_output_tokens)
        self._thinking_level = thinking_level.strip().upper() or "LOW"
        self._temperature = float(temperature)

    @property
    def provider_id(self) -> str:
        return GEMINI_PROVIDER_ID

    @property
    def model_id(self) -> str:
        return self._model_id

    @property
    def prompt_version(self) -> str:
        return GEMINI_EXPLANATION_PROMPT_VERSION

    def _require_client(self) -> Any:
        if self._client is None:
            raise VisionProviderUnavailableError(
                "Shared Gemini SDK client is unavailable for explanations.",
                provider_id=self.provider_id,
                retryable=False,
            )
        return self._client

    def _build_contents(self, request: VisionExplanationRequest) -> list[Any]:
        if len(request.images) > MAX_EXPLANATION_IMAGES:
            raise VisionInvalidRequestError(
                f"Explanation request accepts at most {MAX_EXPLANATION_IMAGES} images.",
                provider_id=self.provider_id,
            )

        parts: list[Any] = []
        for idx, image in enumerate(request.images, start=1):
            allowed_formats = _SUPPORTED_MIME_TO_PIL_FORMATS.get(image.content_type)
            if allowed_formats is None:
                raise VisionInvalidRequestError(
                    f"Unsupported image media type for image #{idx}.",
                    provider_id=self.provider_id,
                )
            if len(image.image_bytes) > MAX_EXPLANATION_IMAGE_BYTES:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_EXPLANATION_IMAGE_BYTES} byte limit.",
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
            if width <= 0 or height <= 0 or (width * height) > MAX_EXPLANATION_IMAGE_PIXELS:
                raise VisionInvalidRequestError(
                    f"Image #{idx} exceeds the {MAX_EXPLANATION_IMAGE_PIXELS} pixel limit.",
                    provider_id=self.provider_id,
                )
            parts.append(f"Evidence image reference: {image.image_ref}")
            parts.append(
                genai_types.Part.from_bytes(
                    data=image.image_bytes,
                    mime_type=image.content_type.value,
                )
            )

        criteria_payload = [
            {
                "criterion_id": c.criterion_id,
                "criterion_name": c.name,
                "description": c.description,
                "inspection_guidance": c.inspection_guidance,
                "unverified_classifier_hypothesis": c.classifier_outcome.value,
            }
            for c in request.criteria
        ]
        context_doc = {
            "policy_version": request.policy_version,
            "activity_code": request.activity_code,
            "activity_name": request.activity_name,
            "requirement_code": request.requirement_code,
            "requirement_label": request.requirement_label,
            "requirement_description": request.requirement_description,
            "photo_guidance": request.photo_guidance,
            "allowed_evidence_refs": [img.image_ref for img in request.images],
            "criteria_to_explain": criteria_payload,
            "instruction": (
                "Independently inspect the photograph(s) for each item in criteria_to_explain. "
                "Do not assume unverified_classifier_hypothesis is correct. Cite only values "
                "from allowed_evidence_refs."
            ),
        }
        parts.append(json.dumps(context_doc, ensure_ascii=False))
        return parts

    def _build_config(self) -> genai_types.GenerateContentConfig:
        thinking_enum = getattr(
            genai_types.ThinkingLevel,
            self._thinking_level,
            genai_types.ThinkingLevel.LOW,
        )
        return genai_types.GenerateContentConfig(
            system_instruction=_EXPLANATION_SYSTEM_INSTRUCTION,
            temperature=self._temperature,
            max_output_tokens=self._max_output_tokens,
            response_mime_type="application/json",
            response_json_schema=_EXPLANATION_RESPONSE_JSON_SCHEMA,
            thinking_config=genai_types.ThinkingConfig(thinking_level=thinking_enum),
        )

    def _map_sdk_exception(self, exc: Exception) -> VisionProviderError:
        status_code = _extract_sdk_status_code(exc)
        cause = getattr(exc, "__cause__", None)
        if isinstance(exc, _CONNECT_TIMEOUT_EXCEPTIONS) or isinstance(
            cause, _CONNECT_TIMEOUT_EXCEPTIONS
        ):
            return VisionTimeoutError(
                "Timed out connecting to Gemini explanation model.",
                provider_id=self.provider_id,
                retryable=True,
                status_code=status_code,
            )
        if isinstance(exc, _TIMEOUT_EXCEPTIONS) or isinstance(cause, _TIMEOUT_EXCEPTIONS):
            return VisionTimeoutError(
                "Timed out waiting for Gemini explanation response.",
                provider_id=self.provider_id,
                retryable=False,
                status_code=status_code,
            )
        if isinstance(exc, _RESPONSE_VALIDATION_EXCEPTIONS):
            return VisionInvalidResponseError(
                "Gemini explanation returned a malformed response payload.",
                provider_id=self.provider_id,
                status_code=status_code,
            )
        if isinstance(exc, _CONNECT_EXCEPTIONS) or isinstance(cause, _CONNECT_EXCEPTIONS):
            return VisionProviderUnavailableError(
                "Failed to connect to Gemini explanation model.",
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
                retry_header = _parse_retry_after_header(_extract_retry_after_header(exc))
                quota_info = inspect_gemini_error_details(exc)
                err = VisionRateLimitError(
                    f"Google Gemini quota/rate limit exceeded: {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=429,
                    retry_after_seconds=(
                        quota_info.retry_delay_seconds
                        if quota_info.retry_delay_seconds is not None
                        else retry_header
                    ),
                )
                # Preserve secret-free structured RPC details for quota-aware routing.
                err.details = _sanitized_quota_details_list(exc)  # type: ignore[attr-defined]
                return err
            if status_code == 404:
                return VisionInvalidRequestError(
                    f"Gemini model not found (HTTP 404): {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=404,
                )
            if status_code == 408:
                return VisionTimeoutError(
                    f"Google Gemini explanation timed out: {safe_msg}",
                    provider_id=self.provider_id,
                    retryable=False,
                    status_code=408,
                )
            if status_code is not None and 400 <= status_code < 500:
                return VisionInvalidRequestError(
                    f"Google Gemini rejected explanation request (HTTP {status_code}): {safe_msg}",
                    provider_id=self.provider_id,
                    status_code=status_code,
                )
            if status_code is not None and 500 <= status_code < 600:
                return VisionTemporaryUpstreamError(
                    f"Google Gemini temporary failure (HTTP {status_code}): {safe_msg}",
                    provider_id=self.provider_id,
                    retryable=True,
                    status_code=status_code,
                )

        safe_other = _sanitize_gemini_error_text(str(exc))
        return VisionProviderUnavailableError(
            f"Google Gemini explanation call failed: {safe_other}",
            provider_id=self.provider_id,
            retryable=False,
            status_code=status_code,
        )

    def _parse_usage(self, response: Any) -> ProviderUsageMetadata | None:
        um = getattr(response, "usage_metadata", None)
        if um is None:
            return None

        def _int_or_none(val: Any) -> int | None:
            if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
                return val
            return None

        input_tokens = _int_or_none(getattr(um, "prompt_token_count", None))
        output_tokens = _int_or_none(getattr(um, "candidates_token_count", None))
        total_tokens = _int_or_none(getattr(um, "total_token_count", None))
        if input_tokens is None and output_tokens is None and total_tokens is None:
            return None
        return ProviderUsageMetadata(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

    def _parse_response(
        self,
        response: Any,
        *,
        request: VisionExplanationRequest,
        latency_ms: int,
    ) -> VisionExplanationResult:
        raw_text = getattr(response, "text", None)
        if not isinstance(raw_text, str) or not raw_text.strip():
            raise VisionInvalidResponseError(
                "Gemini explanation returned empty response text.",
                provider_id=self.provider_id,
            )
        try:
            payload = json.loads(raw_text)
        except (ValueError, TypeError) as exc:
            raise VisionInvalidResponseError(
                "Gemini explanation did not return valid JSON.",
                provider_id=self.provider_id,
            ) from exc

        if not isinstance(payload, Mapping) or not isinstance(payload.get("explanations"), list):
            raise VisionInvalidResponseError(
                "Gemini explanation JSON must contain an 'explanations' array.",
                provider_id=self.provider_id,
            )

        items_raw = payload["explanations"]
        if not items_raw:
            raise VisionInvalidResponseError(
                "Gemini explanation JSON returned an empty 'explanations' array.",
                provider_id=self.provider_id,
            )

        parsed_items: list[CriterionExplanation] = []
        for idx, raw_item in enumerate(items_raw):
            if not isinstance(raw_item, Mapping):
                raise VisionInvalidResponseError(
                    f"Explanation item #{idx + 1} must be a JSON object.",
                    provider_id=self.provider_id,
                )
            consistency_raw = raw_item.get("classification_consistency")
            try:
                consistency = ClassificationConsistency(str(consistency_raw).strip())
            except ValueError as exc:
                raise VisionInvalidResponseError(
                    f"Explanation item #{idx + 1} returned invalid classification_consistency.",
                    provider_id=self.provider_id,
                ) from exc
            try:
                parsed_items.append(
                    CriterionExplanation(
                        criterion_id=str(raw_item.get("criterion_id") or ""),
                        criterion_name=str(raw_item.get("criterion_name") or ""),
                        visual_observation=str(raw_item.get("visual_observation") or ""),
                        reason_flagged=str(raw_item.get("reason_flagged") or ""),
                        suggested_inspection_focus=str(
                            raw_item.get("suggested_inspection_focus") or ""
                        ),
                        uncertainty_or_limitation=str(
                            raw_item.get("uncertainty_or_limitation") or ""
                        ),
                        evidence_refs=raw_item.get("evidence_refs"),  # type: ignore[arg-type]
                        classification_consistency=consistency,
                    )
                )
            except ValueError as exc:
                raise VisionInvalidResponseError(
                    f"Explanation item #{idx + 1} failed validation: {exc}",
                    provider_id=self.provider_id,
                ) from exc

        model_ver_raw = getattr(response, "model_version", None)
        model_version = (
            model_ver_raw.strip()[:64]
            if isinstance(model_ver_raw, str) and model_ver_raw.strip()
            else None
        )

        result = VisionExplanationResult(
            correlation_id=request.correlation_id,
            explanations=tuple(parsed_items),
            provider_id=self.provider_id,
            model_id=self._model_id,
            model_version=model_version,
            prompt_version=self.prompt_version,
            latency_ms=latency_ms,
            usage=self._parse_usage(response),
        )
        try:
            result.validate_against_request(request)
        except ValueError as exc:
            raise VisionInvalidResponseError(
                f"Gemini explanation failed contract validation: {exc}",
                provider_id=self.provider_id,
            ) from exc
        return result

    async def explain(self, request: VisionExplanationRequest) -> VisionExplanationResult:
        """Generate structured, photograph-grounded explanations for requested criteria."""
        client = self._require_client()
        contents = self._build_contents(request)
        config = self._build_config()

        models_resource = getattr(getattr(client, "aio", None), "models", None)
        if models_resource is None or not hasattr(models_resource, "generate_content"):
            raise VisionProviderUnavailableError(
                "Gemini SDK client does not expose async 'aio.models.generate_content'.",
                provider_id=self.provider_id,
                retryable=False,
            )

        start = time.monotonic()
        try:
            response = await models_resource.generate_content(
                model=self._model_id,
                contents=contents,
                config=config,
            )
        except Exception as exc:  # noqa: BLE001
            raise self._map_sdk_exception(exc) from exc

        latency_ms = max(0, int((time.monotonic() - start) * 1000))
        result = self._parse_response(response, request=request, latency_ms=latency_ms)
        logger.info(
            "Gemini explanation completed correlation_id=%s model=%s latency_ms=%d items=%d",
            request.correlation_id,
            self._model_id,
            latency_ms,
            len(result.explanations),
        )
        return result
