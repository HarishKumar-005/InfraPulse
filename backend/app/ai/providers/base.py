"""Provider-independent vision inspection contracts and VisionProvider protocol."""
from __future__ import annotations

import math
import re
import uuid
from typing import Any, Protocol, runtime_checkable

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


class CriterionFinding(BaseModel):
    """Normalized advisory outcome for one requested visual criterion.

    ``confidence`` and ``outcome_probabilities`` reflect provider-reported scores only
    and must never be treated as calibrated probabilities or engineering quality metrics.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    outcome: VisualAssessmentOutcome
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    outcome_probabilities: dict[VisualAssessmentOutcome, float] | None = None
    explanation: str | None = Field(default=None, max_length=2000)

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

    @field_validator("explanation")
    @classmethod
    def _clean_explanation(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("explanation must not contain null bytes.")
        return stripped if stripped else None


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
