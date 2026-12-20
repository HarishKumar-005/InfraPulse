"""Central quota-aware multi-model failover orchestrator shared by Chains A and B."""
from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TypeVar

from app.ai.providers.base import ModelAttemptRecord
from app.ai.routing.circuit_breaker import (
    BudgetReservation,
    LocalUsageBudgetTracker,
    MissingModelQuotaError,
    ModelCircuitBreaker,
    TaskType,
)
from app.ai.routing.error_classifier import (
    ClassifiedProviderError,
    FailureCategory,
    classify_provider_error,
)
from app.db.base import utc_now

logger = logging.getLogger(__name__)

T = TypeVar("T")

MAX_PRACTICAL_RETRY_DELAY_SECONDS = 8.0


@dataclass(frozen=True)
class ModelCandidate[T]:
    """One eligible (provider_id, model_id) entry in a failover chain."""

    provider_id: str
    model_id: str
    invoke: Callable[[], Awaitable[T]]
    estimated_tokens: int = 0
    is_configured: bool = True
    quota_scope_id: str | None = None


@dataclass(frozen=True)
class ChainExecutionResult[T]:
    """Successful outcome alongside the exact attempt history and winning model."""

    value: T
    provider_id: str
    model_id: str
    attempts: tuple[ModelAttemptRecord, ...]
    budget_snapshot: dict[str, int] | None = None


class ChainExecutionError(Exception):
    """Raised when a model chain terminates without a successful response."""

    def __init__(
        self,
        *,
        task_type: TaskType,
        attempts: tuple[ModelAttemptRecord, ...],
        last_error: ClassifiedProviderError | None,
        original_exception: BaseException | None = None,
        all_models_unavailable: bool = False,
    ) -> None:
        self.task_type = task_type
        self.attempts = attempts
        self.last_error = last_error
        self.original_exception = original_exception
        self.all_models_unavailable = all_models_unavailable
        msg = (
            last_error.safe_message
            if last_error is not None
            else f"All configured {task_type} models are temporarily unavailable."
        )
        super().__init__(msg)


def _default_jitter() -> float:
    return random.uniform(0.5, 1.0)


