"""Provider-independent vision inspection contracts and VisionProvider protocol."""
from __future__ import annotations

import math
import re
import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.domain.criteria import DEFAULT_CRITERION_POLICY_VERSION, InspectionCriterion
from app.ai.domain.vocabulary import (
    EvidenceMediaMimeType,
    VerificationMethod,
    VisualAssessmentOutcome,
)

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_]{1,63}$")
_CRITERION_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{2,127}$")
_IMAGE_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9@._:/-]{1,128}$")


def _reject_bool_and_non_finite(value: object, *, field_name: str) -> object:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number.")
    return value


def _reject_bool_int(value: object, *, field_name: str) -> object:
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean.")
    return value


class ImageInput(BaseModel):
    """Sanitized photographic input passed to a VisionProvider without DB IDs, GPS, or PII.

    Uses an opaque per-request ``image_ref`` (for example, ``"img-1"``) rather than
    database primary keys or object-storage identifiers. Raw ``image_bytes`` are redacted
    from ``repr()`` and ``str()`` output so binary content never leaks into logs or
    exception strings.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    image_ref: str = Field(min_length=1, max_length=64)
    content_type: EvidenceMediaMimeType
    image_bytes: bytes = Field(repr=False)
    sha256: str | None = None

    @field_validator("image_ref")
    @classmethod
    def _validate_image_ref(cls, value: str) -> str:
        stripped = value.strip()
        if not _IMAGE_REF_RE.match(stripped):
            raise ValueError(
                "image_ref must be a short opaque identifier using letters, digits, '-' or '_'."
            )
        try:
            uuid.UUID(stripped)
        except ValueError:
            return stripped
        raise ValueError("image_ref must be an opaque per-request reference, not a UUID.")

    @field_validator("image_bytes")
    @classmethod
    def _validate_non_empty_bytes(cls, value: bytes) -> bytes:
        if not value:
            raise ValueError("image_bytes must not be empty.")
        return value

    @field_validator("sha256")
    @classmethod
    def _validate_sha256(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if not _SHA256_RE.match(normalized):
            raise ValueError("sha256 must be a 64-character hexadecimal digest.")
        return normalized

    @model_validator(mode="after")
    def _validate_magic_signature(self) -> ImageInput:
        if self.content_type == EvidenceMediaMimeType.JPEG and not self.image_bytes.startswith(
            _JPEG_MAGIC
        ):
            raise ValueError("image_bytes do not match JPEG magic signature.")
        if self.content_type == EvidenceMediaMimeType.PNG and not self.image_bytes.startswith(
            _PNG_MAGIC
        ):
            raise ValueError("image_bytes do not match PNG magic signature.")
        return self

    def __repr_args__(self) -> Any:
        for name, value in super().__repr_args__():
            if name != "image_bytes":
                yield (name, value)
        yield ("image_bytes", f"<{len(self.image_bytes)} bytes redacted>")

    def __str__(self) -> str:
        return repr(self)


class InspectionCriterionRequest(BaseModel):
    """Provider-independent visual criterion prompt contract."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    allowed_outcomes: tuple[VisualAssessmentOutcome, ...] = Field(min_length=1)
    inspection_guidance: str | None = Field(default=None, max_length=1000)

    @field_validator("criterion_id")
    @classmethod
    def _validate_criterion_id(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CRITERION_ID_RE.match(normalized):
            raise ValueError("Invalid criterion_id format.")
        return normalized

    @field_validator("name", "description")
    @classmethod
    def _clean_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or "\x00" in stripped:
            raise ValueError("Text field must be non-blank and free of null bytes.")
        return stripped

    @field_validator("inspection_guidance")
    @classmethod
    def _clean_guidance(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("inspection_guidance must not contain null bytes.")
        return stripped if stripped else None

    @field_validator("allowed_outcomes")
    @classmethod
    def _validate_visual_outcomes(
        cls, value: tuple[VisualAssessmentOutcome, ...]
    ) -> tuple[VisualAssessmentOutcome, ...]:
        deduped: list[VisualAssessmentOutcome] = []
        for item in value:
            if item == VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE:
                raise ValueError(
                    "NOT_VISUALLY_VERIFIABLE criteria must not be sent to a vision provider."
                )
            if item not in deduped:
                deduped.append(item)
        if not deduped:
            raise ValueError("allowed_outcomes must contain at least one visual outcome.")
        return tuple(deduped)

    @classmethod
    def from_criterion(cls, criterion: InspectionCriterion) -> InspectionCriterionRequest:
        """Convert a domain VISUAL InspectionCriterion into a provider request item."""
        if criterion.verification_method != VerificationMethod.VISUAL:
            raise ValueError(
                f"Criterion '{criterion.criterion_id}' uses verification method "
                f"'{criterion.verification_method.value}' and cannot be submitted to a "
                "vision provider."
            )
        return cls(
            criterion_id=criterion.criterion_id,
            name=criterion.name,
            description=criterion.description,
            allowed_outcomes=criterion.permitted_outcomes,
            inspection_guidance=criterion.inspection_guidance,
        )


class VisionInspectionRequest(BaseModel):
    """Normalized, privacy-minimized input contract accepted by all VisionProviders."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    correlation_id: uuid.UUID
    activity_code: str = Field(min_length=2, max_length=64)
    requirement_code: str = Field(min_length=2, max_length=64)
    criteria: tuple[InspectionCriterionRequest, ...] = Field(min_length=1)
    images: tuple[ImageInput, ...] = Field(min_length=1)
    policy_version: str = Field(
        default=DEFAULT_CRITERION_POLICY_VERSION,
        min_length=1,
        max_length=64,
    )
    activity_name: str | None = Field(default=None, max_length=150)
    requirement_label: str | None = Field(default=None, max_length=200)
    requirement_description: str | None = Field(default=None, max_length=1000)
    photo_guidance: str | None = Field(default=None, max_length=1000)

    @field_validator("activity_code", "requirement_code")
    @classmethod
    def _validate_codes(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CODE_RE.match(normalized):
            raise ValueError("Invalid activity_code or requirement_code format.")
        return normalized

    @field_validator("policy_version")
    @classmethod
    def _clean_policy_version(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or "\x00" in stripped:
            raise ValueError("policy_version must not be blank.")
        return stripped

    @field_validator(
        "activity_name",
        "requirement_label",
        "requirement_description",
        "photo_guidance",
    )
    @classmethod
    def _clean_optional_context_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("Sanitized context text must not contain null bytes.")
        return stripped if stripped else None

    @model_validator(mode="after")
    def _ensure_unique_criteria_and_image_refs(self) -> VisionInspectionRequest:
        seen_criteria: set[str] = set()
        for item in self.criteria:
            if item.criterion_id in seen_criteria:
                raise ValueError(
                    f"Duplicate criterion_id '{item.criterion_id}' in VisionInspectionRequest."
                )
            seen_criteria.add(item.criterion_id)
        seen_refs: set[str] = set()
        for img in self.images:
            if img.image_ref in seen_refs:
                raise ValueError(
                    f"Duplicate image_ref '{img.image_ref}' in VisionInspectionRequest."
                )
            seen_refs.add(img.image_ref)
        return self


class ClassificationConsistency(StrEnum):
    """Independent alignment assessment between an explanation model and classifier outcome."""

    SUPPORTS_CLASSIFICATION = "SUPPORTS_CLASSIFICATION"
    CONTRADICTS_CLASSIFICATION = "CONTRADICTS_CLASSIFICATION"
    UNABLE_TO_VERIFY = "UNABLE_TO_VERIFY"


class CriterionExplanationStatus(StrEnum):
    """Per-criterion explanation generation outcome (distinct from classification outcome)."""

    COMPLETED = "COMPLETED"
    SKIPPED_SATISFIED = "SKIPPED_SATISFIED"
    UNAVAILABLE = "UNAVAILABLE"
    ALL_MODELS_UNAVAILABLE = "ALL_MODELS_UNAVAILABLE"


class ExplanationRunStatus(StrEnum):
    """Run-level status for the generative vision explanation chain."""

    DISABLED = "DISABLED"
    SKIPPED_NO_APPLICABLE_CRITERIA = "SKIPPED_NO_APPLICABLE_CRITERIA"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    UNAVAILABLE = "UNAVAILABLE"
    ALL_MODELS_UNAVAILABLE = "ALL_MODELS_UNAVAILABLE"


class ModelAttemptRecord(BaseModel):
    """Immutable sanitized audit entry for one model invocation attempt."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_type: Literal["classification", "explanation"]
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    attempt_number: int = Field(ge=1)
    started_at: datetime
    completed_at: datetime
    success: bool
    failure_category: str | None = Field(default=None, max_length=64)
    retry_delay_seconds: float | None = Field(default=None, ge=0.0)
    failover_triggered: bool = False


class AIRoutingMetadata(BaseModel):
    """Run-level classification and explanation model attribution + fallback history."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    classification_provider_id: str | None = Field(default=None, max_length=128)
    classification_model_name: str | None = Field(default=None, max_length=128)
    classification_prompt_version: str | None = Field(default=None, max_length=64)
    classification_attempts: tuple[ModelAttemptRecord, ...] = ()
    explanation_status: ExplanationRunStatus = ExplanationRunStatus.DISABLED
    explanation_provider_id: str | None = Field(default=None, max_length=128)
    explanation_model_name: str | None = Field(default=None, max_length=128)
    explanation_prompt_version: str | None = Field(default=None, max_length=64)
    explanation_latency_ms: int | None = Field(default=None, ge=0)
    explanation_error_code: str | None = Field(default=None, max_length=64)
    explanation_error_message: str | None = Field(default=None, max_length=500)
    explanation_attempts: tuple[ModelAttemptRecord, ...] = ()
    usage_budget_snapshot: dict[str, int] | None = None


class CriterionFinding(BaseModel):
    """Normalized advisory outcome for one requested visual criterion.

    ``confidence`` and ``outcome_probabilities`` reflect provider-reported scores only
    and must never be treated as calibrated probabilities or engineering quality metrics.

    Structured narrative fields (``visual_observation``, ``reason_flagged``,
    ``evidence_refs``, ``suggested_inspection_focus``, ``uncertainty_or_limitation``,
    and ``explanation``) are populated **strictly** when explicitly returned by the
    upstream provider in a structured response. Non-generative decision classifiers
    (for example ``gemini-decision-2`` and ``@cf/cloudflare/clef-flash``) produce zero
    output tokens, so those fields remain ``None`` rather than being fabricated.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    outcome: VisualAssessmentOutcome
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    outcome_probabilities: dict[VisualAssessmentOutcome, float] | None = None
    explanation: str | None = Field(default=None, max_length=2000)
    criterion_name: str | None = Field(default=None, max_length=200)
    visual_observation: str | None = Field(default=None, max_length=1000)
    reason_flagged: str | None = Field(default=None, max_length=1000)
    evidence_refs: tuple[str, ...] | None = None
    suggested_inspection_focus: str | None = Field(default=None, max_length=1000)
    uncertainty_or_limitation: str | None = Field(default=None, max_length=1000)
    classification_consistency: ClassificationConsistency | None = None
    explanation_status: CriterionExplanationStatus | None = None
    explanation_provider_id: str | None = Field(default=None, max_length=128)
    explanation_model_name: str | None = Field(default=None, max_length=128)
    explanation_prompt_version: str | None = Field(default=None, max_length=64)
    explanation_error_code: str | None = Field(default=None, max_length=64)

    @field_validator("criterion_id")
    @classmethod
    def _validate_criterion_id(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CRITERION_ID_RE.match(normalized):
            raise ValueError("Invalid criterion_id format.")
        return normalized

    @field_validator("confidence", mode="before")
    @classmethod
    def _validate_confidence(cls, value: object) -> object:
        if value is None:
            return None
        return _reject_bool_and_non_finite(value, field_name="confidence")

    @field_validator("outcome_probabilities", mode="before")
    @classmethod
    def _validate_prob_map_values(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, dict) or not value:
            raise ValueError("outcome_probabilities must be a non-empty mapping when provided.")
        for k, v in value.items():
            _reject_bool_and_non_finite(v, field_name=f"outcome_probabilities[{k!r}]")
        return value

    @field_validator("outcome_probabilities")
    @classmethod
    def _validate_prob_distribution(
        cls, value: dict[VisualAssessmentOutcome, float] | None
    ) -> dict[VisualAssessmentOutcome, float] | None:
        if value is None:
            return None
        total = 0.0
        for outcome_key, prob in value.items():
            if not math.isfinite(prob) or prob < 0.0 or prob > 1.0:
                raise ValueError(
                    f"Probability for '{outcome_key.value}' must be finite and between 0.0 and 1.0."
                )
            total += prob
        if abs(total - 1.0) > 0.02:
            raise ValueError(
                f"outcome_probabilities must sum to approximately 1.0 (got {total:.4f})."
            )
        return dict(value)

    @field_validator(
        "explanation",
        "criterion_name",
        "visual_observation",
        "reason_flagged",
        "suggested_inspection_focus",
        "uncertainty_or_limitation",
    )
    @classmethod
    def _clean_optional_narrative(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("Narrative field must not contain null bytes.")
        return stripped if stripped else None

    @field_validator("evidence_refs", mode="before")
    @classmethod
    def _validate_evidence_refs(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)):
            raise ValueError("evidence_refs must be a list of opaque image references.")
        if len(value) > 16:
            raise ValueError("evidence_refs may contain at most 16 references.")
        deduped: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("Each evidence_refs entry must be a string.")
            stripped = item.strip()
            if not _IMAGE_REF_RE.match(stripped):
                raise ValueError(
                    "Each evidence_refs entry must be a short opaque image reference."
                )
            try:
                uuid.UUID(stripped)
            except ValueError:
                pass
            else:
                raise ValueError(
                    "evidence_refs entries must be opaque per-request references, not UUIDs."
                )
            if stripped not in deduped:
                deduped.append(stripped)
        return tuple(deduped) if deduped else None


def extract_structured_finding_details(
    answer: Any,
    *,
    provider_id: str,
    max_text_len: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Read optional structured explanation fields from a provider answer without fabrication.

    Never parses free-form prose blobs and never invents values from enum names or
    criteria. Rejects malformed field types fail-closed via :class:`VisionInvalidResponseError`.
    """
    from collections.abc import Mapping

    from app.ai.providers.errors import VisionInvalidResponseError

    limits = max_text_len or {
        "explanation": 2000,
        "visual_observation": 1000,
        "reason_flagged": 1000,
        "suggested_inspection_focus": 1000,
        "uncertainty_or_limitation": 1000,
    }

    def _read(name: str) -> Any:
        if isinstance(answer, Mapping):
            return answer.get(name)
        return getattr(answer, name, None)

    extracted: dict[str, Any] = {}
    for field_name, limit in limits.items():
        raw = _read(field_name)
        if raw is None:
            extracted[field_name] = None
            continue
        if not isinstance(raw, str):
            raise VisionInvalidResponseError(
                f"Provider response field '{field_name}' must be a string when present.",
                provider_id=provider_id,
            )
        cleaned = raw.strip()
        if "\x00" in cleaned:
            raise VisionInvalidResponseError(
                f"Provider response field '{field_name}' must not contain null bytes.",
                provider_id=provider_id,
            )
        if len(cleaned) > limit:
            raise VisionInvalidResponseError(
                f"Provider response field '{field_name}' exceeds maximum length ({limit}).",
                provider_id=provider_id,
            )
        extracted[field_name] = cleaned if cleaned else None

    raw_refs = _read("evidence_refs")
    if raw_refs is None:
        extracted["evidence_refs"] = None
    elif isinstance(raw_refs, (str, bytes)) or not isinstance(raw_refs, (list, tuple)):
        raise VisionInvalidResponseError(
            "Provider response field 'evidence_refs' must be a list of strings when present.",
            provider_id=provider_id,
        )
    elif len(raw_refs) > 16:
        raise VisionInvalidResponseError(
            "Provider response field 'evidence_refs' exceeds maximum item count (16).",
            provider_id=provider_id,
        )
    else:
        refs: list[str] = []
        for entry in raw_refs:
            if not isinstance(entry, str):
                raise VisionInvalidResponseError(
                    "Each 'evidence_refs' entry must be a string.",
                    provider_id=provider_id,
                )
            stripped = entry.strip()
            if not _IMAGE_REF_RE.match(stripped):
                raise VisionInvalidResponseError(
                    "Each 'evidence_refs' entry must be a valid opaque image reference.",
                    provider_id=provider_id,
                )
            try:
                uuid.UUID(stripped)
            except ValueError:
                pass
            else:
                raise VisionInvalidResponseError(
                    "Provider 'evidence_refs' must not contain UUIDs.",
                    provider_id=provider_id,
                )
            if stripped not in refs:
                refs.append(stripped)
        extracted["evidence_refs"] = tuple(refs) if refs else None

    return extracted


class ProviderUsageMetadata(BaseModel):
    """Normalized token/cost/telemetry summary without raw provider payloads."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    estimated_cost_usd: float | None = Field(default=None, ge=0.0)
    extra_metrics: dict[str, int | float | str] | None = None

    @field_validator("input_tokens", "output_tokens", "total_tokens", mode="before")
    @classmethod
    def _reject_bool_tokens(cls, value: object) -> object:
        if value is None:
            return None
        return _reject_bool_int(value, field_name="token_count")

    @field_validator("estimated_cost_usd", mode="before")
    @classmethod
    def _reject_bad_cost(cls, value: object) -> object:
        if value is None:
            return None
        return _reject_bool_and_non_finite(value, field_name="estimated_cost_usd")

    @field_validator("extra_metrics", mode="before")
    @classmethod
    def _validate_extra_metrics(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise ValueError("extra_metrics must be a flat scalar dictionary.")
        for k, v in value.items():
            if not isinstance(k, str) or not k.strip() or len(k) > 64:
                raise ValueError("extra_metrics keys must be 1-64 character strings.")
            if isinstance(v, bool) or not isinstance(v, (int, float, str)):
                raise ValueError("extra_metrics values must be int, float, or str (not bool).")
            if isinstance(v, float) and not math.isfinite(v):
                raise ValueError("extra_metrics float values must be finite.")
        return value


class VisionInspectionResult(BaseModel):
    """Provider-independent normalized inspection output returned by VisionProviders."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    correlation_id: uuid.UUID
    findings: tuple[CriterionFinding, ...] = Field(min_length=1)
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    model_version: str | None = Field(default=None, max_length=64)
    latency_ms: int | None = Field(default=None, ge=0)
    usage: ProviderUsageMetadata | None = None

    @field_validator("provider_id", "model_id")
    @classmethod
    def _validate_identifiers(cls, value: str) -> str:
        stripped = value.strip()
        if not _IDENTIFIER_RE.match(stripped):
            raise ValueError("Invalid provider_id or model_id format.")
        return stripped

    @field_validator("model_version")
    @classmethod
    def _clean_model_version(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("model_version must not contain null bytes.")
        return stripped if stripped else None

    @field_validator("latency_ms", mode="before")
    @classmethod
    def _reject_bool_latency(cls, value: object) -> object:
        if value is None:
            return None
        return _reject_bool_int(value, field_name="latency_ms")

    @model_validator(mode="after")
    def _ensure_unique_findings(self) -> VisionInspectionResult:
        seen: set[str] = set()
        for finding in self.findings:
            if finding.criterion_id in seen:
                raise ValueError(
                    f"Duplicate finding for criterion_id '{finding.criterion_id}'."
                )
            seen.add(finding.criterion_id)
        return self

    def validate_against_request(self, request: VisionInspectionRequest) -> None:
        """Verify correlation alignment, expected criteria, and permitted outcomes."""
        if self.correlation_id != request.correlation_id:
            raise ValueError(
                "VisionInspectionResult correlation_id does not match VisionInspectionRequest."
            )
        expected = {c.criterion_id: c for c in request.criteria}
        seen_finding_ids: set[str] = set()
        for finding in self.findings:
            criterion_req = expected.get(finding.criterion_id)
            if criterion_req is None:
                raise ValueError(
                    f"Unexpected criterion_id '{finding.criterion_id}' in provider result."
                )
            if finding.outcome not in criterion_req.allowed_outcomes:
                raise ValueError(
                    f"Outcome '{finding.outcome.value}' is not allowed for requested criterion "
                    f"'{finding.criterion_id}'."
                )
            seen_finding_ids.add(finding.criterion_id)
        missing = sorted(set(expected) - seen_finding_ids)
        if missing:
            raise ValueError(
                f"Missing finding(s) for requested criterion_id(s): {', '.join(missing)}."
            )


class VisionExplanationCriterionInput(BaseModel):
    """Per-criterion context & classifier hypothesis supplied to an ExplanationProvider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    inspection_guidance: str | None = Field(default=None, max_length=1000)
    classifier_outcome: VisualAssessmentOutcome
    classifier_provider_id: str = Field(min_length=1, max_length=128)
    classifier_model_id: str = Field(min_length=1, max_length=128)


class VisionExplanationRequest(BaseModel):
    """Privacy-minimized multimodal explanation request using actual private image bytes."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    correlation_id: uuid.UUID
    activity_code: str = Field(min_length=2, max_length=64)
    requirement_code: str = Field(min_length=2, max_length=64)
    criteria: tuple[VisionExplanationCriterionInput, ...] = Field(min_length=1)
    images: tuple[ImageInput, ...] = Field(min_length=1)
    policy_version: str = Field(
        default=DEFAULT_CRITERION_POLICY_VERSION,
        min_length=1,
        max_length=64,
    )
    activity_name: str | None = Field(default=None, max_length=150)
    requirement_label: str | None = Field(default=None, max_length=200)
    requirement_description: str | None = Field(default=None, max_length=1000)
    photo_guidance: str | None = Field(default=None, max_length=1000)


class CriterionExplanation(BaseModel):
    """Validated, evidence-grounded explanation generated independently of the classifier."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    criterion_name: str = Field(min_length=1, max_length=200)
    visual_observation: str = Field(min_length=1, max_length=1000)
    reason_flagged: str = Field(min_length=1, max_length=1000)
    suggested_inspection_focus: str = Field(min_length=1, max_length=1000)
    uncertainty_or_limitation: str = Field(min_length=1, max_length=1000)
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=16)
    classification_consistency: ClassificationConsistency

    @field_validator("criterion_id")
    @classmethod
    def _validate_exp_criterion_id(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CRITERION_ID_RE.match(normalized):
            raise ValueError("Invalid criterion_id format.")
        return normalized

    @field_validator(
        "criterion_name",
        "visual_observation",
        "reason_flagged",
        "suggested_inspection_focus",
        "uncertainty_or_limitation",
    )
    @classmethod
    def _clean_required_narrative(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped or "\x00" in stripped:
            raise ValueError("Explanation text fields must be non-blank and free of null bytes.")
        return stripped

    @field_validator("evidence_refs", mode="before")
    @classmethod
    def _validate_exp_refs(cls, value: object) -> object:
        if isinstance(value, (str, bytes)) or not isinstance(value, (list, tuple)) or not value:
            raise ValueError("evidence_refs must be a non-empty list of opaque image references.")
        deduped: list[str] = []
        for item in value:
            if not isinstance(item, str):
                raise ValueError("Each evidence_refs entry must be a string.")
            stripped = item.strip()
            if not _IMAGE_REF_RE.match(stripped):
                raise ValueError("Invalid opaque image reference in evidence_refs.")
            try:
                uuid.UUID(stripped)
            except ValueError:
                pass
            else:
                raise ValueError("evidence_refs must not contain UUIDs.")
            if stripped not in deduped:
                deduped.append(stripped)
        if not deduped:
            raise ValueError("evidence_refs must contain at least one reference.")
        return tuple(deduped)


class VisionExplanationResult(BaseModel):
    """Normalized multimodal explanation output returned by an ExplanationProvider."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    correlation_id: uuid.UUID
    explanations: tuple[CriterionExplanation, ...] = Field(min_length=1)
    provider_id: str = Field(min_length=1, max_length=128)
    model_id: str = Field(min_length=1, max_length=128)
    model_version: str | None = Field(default=None, max_length=64)
    prompt_version: str = Field(min_length=1, max_length=64)
    latency_ms: int | None = Field(default=None, ge=0)
    usage: ProviderUsageMetadata | None = None

    def validate_against_request(self, request: VisionExplanationRequest) -> None:
        """Ensure exact criterion coverage and valid image references."""
        if self.correlation_id != request.correlation_id:
            raise ValueError("Explanation result correlation_id does not match request.")
        expected_criteria = {c.criterion_id for c in request.criteria}
        allowed_refs = {img.image_ref for img in request.images}
        seen: set[str] = set()
        for item in self.explanations:
            if item.criterion_id not in expected_criteria:
                raise ValueError(f"Unexpected criterion_id '{item.criterion_id}' in explanation.")
            if item.criterion_id in seen:
                raise ValueError(f"Duplicate explanation for criterion_id '{item.criterion_id}'.")
            bad_refs = [r for r in item.evidence_refs if r not in allowed_refs]
            if bad_refs:
                raise ValueError(
                    f"Explanation for '{item.criterion_id}' referenced unknown image_ref(s): "
                    f"{', '.join(bad_refs)}."
                )
            seen.add(item.criterion_id)
        missing = sorted(expected_criteria - seen)
        if missing:
            raise ValueError(
                f"Missing explanation(s) for criterion_id(s): {', '.join(missing)}."
            )


@runtime_checkable
class ExplanationProvider(Protocol):
    """Provider-independent asynchronous contract for generative visual explanations."""

    @property
    def provider_id(self) -> str:
        ...

    @property
    def model_id(self) -> str:
        ...

    @property
    def prompt_version(self) -> str:
        ...

    async def explain(self, request: VisionExplanationRequest) -> VisionExplanationResult:
        """Generate grounded, structured visual explanations for requested criteria."""
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Provider-independent asynchronous contract for visual inspection providers."""

    @property
    def provider_id(self) -> str:
        """Stable identifier for the provider implementation (e.g. 'cloudflare_workers_ai')."""
        ...

    @property
    def model_id(self) -> str:
        """Configured model identifier executed by this provider."""
        ...

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        """Evaluate normalized visual criteria against sanitized evidence image inputs."""
        ...
