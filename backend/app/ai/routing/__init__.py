"""Quota-aware error classification, circuit breaking, and multi-model failover routing."""
from __future__ import annotations

from app.ai.routing.circuit_breaker import (
    BudgetReservation,
    CircuitBreakerSnapshot,
    LocalUsageBudgetTracker,
    MissingModelQuotaError,
    ModelBudgetLimits,
    ModelCircuitBreaker,
)
from app.ai.routing.error_classifier import (
    ClassifiedProviderError,
    FailureCategory,
    classify_provider_error,
    compute_seconds_until_pacific_midnight,
    inspect_gemini_error_details,
    parse_retry_delay_string,
)
from app.ai.routing.model_chain import (
    ChainExecutionError,
    ChainExecutionResult,
    ModelCandidate,
    execute_with_model_chain,
)

__all__ = [
    "BudgetReservation",
    "ChainExecutionError",
    "ChainExecutionResult",
    "CircuitBreakerSnapshot",
    "ClassifiedProviderError",
    "FailureCategory",
    "LocalUsageBudgetTracker",
    "MissingModelQuotaError",
    "ModelBudgetLimits",
    "ModelCandidate",
    "ModelCircuitBreaker",
    "classify_provider_error",
    "compute_seconds_until_pacific_midnight",
    "execute_with_model_chain",
    "inspect_gemini_error_details",
    "parse_retry_delay_string",
]
