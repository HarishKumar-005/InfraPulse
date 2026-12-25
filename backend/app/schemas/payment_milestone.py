"""Strict Pydantic v2 DTOs for Payment Phase 1 milestones (INR-only, non-custodial)."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_serializer,
    field_validator,
    model_validator,
)

from app.schemas.work_package import UtcDatetime

INR_CURRENCY_CODE = "INR"
INR_CURRENCY_SYMBOL = "₹"
INR_CURRENCY_LOCALE = "en-IN"

PaymentMilestoneStatus = Literal[
    "PENDING",
    "HELD",
    "ELIGIBLE",
    "AUTHORIZATION_REQUESTED",
    "AUTHORIZED",
    "CANCELLED",
]

PaymentHoldReasonCode = Literal[
    "PROJECT_ARCHIVED",
    "NO_LINKED_WORK_PACKAGES",
    "PENDING_HUMAN_ACCEPTANCE",
    "REWORK_REQUIRED",
    "STALE_OR_NEWER_SUBMISSION",
    "EVIDENCE_INCOMPLETE",
    "CONTRACTUAL_CONDITION_UNMET",
    "MISSING_CONTRACT_AMOUNT",
    "MANUAL_COMPLIANCE_HOLD",
]

PaymentAuthorizationEventType = Literal[
    "MILESTONE_CREATED",
    "MILESTONE_UPDATED",
    "WORK_PACKAGE_LINKED",
    "WORK_PACKAGE_UNLINKED",
    "CONTRACTUAL_VERIFIED",
    "ELIGIBILITY_EVALUATED",
    "PAYMENT_MANUAL_HOLD_APPLIED",
    "PAYMENT_MANUAL_HOLD_CLEARED",
    "AUTHORIZATION_REQUESTED",
    "AUTHORIZATION_BLOCKED_HELD",
    "MILESTONE_AUTHORIZED",
    "MILESTONE_CANCELLED",
]

PaymentMutationStatus = Literal[
    "CREATED",
    "UPDATED",
    "LINKED",
    "UNLINKED",
    "VERIFIED",
    "EVALUATED",
    "HOLD_APPLIED",
    "HOLD_CLEARED",
    "REQUESTED",
    "AUTHORIZED",
    "CANCELLED",
    "UNCHANGED",
]


def _validate_exact_inr(value: str | None) -> str | None:
    """Enforce exact uppercase ``INR`` without auto-uppercasing invalid inputs."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("currency_code must be the exact string 'INR'.")
    if value != INR_CURRENCY_CODE:
        raise ValueError(
            "Only exact uppercase 'INR' (Indian Rupees) is supported in Payment Phase 1."
        )
    return value


