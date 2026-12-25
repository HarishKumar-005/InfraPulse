"""Local deterministic sandbox payment provider adapter (TEST DATA ONLY — NO REAL MONEY)."""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from app.payments.provider_base import (
    ProviderCapabilities,
    ProviderConfigurationError,
    ProviderHealthResponse,
    ProviderInstructionRequest,
    ProviderInstructionResponse,
    ProviderOnboardingRequest,
    ProviderOnboardingResponse,
    ProviderReconciliationItem,
    ProviderRejectedError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    ProviderWebhookEvent,
    WebhookSignatureError,
    WebhookTimestampError,
)

SANDBOX_SIG_HEADER = "x-infrapulse-sandbox-signature"
SANDBOX_TS_HEADER = "x-infrapulse-sandbox-timestamp"
SANDBOX_EVENT_ID_HEADER = "x-infrapulse-sandbox-event-id"


class SandboxPaymentProvider:
    """Offline simulated payment provider adapter for Payment Phase 2 Increment 1.

    Explicitly marks every output ``is_simulated=True``. Never makes external HTTP calls,
    never collects real KYC documents, and never moves real money.
    """

    PROVIDER_ID = "local_sandbox"

    def __init__(
        self,
        *,
        webhook_secret: str | None,
        replay_window_seconds: int = 300,
        timeout_seconds: float = 10.0,
        available: bool = True,
    ) -> None:
        if replay_window_seconds < 30 or replay_window_seconds > 900:
            raise ProviderConfigurationError("replay_window_seconds must be between 30 and 900.")
        if timeout_seconds <= 0:
            raise ProviderConfigurationError("timeout_seconds must be positive.")
        self._webhook_secret = webhook_secret
        self._replay_window_seconds = replay_window_seconds
        self._timeout_seconds = timeout_seconds
        self._available = available
        self._onboardings: dict[str, ProviderOnboardingResponse] = {}
        self._instructions_by_idem: dict[str, ProviderInstructionResponse] = {}
        self._instructions_by_ref: dict[str, ProviderInstructionResponse] = {}
        self._capabilities = ProviderCapabilities(
            provider_id=self.PROVIDER_ID,
            is_sandbox=True,
            supports_delegated_onboarding=True,
            supports_payment_instructions=True,
            supports_status_query=True,
            supports_signed_webhooks=True,
            supports_reconciliation_api=True,
            supports_reversal=True,
            supported_currencies=("INR",),
        )

    @property
    def capabilities(self) -> ProviderCapabilities:
        return self._capabilities

    def check_availability(self) -> ProviderHealthResponse:
        now = datetime.now(UTC)
        return ProviderHealthResponse(
            provider_id=self.PROVIDER_ID,
            available=self._available,
            is_simulated=True,
            checked_at=now,
            detail=(
                "Local sandbox simulator ready (test data only; no external provider connected)."
                if self._available
                else "Local sandbox simulator configured as unavailable."
            ),
        )

    def create_onboarding_session(
        self, request: ProviderOnboardingRequest
    ) -> ProviderOnboardingResponse:
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        directive = (request.simulation_directive or "pending").strip().lower()
        if directive == "unavailable":
            raise ProviderUnavailableError("Simulated provider unavailability.")
        ext_ref = f"sbx_onb_{uuid.uuid4().hex[:16]}"
        session_ref = f"sandbox://onboarding/{ext_ref}"
        now = datetime.now(UTC)
        status_map: dict[
            str,
            tuple[str, str, datetime | None],
        ] = {
            "verified": ("VERIFIED", "SANDBOX_VERIFIED", now),
            "rejected": ("REJECTED", "SANDBOX_REJECTED", None),
            "expired": ("EXPIRED", "SANDBOX_EXPIRED", None),
            "pending": ("PENDING_VERIFICATION", "SANDBOX_PENDING_REVIEW", None),
        }
        canon, raw_code, verified_at = status_map.get(
            directive, ("SESSION_CREATED", "SANDBOX_SESSION_CREATED", None)
        )
        resp = ProviderOnboardingResponse(
            provider_id=self.PROVIDER_ID,
            external_onboarding_ref=ext_ref,
            hosted_session_ref=session_ref,
            canonical_status=canon,  # type: ignore[arg-type]
            provider_status_code=raw_code,
            expires_at=now + timedelta(hours=24)
            if canon != "EXPIRED"
            else now - timedelta(minutes=1),
            verified_at=verified_at,
            is_simulated=True,
        )
        self._onboardings[ext_ref] = resp
        return resp

    def get_onboarding_status(
        self, *, external_onboarding_ref: str, simulation_directive: str | None = None
    ) -> ProviderOnboardingResponse:
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        base = self._onboardings.get(external_onboarding_ref)
        now = datetime.now(UTC)
        directive = (simulation_directive or "").strip().lower()
        if directive in ("verified", "rejected", "expired", "pending"):
            canon_map = {
                "verified": ("VERIFIED", "SANDBOX_VERIFIED", now),
                "rejected": ("REJECTED", "SANDBOX_REJECTED", None),
                "expired": ("EXPIRED", "SANDBOX_EXPIRED", None),
                "pending": ("PENDING_VERIFICATION", "SANDBOX_PENDING_REVIEW", None),
            }
            canon, raw_code, verified_at = canon_map[directive]
            updated = ProviderOnboardingResponse(
                provider_id=self.PROVIDER_ID,
                external_onboarding_ref=external_onboarding_ref,
                hosted_session_ref=base.hosted_session_ref
                if base
                else f"sandbox://onboarding/{external_onboarding_ref}",
                canonical_status=canon,  # type: ignore[arg-type]
                provider_status_code=raw_code,
                expires_at=now - timedelta(minutes=1)
                if canon == "EXPIRED"
                else now + timedelta(hours=24),
                verified_at=verified_at,
                is_simulated=True,
            )
            self._onboardings[external_onboarding_ref] = updated
            return updated
        if base is not None:
            return base
        return ProviderOnboardingResponse(
            provider_id=self.PROVIDER_ID,
            external_onboarding_ref=external_onboarding_ref,
            hosted_session_ref=f"sandbox://onboarding/{external_onboarding_ref}",
            canonical_status="PENDING_VERIFICATION",
            provider_status_code="SANDBOX_PENDING_REVIEW",
            expires_at=now + timedelta(hours=24),
            verified_at=None,
            is_simulated=True,
        )

    def create_payment_instruction(
        self, request: ProviderInstructionRequest
    ) -> ProviderInstructionResponse:
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        if request.currency_code != "INR" or request.amount <= Decimal("0"):
            raise ProviderRejectedError(
                "Sandbox accepts positive INR amounts only.", provider_code="INVALID_AMOUNT"
            )
        existing = self._instructions_by_idem.get(request.idempotency_key)
        if existing is not None:
            return existing

        directive = (request.simulation_directive or "processing").strip().lower()
        if directive == "unavailable":
            raise ProviderUnavailableError("Simulated provider unavailability.")
        if directive == "timeout":
            raise ProviderTimeoutError("Simulated sandbox timeout; outcome uncertain.")
        if directive == "failure":
            raise ProviderRejectedError(
                "Simulated bank rail rejection.", provider_code="SANDBOX_BANK_REJECTED"
            )

        ref = f"sbx_txn_{uuid.uuid4().hex[:16]}"
        if directive == "success":
            canon, raw_status, final = "PROVIDER_CONFIRMED_SUCCESS", "SANDBOX_SETTLED", True
        elif directive == "unknown_status":
            canon, raw_status, final = "RECONCILIATION_REQUIRED", "MYSTERY_VENDOR_CODE", False
        elif directive in ("pending", "processing"):
            canon, raw_status, final = "PROCESSING", "SANDBOX_PROCESSING", False
        elif directive == "reversal":
            canon, raw_status, final = "REVERSED", "SANDBOX_REVERSED", False
        else:
            canon, raw_status, final = "SUBMITTED_TO_PROVIDER", "SANDBOX_ACCEPTED", False

        resp = ProviderInstructionResponse(
            provider_id=self.PROVIDER_ID,
            provider_instruction_ref=ref,
            canonical_status=canon,  # type: ignore[arg-type]
            provider_status_raw=raw_status,
            amount=request.amount.quantize(Decimal("0.01")),
            currency_code="INR",
            failure_reason=None,
            is_simulated=True,
            is_settlement_final=final,
        )
        self._instructions_by_idem[request.idempotency_key] = resp
        self._instructions_by_ref[ref] = resp
        return resp

    def get_instruction_status(
        self, *, provider_instruction_ref: str, simulation_directive: str | None = None
    ) -> ProviderInstructionResponse:
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        base = self._instructions_by_ref.get(provider_instruction_ref)
        amt = base.amount if base else Decimal("0.00")
        directive = (simulation_directive or "").strip().lower()
        if directive == "timeout":
            raise ProviderTimeoutError("Simulated status-check timeout.")
        if directive == "success":
            return ProviderInstructionResponse(
                provider_id=self.PROVIDER_ID,
                provider_instruction_ref=provider_instruction_ref,
                canonical_status="PROVIDER_CONFIRMED_SUCCESS",
                provider_status_raw="SANDBOX_SETTLED",
                amount=amt,
                currency_code="INR",
                is_simulated=True,
                is_settlement_final=True,
            )
        if directive == "failure":
            return ProviderInstructionResponse(
                provider_id=self.PROVIDER_ID,
                provider_instruction_ref=provider_instruction_ref,
                canonical_status="FAILED",
                provider_status_raw="SANDBOX_FAILED",
                amount=amt,
                currency_code="INR",
                failure_reason="Simulated bank rail failure.",
                is_simulated=True,
                is_settlement_final=False,
            )
        if base is not None:
            return base
        return ProviderInstructionResponse(
            provider_id=self.PROVIDER_ID,
            provider_instruction_ref=provider_instruction_ref,
            canonical_status="RECONCILIATION_REQUIRED",
            provider_status_raw="UNKNOWN_REF",
            amount=Decimal("0.00"),
            currency_code="INR",
            is_simulated=True,
            is_settlement_final=False,
        )

    @staticmethod
    def compute_sandbox_signature(*, secret: str, timestamp: str, raw_body: bytes) -> str:
        msg = timestamp.encode("utf-8") + b"." + raw_body
        return hmac.new(secret.encode("utf-8"), msg, hashlib.sha256).hexdigest()

    def verify_webhook(
        self, *, raw_body: bytes, headers: dict[str, str], now: datetime | None = None
    ) -> ProviderWebhookEvent:
        if not self._webhook_secret:
            raise ProviderConfigurationError(
                "PAYMENT_WEBHOOK_SECRET must be configured before verifying webhooks."
            )
        lowered = {k.lower(): v for k, v in headers.items()}
        sig = lowered.get(SANDBOX_SIG_HEADER, "").strip()
        ts_str = lowered.get(SANDBOX_TS_HEADER, "").strip()
        header_event_id = lowered.get(SANDBOX_EVENT_ID_HEADER, "").strip()
        if not sig or not ts_str:
            raise WebhookSignatureError("Missing required sandbox webhook signature headers.")

        try:
            ts_int = int(ts_str)
            event_dt = datetime.fromtimestamp(ts_int, tz=UTC)
        except (ValueError, OSError) as exc:
            raise WebhookTimestampError("Invalid sandbox webhook timestamp header.") from exc

        expected = self.compute_sandbox_signature(
            secret=self._webhook_secret, timestamp=ts_str, raw_body=raw_body
        )
        if not hmac.compare_digest(expected, sig):
            raise WebhookSignatureError("Sandbox webhook signature verification failed.")

        ref_now = now or datetime.now(UTC)
        age_seconds = abs((ref_now - event_dt).total_seconds())
        if age_seconds > self._replay_window_seconds:
            raise WebhookTimestampError(
                f"Webhook timestamp outside replay window ({int(age_seconds)}s > "
                f"{self._replay_window_seconds}s)."
            )

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise WebhookSignatureError("Webhook payload is not valid UTF-8 JSON.") from exc
        if not isinstance(payload, dict):
            raise WebhookSignatureError("Webhook payload root must be a JSON object.")

        event_id = str(payload.get("event_id") or header_event_id).strip()
        event_type = str(payload.get("event_type") or "").strip()
        if not event_id or not event_type:
            raise WebhookSignatureError("Webhook missing event_id or event_type.")

        raw_amt = payload.get("amount")
        parsed_amt: Decimal | None = None
        if raw_amt is not None:
            try:
                parsed_amt = Decimal(str(raw_amt)).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError):
                parsed_amt = None

        return ProviderWebhookEvent(
            provider_id=self.PROVIDER_ID,
            provider_event_id=event_id,
            event_type=event_type,
            event_timestamp=event_dt,
            provider_instruction_ref=(
                str(payload["provider_instruction_ref"]).strip()
                if payload.get("provider_instruction_ref")
                else None
            ),
            provider_status_raw=(
                str(payload["provider_status_raw"]).strip()
                if payload.get("provider_status_raw")
                else None
            ),
            amount=parsed_amt,
            currency_code=(
                str(payload["currency_code"]).strip()
                if payload.get("currency_code") is not None
                else None
            ),
            failure_reason=(
                str(payload["failure_reason"]).strip() if payload.get("failure_reason") else None
            ),
            is_simulated=True,
        )

    def fetch_reconciliation_records(
        self,
        *,
        report_batch_id: str,
        items_override: list[ProviderReconciliationItem] | None = None,
    ) -> list[ProviderReconciliationItem]:
        _ = report_batch_id
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        if items_override is not None:
            return items_override
        return [
            ProviderReconciliationItem(
                provider_transaction_ref=f"rec_{ref}",
                provider_instruction_ref=ref,
                amount=item.amount,
                currency_code=item.currency_code,
                provider_status=item.provider_status_raw,
                is_settlement_confirmed=(item.canonical_status == "PROVIDER_CONFIRMED_SUCCESS"),
                is_simulated=True,
            )
            for ref, item in self._instructions_by_ref.items()
        ]

    def request_reversal(
        self, *, provider_instruction_ref: str, reason: str, idempotency_key: str
    ) -> ProviderInstructionResponse:
        _ = (reason, idempotency_key)
        if not self._available:
            raise ProviderUnavailableError("Sandbox provider is currently unavailable.")
        base = self._instructions_by_ref.get(provider_instruction_ref)
        amt = base.amount if base else Decimal("0.00")
        resp = ProviderInstructionResponse(
            provider_id=self.PROVIDER_ID,
            provider_instruction_ref=provider_instruction_ref,
            canonical_status="REVERSED",
            provider_status_raw="SANDBOX_REVERSED",
            amount=amt,
            currency_code="INR",
            failure_reason=None,
            is_simulated=True,
            is_settlement_final=False,
        )
        self._instructions_by_ref[provider_instruction_ref] = resp
        return resp
