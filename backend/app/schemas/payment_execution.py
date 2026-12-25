"""Strict Pydantic v2 schemas for Payment Phase 2 Increment 1 (sandbox-only foundation)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _StrictBase(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SandboxOnboardingInitiateRequest(_StrictBase):
    contractor_id: uuid.UUID
    consent_reference: str | None = Field(default=None, max_length=120)
    simulation_directive: (
        Literal["pending", "verified", "rejected", "expired", "unavailable"] | None
    ) = None


class SandboxOnboardingRefreshRequest(_StrictBase):
    simulation_directive: Literal["pending", "verified", "rejected", "expired"] | None = None


class SandboxOnboardingRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    contractor_id: uuid.UUID
    provider_id: str
    external_onboarding_ref: str
    hosted_session_ref: str | None
    onboarding_status: str
    provider_status_code: str | None
    consent_reference: str | None
    initiated_by: uuid.UUID
    verified_at: datetime | None
    expires_at: datetime | None
    is_sandbox: bool
    sandbox_only: Literal[True] = True
    is_real_money: Literal[False] = False
    created_at: datetime
    updated_at: datetime


class SandboxInstructionCreateRequest(_StrictBase):
    milestone_id: uuid.UUID
    simulation_directive: (
        Literal[
            "processing",
            "success",
            "pending",
            "timeout",
            "failure",
            "reversal",
            "unknown_status",
            "unavailable",
        ]
        | None
    ) = None


class SandboxInstructionRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    milestone_id: uuid.UUID
    contractor_id: uuid.UUID
    onboarding_id: uuid.UUID
    provider_id: str
    idempotency_key: str
    amount: str
    currency_code: str
    execution_status: str
    provider_instruction_ref: str | None
    provider_status_raw: str | None
    failure_reason: str | None
    reconciliation_status: str = "UNRECONCILED"
    reconciled_at: datetime | None = None
    last_reconciliation_batch_id: str | None = None
    is_sandbox: bool
    sandbox_only: Literal[True] = True
    is_real_money: Literal[False] = False
    initiated_by: uuid.UUID
    version: int
    created_at: datetime
    updated_at: datetime

    @field_validator("amount", mode="before")
    @classmethod
    def _format_decimal_amount(cls, value: object) -> str:
        if isinstance(value, Decimal):
            return f"{value.quantize(Decimal('0.01')):.2f}"
        return str(value)


class SandboxInstructionReversalRequest(_StrictBase):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def _non_blank_reason(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Reason must not be blank.")
        return stripped


class SandboxWebhookReceiptRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    provider_id: str
    provider_event_id: str
    instruction_id: uuid.UUID | None
    event_type: str
    body_sha256: str
    signature_verified: bool
    event_timestamp: datetime | None
    processing_status: str
    error_message: str | None
    retry_count: int
    max_attempts: int = 3
    next_retry_at: datetime | None = None
    received_at: datetime
    processed_at: datetime | None


class SandboxOutboxJobRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    instruction_id: uuid.UUID
    job_type: str
    job_status: str
    attempt_count: int
    max_attempts: int
    next_attempt_at: datetime
    last_error: str | None
    completed_at: datetime | None
    is_sandbox: bool


class SandboxReconciliationInputItem(_StrictBase):
    provider_transaction_ref: str = Field(min_length=1, max_length=128)
    provider_instruction_ref: str | None = Field(default=None, max_length=128)
    internal_instruction_id: uuid.UUID | None = None
    amount: Decimal = Field(gt=Decimal("0"))
    currency_code: str = Field(min_length=3, max_length=3)
    provider_status: str = Field(min_length=1, max_length=64)
    is_settlement_confirmed: bool = False


class SandboxReconciliationRunRequest(_StrictBase):
    report_batch_id: str = Field(min_length=1, max_length=120)
    provider_records: list[SandboxReconciliationInputItem] = Field(default_factory=list)


class SandboxReconciliationRecordRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    report_batch_id: str
    provider_id: str
    provider_transaction_ref: str | None
    instruction_id: uuid.UUID | None
    milestone_id: uuid.UUID | None
    expected_amount: str | None
    provider_amount: str | None
    currency_code: str | None
    provider_status: str | None
    reconciliation_status: str
    exception_reason: str | None
    matched_at: datetime
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    resolution_notes: str | None
    is_sandbox: bool

    @field_validator("expected_amount", "provider_amount", mode="before")
    @classmethod
    def _fmt_opt_decimal(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, Decimal):
            return f"{value.quantize(Decimal('0.01')):.2f}"
        return str(value)


class SandboxReconciliationSummaryResponse(_StrictBase):
    report_batch_id: str
    provider_id: str
    sandbox_only: Literal[True] = True
    is_real_money: Literal[False] = False
    records: list[SandboxReconciliationRecordRead]
    counts: dict[str, int]


class SandboxExceptionResolveRequest(_StrictBase):
    resolution_notes: str = Field(min_length=1, max_length=1000)

    @field_validator("resolution_notes")
    @classmethod
    def _non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Resolution notes must not be blank.")
        return stripped


class SandboxExecutionEventRead(_StrictBase):
    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    project_id: uuid.UUID
    instruction_id: uuid.UUID | None
    onboarding_id: uuid.UUID | None
    event_type: str
    previous_status: str | None
    new_status: str | None
    actor_user_id: uuid.UUID | None
    actor_role_code: str | None
    provider_id: str | None
    provider_ref: str | None
    amount_snapshot: str | None
    currency_code: str | None
    notes: str | None
    metadata_json: dict[str, Any]
    request_id: str | None
    occurred_at: datetime

    @field_validator("amount_snapshot", mode="before")
    @classmethod
    def _fmt_opt_decimal(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, Decimal):
            return f"{value.quantize(Decimal('0.01')):.2f}"
        return str(value)