def _validate_positive_decimal(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    if not value.is_finite():
        raise ValueError("amount must be a finite decimal value.")
    if value <= Decimal("0"):
        raise ValueError("amount must be greater than zero.")
    exp = value.as_tuple().exponent
    if isinstance(exp, int) and exp < -2:
        raise ValueError("amount supports at most 2 decimal places (NUMERIC(18,2)).")
    quantized = value.quantize(Decimal("0.01"))
    if quantized >= Decimal("10000000000000000"):
        raise ValueError("amount exceeds NUMERIC(18,2) precision limit.")
    return quantized


def _require_non_blank(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value must not be blank or whitespace-only.")
    return cleaned


def _parse_strict_decimal(raw: Any) -> Any:
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise ValueError("amount cannot be a boolean.")
    if isinstance(raw, float):
        raise ValueError(
            "amount must be supplied as a decimal string or integer (float is rejected)."
        )
    if isinstance(raw, (int, str, Decimal)):
        try:
            dec = Decimal(str(raw).strip()) if isinstance(raw, str) else Decimal(raw)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError("amount must be a valid base-10 decimal value.") from exc
        return dec
    raise ValueError("amount must be a valid base-10 decimal value.")


def _serialize_decimal_2dp(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _clean_optional_text(raw: str | None) -> str | None:
    if raw is None:
        return None
    cleaned = raw.strip()
    return cleaned if cleaned else None


PositiveInrAmount = Annotated[Decimal, AfterValidator(_validate_positive_decimal)]
NonBlankReason = Annotated[str, AfterValidator(_require_non_blank)]


class CurrencyDisplayMetadata(BaseModel):
    """UI-ready INR display metadata (non-custodial, no FX conversion)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: Literal["INR"] = "INR"
    symbol: Literal["₹"] = "₹"
    locale: Literal["en-IN"] = "en-IN"


INR_DISPLAY_METADATA = CurrencyDisplayMetadata()


class PaymentMilestoneCreateRequest(BaseModel):
    """Payload to create a payment milestone in PENDING/HELD status."""

    model_config = ConfigDict(extra="forbid")

    milestone_code: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    contractor_id: uuid.UUID
    work_package_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    contract_reference: str | None = Field(default=None, max_length=120)
    amount: Decimal | None = None
    currency_code: str | None = None

    @field_validator("milestone_code", "title")
    @classmethod
    def _strip_required(cls, v: str) -> str:
        return _require_non_blank(v)

    @field_validator("description", "contract_reference")
    @classmethod
    def _strip_optional(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _coerce_amount(cls, v: Any) -> Any:
        return _parse_strict_decimal(v)

    @field_validator("amount")
    @classmethod
    def _validate_amount(cls, v: Decimal | None) -> Decimal | None:
        return _validate_positive_decimal(v)

    @field_validator("currency_code")
    @classmethod
    def _validate_currency(cls, v: str | None) -> str | None:
        return _validate_exact_inr(v)

    @model_validator(mode="after")
    def _check_paired_monetary_terms(self) -> PaymentMilestoneCreateRequest:
        if (self.amount is None) != (self.currency_code is None):
            raise ValueError(
                "amount and currency_code must either both be omitted/null or both be provided."
            )
        if len(set(self.work_package_ids)) != len(self.work_package_ids):
            raise ValueError("work_package_ids must not contain duplicate UUIDs.")
        return self


class PaymentMilestoneUpdateRequest(BaseModel):
    """Payload to update milestone metadata/financial terms while editable."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    contract_reference: str | None = Field(default=None, max_length=120)
    amount: Decimal | None = None
    currency_code: str | None = None

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _require_non_blank(v)

    @field_validator("description", "contract_reference")
    @classmethod
    def _strip_optional(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)

    @field_validator("amount", mode="before")
    @classmethod
    def _coerce_amount(cls, v: Any) -> Any:
        return _parse_strict_decimal(v)

    @field_validator("amount")
    @classmethod
    def _validate_amount(cls, v: Decimal | None) -> Decimal | None:
        return _validate_positive_decimal(v)

    @field_validator("currency_code")
    @classmethod
    def _validate_currency(cls, v: str | None) -> str | None:
        return _validate_exact_inr(v)


class PaymentMilestoneWorkPackageLinkRequest(BaseModel):
    """Payload to bind a mandatory Work Package to a payment milestone (Q5.1)."""

    model_config = ConfigDict(extra="forbid")

    work_package_id: uuid.UUID
    is_mandatory: bool = True

    @field_validator("is_mandatory")
    @classmethod
    def _must_be_mandatory(cls, v: bool) -> bool:
        if v is not True:
            raise ValueError(
                "All linked Work Packages must be mandatory in Payment Phase 1 (is_mandatory=true)."
            )
        return v


class ContractualVerificationRequest(BaseModel):
    """Explicit Project Administrator attestation for off-platform contractual terms."""

    model_config = ConfigDict(extra="forbid")

    contractual_conditions_met: bool
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("notes")
    @classmethod
    def _strip_notes(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)


class ManualHoldRequest(BaseModel):
    """Payload to apply or clear a manual compliance hold (mandatory reason)."""

    model_config = ConfigDict(extra="forbid")

    reason: NonBlankReason = Field(min_length=1, max_length=1000)


class RequestAuthorizationPayload(BaseModel):
    """Optional payload for CONTRACTOR_SUPERVISOR authorization request."""

    model_config = ConfigDict(extra="forbid")

    notes: str | None = Field(default=None, max_length=1000)

    @field_validator("notes")
    @classmethod
    def _strip_notes(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)


class AuthorizeMilestonePayload(BaseModel):
    """Payload for FINANCE_APPROVER internal authorization (non-settlement)."""

    model_config = ConfigDict(extra="forbid")

    notes: str | None = Field(default=None, max_length=1000)
    geofence_warning_acknowledged: bool = False

    @field_validator("notes")
    @classmethod
    def _strip_notes(cls, v: str | None) -> str | None:
        return _clean_optional_text(v)


class CancelMilestoneRequest(BaseModel):
    """Payload to cancel a pre-AUTHORIZED milestone with mandatory reason."""

    model_config = ConfigDict(extra="forbid")

    reason: NonBlankReason = Field(min_length=1, max_length=1000)


class PaymentHoldDetailRead(BaseModel):
    """Structured eligibility hold entry (never contains AI scores or raw GPS)."""

    model_config = ConfigDict(extra="forbid")

    code: PaymentHoldReasonCode
    message: str
    work_package_id: uuid.UUID | None = None


class GeofenceAdvisoryWarningItem(BaseModel):
    """Non-blocking advisory geofence warning item (no raw lat/lng exposed)."""

    model_config = ConfigDict(extra="forbid")

    work_package_id: uuid.UUID
    evidence_id: uuid.UUID
    requirement_code: str
    geofence_status: str
    reason: str


class GeofenceAdvisorySummaryRead(BaseModel):
    """Milestone-level advisory geofence summary (strict auto-blocking disabled)."""

    model_config = ConfigDict(extra="forbid")

    has_geofence_advisory_warning: bool = False
    warning_count: int = 0
    checked_evidence_count: int = 0
    unchecked_evidence_count: int = 0
    status_counts: dict[str, int] = Field(default_factory=dict)
    warnings: list[GeofenceAdvisoryWarningItem] = Field(default_factory=list)
    advisory_only: bool = True


class PaymentContractorSummaryRead(BaseModel):
    """Minimal milestone-scoped contractor reference."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    name: str


class MilestoneEvidenceItemRead(BaseModel):
    """Milestone-scoped frozen evidence metadata (no S3 object_key or raw GPS)."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: uuid.UUID
    submission_id: uuid.UUID
    submission_number: int
    submission_status: str
    requirement_id: uuid.UUID
    requirement_code: str
    requirement_label: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_at: datetime
    latest_geofence_status: str | None = None


class MilestoneHumanDecisionSummaryRead(BaseModel):
    """Authoritative human QA decision summary (strictly separate from AI findings)."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    submission_id: uuid.UUID | None
    decision: str
    inspector_id: uuid.UUID
    inspector_display_name: str | None
    comments: str | None
    decided_at: datetime


class MilestoneLinkedWorkPackageRead(BaseModel):
    """Milestone-scoped Work Package summary with QA, evidence, and eligibility issues."""

    model_config = ConfigDict(extra="forbid")

    binding_id: uuid.UUID
    work_package_id: uuid.UUID
    title: str
    status: str
    activity_type_code: str
    is_mandatory: bool
    is_active: bool
    accepted_decision_id_snapshot: uuid.UUID | None
    accepted_submission_id_snapshot: uuid.UUID | None
    human_decision: MilestoneHumanDecisionSummaryRead | None = None
    evidence_items: list[MilestoneEvidenceItemRead] = Field(default_factory=list)
    hold_issues: list[PaymentHoldDetailRead] = Field(default_factory=list)


class PaymentAuthorizationEventRead(BaseModel):
    """Read-only projection of append-only payment_authorization_events."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    milestone_id: uuid.UUID
    project_id: uuid.UUID
    event_type: PaymentAuthorizationEventType
    previous_status: PaymentMilestoneStatus | None
    new_status: PaymentMilestoneStatus
    actor_user_id: uuid.UUID
    actor_display_name: str | None = None
    actor_role_code: str
    idempotency_key: str | None
    amount_snapshot: Decimal | None
    currency_code_snapshot: str | None
    contract_reference_snapshot: str | None
    hold_reason_codes: list[str]
    previous_manual_hold_active: bool | None
    new_manual_hold_active: bool | None
    geofence_warning_acknowledged: bool
    geofence_warning_acknowledged_by: uuid.UUID | None
    geofence_warning_acknowledged_at: datetime | None
    geofence_advisory_summary: dict[str, Any]
    notes: str | None
    occurred_at: datetime
    request_id: str | None

    @field_serializer("amount_snapshot")
    def _ser_amount(self, v: Decimal | None) -> str | None:
        return _serialize_decimal_2dp(v)


class PaymentMilestoneRead(BaseModel):
    """Summary/mutation DTO for a PaymentMilestone."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    contractor_id: uuid.UUID
    contractor_name: str
    milestone_code: str
    title: str
    description: str | None
    contract_reference: str | None
    amount: Decimal | None
    currency_code: str | None
    currency_display: CurrencyDisplayMetadata | None = None
    amount_configured: bool
    status: PaymentMilestoneStatus
    is_internal_authorization_only: bool = True
    hold_reason_codes: list[str]
    hold_details: list[PaymentHoldDetailRead]
    manual_hold_active: bool
    manual_hold_reason: str | None
    manual_hold_by: uuid.UUID | None
    manual_hold_at: datetime | None
    contractual_conditions_met: bool
    contractual_verified_by: uuid.UUID | None
    contractual_verified_at: datetime | None
    contractual_verification_notes: str | None
    last_evaluated_at: datetime | None
    requested_by: uuid.UUID | None
    requested_at: datetime | None
    authorized_by: uuid.UUID | None
    authorized_at: datetime | None
    geofence_warning_acknowledged: bool
    geofence_warning_acknowledged_by: uuid.UUID | None
    geofence_warning_acknowledged_at: datetime | None
    cancellation_reason: str | None
    cancelled_by: uuid.UUID | None
    cancelled_at: datetime | None
    active_work_package_count: int
    version: int
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime

    @field_serializer("amount")
    def _ser_amount(self, v: Decimal | None) -> str | None:
        return _serialize_decimal_2dp(v)


class PaymentMilestoneListResponse(BaseModel):
    """Paginated list of payment milestones."""

    model_config = ConfigDict(extra="forbid")

    items: list[PaymentMilestoneRead]
    total: int
    limit: int
    offset: int


class PaymentMilestoneDetailResponse(BaseModel):
    """Milestone-scoped review DTO (serves FINANCE_APPROVER least-privilege views)."""

    model_config = ConfigDict(extra="forbid")

    milestone: PaymentMilestoneRead
    contractor: PaymentContractorSummaryRead
    work_packages: list[MilestoneLinkedWorkPackageRead]
    geofence_advisory_summary: GeofenceAdvisorySummaryRead
    eligibility_stale: bool
    events: list[PaymentAuthorizationEventRead]


class PaymentMilestoneEvaluationResponse(BaseModel):
    """Authoritative response from POST .../evaluate."""

    model_config = ConfigDict(extra="forbid")

    milestone: PaymentMilestoneRead
    eligible: bool
    hold_reason_codes: list[str]
    hold_details: list[PaymentHoldDetailRead]
    geofence_advisory_summary: GeofenceAdvisorySummaryRead
    evaluated_at: UtcDatetime


class PaymentMilestoneTransitionResponse(BaseModel):
    """Response from request-authorization, authorize, or cancel."""

    model_config = ConfigDict(extra="forbid")

    milestone: PaymentMilestoneRead
    mutation_status: PaymentMutationStatus
    event: PaymentAuthorizationEventRead | None = None
    geofence_advisory_summary: GeofenceAdvisorySummaryRead | None = None