async def execute_with_model_chain[T](
    *,
    task_type: TaskType,
    candidates: Sequence[ModelCandidate[T]],
    circuit_breaker: ModelCircuitBreaker,
    budget_tracker: LocalUsageBudgetTracker | None = None,
    provider_quota_scope_id: str | None = None,
    max_attempts_per_model: int = 1,
    max_fallbacks: int = 3,
    max_total_attempts: int = 4,
    base_backoff_seconds: float = 0.5,
    max_retry_wait_seconds: float = MAX_PRACTICAL_RETRY_DELAY_SECONDS,
    sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter_fn: Callable[[], float] = _default_jitter,
    token_extractor: Callable[[T], int] | None = None,
) -> ChainExecutionResult[T]:
    """Execute candidates in order with circuit breaking, bounded retries, and failover."""
    attempts: list[ModelAttemptRecord] = []
    if not candidates:
        raise ChainExecutionError(
            task_type=task_type,
            attempts=(),
            last_error=ClassifiedProviderError(
                category=FailureCategory.UNCONFIGURED,
                is_failover_eligible=False,
                is_retryable_same_model=False,
                retry_delay_seconds=None,
                cooldown_seconds=0.0,
                safe_message=f"No {task_type} models are configured.",
            ),
            all_models_unavailable=True,
        )

    total_invocations = 0
    fallbacks_used = 0
    last_classified: ClassifiedProviderError | None = None
    last_exc: BaseException | None = None
    any_non_terminal_failure = False

    for idx, candidate in enumerate(candidates):
        has_next = idx < len(candidates) - 1
        if not candidate.is_configured:
            now = utc_now()
            attempts.append(
                ModelAttemptRecord(
                    task_type=task_type,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    attempt_number=total_invocations + 1,
                    started_at=now,
                    completed_at=now,
                    success=False,
                    failure_category=FailureCategory.UNCONFIGURED.value,
                    failover_triggered=has_next and fallbacks_used < max_fallbacks,
                )
            )
            if has_next and fallbacks_used < max_fallbacks:
                fallbacks_used += 1
            continue

        if circuit_breaker.is_open(
            task_type=task_type,
            provider_id=candidate.provider_id,
            model_id=candidate.model_id,
        ):
            now = utc_now()
            any_non_terminal_failure = True
            attempts.append(
                ModelAttemptRecord(
                    task_type=task_type,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    attempt_number=total_invocations + 1,
                    started_at=now,
                    completed_at=now,
                    success=False,
                    failure_category=FailureCategory.CIRCUIT_OPEN.value,
                    failover_triggered=has_next and fallbacks_used < max_fallbacks,
                )
            )
            last_classified = ClassifiedProviderError(
                category=FailureCategory.CIRCUIT_OPEN,
                is_failover_eligible=True,
                is_retryable_same_model=False,
                retry_delay_seconds=None,
                cooldown_seconds=0.0,
                safe_message=(
                    f"Model '{candidate.model_id}' is temporarily excluded by circuit breaker."
                ),
            )
            if has_next and fallbacks_used < max_fallbacks:
                fallbacks_used += 1
                continue
            break

        effective_scope = candidate.quota_scope_id or provider_quota_scope_id
        reservation: BudgetReservation | None = None
        if budget_tracker is not None:
            try:
                reservation, exhausted_dim = budget_tracker.try_acquire(
                    provider_quota_scope_id=effective_scope,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    estimated_tokens=candidate.estimated_tokens,
                )
            except MissingModelQuotaError as exc:
                now = utc_now()
                missing_err = ClassifiedProviderError(
                    category=FailureCategory.UNCONFIGURED,
                    is_failover_eligible=False,
                    is_retryable_same_model=False,
                    retry_delay_seconds=None,
                    cooldown_seconds=0.0,
                    safe_message=str(exc),
                )
                attempts.append(
                    ModelAttemptRecord(
                        task_type=task_type,
                        provider_id=candidate.provider_id,
                        model_id=candidate.model_id,
                        attempt_number=total_invocations + 1,
                        started_at=now,
                        completed_at=now,
                        success=False,
                        failure_category=FailureCategory.UNCONFIGURED.value,
                        failover_triggered=False,
                    )
                )
                raise ChainExecutionError(
                    task_type=task_type,
                    attempts=tuple(attempts),
                    last_error=missing_err,
                    original_exception=exc,
                    all_models_unavailable=False,
                ) from exc
            if reservation is None:
                now = utc_now()
                any_non_terminal_failure = True
                attempts.append(
                    ModelAttemptRecord(
                        task_type=task_type,
                        provider_id=candidate.provider_id,
                        model_id=candidate.model_id,
                        attempt_number=total_invocations + 1,
                        started_at=now,
                        completed_at=now,
                        success=False,
                        failure_category=FailureCategory.LOCAL_BUDGET_EXCEEDED.value,
                        failover_triggered=has_next and fallbacks_used < max_fallbacks,
                    )
                )
                last_classified = ClassifiedProviderError(
                    category=FailureCategory.LOCAL_BUDGET_EXCEEDED,
                    is_failover_eligible=True,
                    is_retryable_same_model=False,
                    retry_delay_seconds=None,
                    cooldown_seconds=0.0,
                    safe_message=(
                        f"Model '{candidate.model_id}' reached local {exhausted_dim or ''} "
                        "quota guardrail."
                    ),
                )
                if has_next and fallbacks_used < max_fallbacks:
                    fallbacks_used += 1
                    continue
                break

        model_attempt = 0
        while model_attempt < max_attempts_per_model and total_invocations < max_total_attempts:
            model_attempt += 1
            total_invocations += 1
            started_at = utc_now()
            try:
                value = await candidate.invoke()
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001
                completed_at = utc_now()
                classified = classify_provider_error(exc, now_utc=completed_at)
                last_classified = classified
                last_exc = exc

                if classified.is_failover_eligible:
                    any_non_terminal_failure = True

                can_retry_here = (
                    classified.is_retryable_same_model
                    and model_attempt < max_attempts_per_model
                    and total_invocations < max_total_attempts
                    and (
                        classified.retry_delay_seconds is None
                        or classified.retry_delay_seconds <= max_retry_wait_seconds
                    )
                )
                will_failover = (
                    not can_retry_here
                    and classified.is_failover_eligible
                    and has_next
                    and fallbacks_used < max_fallbacks
                    and total_invocations < max_total_attempts
                )

                attempts.append(
                    ModelAttemptRecord(
                        task_type=task_type,
                        provider_id=candidate.provider_id,
                        model_id=candidate.model_id,
                        attempt_number=total_invocations,
                        started_at=started_at,
                        completed_at=completed_at,
                        success=False,
                        failure_category=classified.category.value,
                        retry_delay_seconds=classified.retry_delay_seconds,
                        failover_triggered=will_failover,
                    )
                )

                logger.warning(
                    "AI %s model attempt failed provider=%s model=%s attempt=%d "
                    "category=%s failover=%s",
                    task_type,
                    candidate.provider_id,
                    candidate.model_id,
                    total_invocations,
                    classified.category.value,
                    will_failover,
                )

                if not classified.is_failover_eligible:
                    # Terminal shared error (auth/permission/billing/request): stop immediately.
                    raise ChainExecutionError(
                        task_type=task_type,
                        attempts=tuple(attempts),
                        last_error=classified,
                        original_exception=exc,
                        all_models_unavailable=False,
                    ) from exc

                if can_retry_here:
                    delay = classified.retry_delay_seconds
                    if delay is None:
                        jitter = max(0.0, min(1.0, float(jitter_fn())))
                        delay = min(
                            max_retry_wait_seconds,
                            base_backoff_seconds * (2 ** (model_attempt - 1)) * jitter,
                        )
                    await sleep_fn(delay)
                    continue

                circuit_breaker.record_failure(
                    task_type=task_type,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    category=classified.category,
                    cooldown_seconds=classified.cooldown_seconds,
                    mark_daily_exhausted=classified.mark_daily_exhausted,
                )
                if will_failover:
                    fallbacks_used += 1
                break

            completed_at = utc_now()
            circuit_breaker.record_success(
                task_type=task_type,
                provider_id=candidate.provider_id,
                model_id=candidate.model_id,
            )
            tokens_used = (
                token_extractor(value)
                if token_extractor is not None
                else candidate.estimated_tokens
            )
            budget_snapshot: dict[str, int] | None = None
            if budget_tracker is not None:
                if reservation is not None:
                    budget_tracker.reconcile_tokens(reservation, tokens_used)
                else:
                    budget_tracker.record(
                        provider_quota_scope_id=effective_scope,
                        provider_id=candidate.provider_id,
                        model_id=candidate.model_id,
                        tokens=tokens_used,
                    )
                budget_snapshot = budget_tracker.snapshot(
                    provider_quota_scope_id=effective_scope,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                )
            attempts.append(
                ModelAttemptRecord(
                    task_type=task_type,
                    provider_id=candidate.provider_id,
                    model_id=candidate.model_id,
                    attempt_number=total_invocations,
                    started_at=started_at,
                    completed_at=completed_at,
                    success=True,
                )
            )
            return ChainExecutionResult(
                value=value,
                provider_id=candidate.provider_id,
                model_id=candidate.model_id,
                attempts=tuple(attempts),
                budget_snapshot=budget_snapshot,
            )

        if total_invocations >= max_total_attempts:
            break

    raise ChainExecutionError(
        task_type=task_type,
        attempts=tuple(attempts),
        last_error=last_classified,
        original_exception=last_exc,
        all_models_unavailable=any_non_terminal_failure,
    )
