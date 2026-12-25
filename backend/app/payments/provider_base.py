"""Typed provider-independent payment adapter contract and error hierarchy."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class PaymentProviderError(Exception):
    """Base error for regulated/sandbox payment provider interactions."""

    def __init__(
        self, message: str, *, code: str = "PROVIDER_ERROR", retryable: bool = False
    ) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class ProviderConfigurationError(PaymentProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="PROVIDER_CONFIGURATION_INVALID", retryable=False)


class ProviderUnavailableError(PaymentProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="PROVIDER_UNAVAILABLE", retryable=True)


class ProviderTimeoutError(PaymentProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="PROVIDER_TIMEOUT", retryable=False)


class ProviderRejectedError(PaymentProviderError):
    def __init__(self, message: str, *, provider_code: str = "REJECTED") -> None:
        super().__init__(message, code=provider_code, retryable=False)


class WebhookSignatureError(PaymentProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="WEBHOOK_SIGNATURE_INVALID", retryable=False)


class WebhookTimestampError(PaymentProviderError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="WEBHOOK_TIMESTAMP_EXPIRED", retryable=False)


class ProviderCapabilities(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    is_sandbox: bool
    supports_delegated_onboarding: bool
    supports_payment_instructions: bool
    supports_status_query: bool
    supports_signed_webhooks: bool
    supports_reconciliation_api: bool
    supports_reversal: bool
    supported_currencies: tuple[str, ...] = ("INR",)


class ProviderHealthResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    available: bool
    is_simulated: bool
    checked_at: datetime
    detail: str


class ProviderOnboardingRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    project_id: uuid.UUID
    contractor_id: uuid.UUID
    contractor_display_name: str = Field(min_length=1, max_length=200)
    consent_reference: str | None = Field(default=None, max_length=120)
    correlation_id: str = Field(min_length=1, max_length=128)
    simulation_directive: str | None = None


class ProviderOnboardingResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    external_onboarding_ref: str
    hosted_session_ref: str
    canonical_status: Literal[
        "SESSION_CREATED", "PENDING_VERIFICATION", "VERIFIED", "REJECTED", "EXPIRED"
    ]
    provider_status_code: str
    expires_at: datetime | None = None
    verified_at: datetime | None = None
    is_simulated: bool


class ProviderInstructionRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    instruction_id: uuid.UUID
    milestone_id: uuid.UUID
    project_id: uuid.UUID
    contractor_id: uuid.UUID
    external_onboarding_ref: str
    amount: Decimal = Field(gt=Decimal("0"))
    currency_code: Literal["INR"] = "INR"
    idempotency_key: str = Field(min_length=1, max_length=128)
    correlation_id: str = Field(min_length=1, max_length=128)
    simulation_directive: str | None = None


class ProviderInstructionResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    provider_instruction_ref: str
    canonical_status: Literal[
        "SUBMITTED_TO_PROVIDER",
        "PROCESSING",
        "PROVIDER_CONFIRMED_SUCCESS",
        "FAILED",
        "CANCELLED",
        "REVERSED",
        "RECONCILIATION_REQUIRED",
    ]
    provider_status_raw: str
    amount: Decimal
    currency_code: Literal["INR"] = "INR"
    failure_reason: str | None = None
    is_simulated: bool
    is_settlement_final: bool = False


class ProviderWebhookEvent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_id: str
    provider_event_id: str
    event_type: str
    event_timestamp: datetime
    provider_instruction_ref: str | None = None
    provider_status_raw: str | None = None
    amount: Decimal | None = None
    currency_code: str | None = None
    failure_reason: str | None = None
    is_simulated: bool


class ProviderReconciliationItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    provider_transaction_ref: str
    provider_instruction_ref: str | None = None
    internal_instruction_id: uuid.UUID | None = None
    amount: Decimal
    currency_code: str
    provider_status: str
    is_settlement_confirmed: bool = False
    is_simulated: bool = True


class PaymentProviderAdapter(Protocol):
    """Contract separating domain logic from external regulated payment APIs."""

    @property
    def capabilities(self) -> ProviderCapabilities: ...

    def check_availability(self) -> ProviderHealthResponse: ...

    def create_onboarding_session(
        self, request: ProviderOnboardingRequest
    ) -> ProviderOnboardingResponse: ...

    def get_onboarding_status(
        self, *, external_onboarding_ref: str, simulation_directive: str | None = None
    ) -> ProviderOnboardingResponse: ...

    def create_payment_instruction(
        self, request: ProviderInstructionRequest
    ) -> ProviderInstructionResponse: ...

    def get_instruction_status(
        self, *, provider_instruction_ref: str, simulation_directive: str | None = None
    ) -> ProviderInstructionResponse: ...

    def verify_webhook(
        self, *, raw_body: bytes, headers: dict[str, str], now: datetime | None = None
    ) -> ProviderWebhookEvent: ...

    def fetch_reconciliation_records(
        self,
        *,
        report_batch_id: str,
        items_override: list[ProviderReconciliationItem] | None = None,
    ) -> list[ProviderReconciliationItem]: ...

    def request_reversal(
        self, *, provider_instruction_ref: str, reason: str, idempotency_key: str
    ) -> ProviderInstructionResponse: ...
