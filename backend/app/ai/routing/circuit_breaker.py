"""Process-local model circuit breaker and per-model RPM/TPM/RPD budget guardrails.

Design invariants:
- Circuit breakers are **task-specific**: ``(task_type, provider_id, model_id)`` so a
  failure mode on explanation does not needlessly disable classification.
- Local usage budgets are **shared across task types and InfraPulse projects**:
  ``(provider_quota_scope_id, provider_id, model_id)`` because upstream API quota is
  shared at the provider API project level (e.g. one Google AI Studio API project),
  never per InfraPulse project UUID.
- Zero model-specific quota values and zero permissive global defaults are hardcoded
  here. Every tracked model must have explicit ``rpm``, ``tpm``, and ``rpd`` limits
  supplied from environment configuration.

Limitation note: State is kept in-process (thread-safe via ``threading.Lock``) to avoid
introducing Redis, Celery, or extra external infrastructure. In a multi-worker or
multi-replica deployment, each worker maintains independent cooldown windows and local
budget counters. These counters are conservative client-side guardrails only — never
authoritative reflections of Google's shared project quota.
"""
from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from zoneinfo import ZoneInfo

from app.ai.routing.error_classifier import FailureCategory

TaskType = Literal["classification", "explanation"]
BreakerKey = tuple[TaskType, str, str]
BudgetKey = tuple[str, str, str]  # (provider_quota_scope_id, provider_id, model_id)

_PACIFIC_TZ = ZoneInfo("America/Los_Angeles")
_DEFAULT_QUOTA_SCOPE = "default"


class MissingModelQuotaError(ValueError):
    """Raised when a model has no explicit RPM/TPM/RPD budget configured."""


class QuotaLimitsLike(Protocol):
    """Structural protocol matching ``ModelQuotaBudget`` without circular imports."""

    @property
    def rpm(self) -> int: ...

    @property
    def tpm(self) -> int: ...

    @property
    def rpd(self) -> int: ...


@dataclass(frozen=True)
class ModelBudgetLimits:
    """Resolved positive RPM/TPM/RPD limits for one model."""

    rpm: int
    tpm: int
    rpd: int


@dataclass(frozen=True)
class BudgetReservation:
    """Handle for an atomically acquired local budget slot."""

    key: BudgetKey
    minute_ts: float
    day_key: str
    estimated_tokens: int


@dataclass(frozen=True)
class CircuitBreakerSnapshot:
    """Read-only status for a single (task_type, provider_id, model_id) circuit."""

    task_type: TaskType
    provider_id: str
    model_id: str
    is_open: bool
    reason: FailureCategory | None
    remaining_cooldown_seconds: float
    mark_daily_exhausted: bool


@dataclass
class _BreakerEntry:
    open_until_monotonic: float
    reason: FailureCategory
    mark_daily_exhausted: bool


@dataclass
class _BudgetEvent:
    ts: float
    tokens: int


def _normalize_scope(provider_quota_scope_id: str | None) -> str:
    cleaned = (provider_quota_scope_id or "").strip()
    return cleaned if cleaned else _DEFAULT_QUOTA_SCOPE


class ModelCircuitBreaker:
    """Task-scoped, model-specific circuit breaker preventing repeated quota hammering."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._entries: dict[BreakerKey, _BreakerEntry] = {}

    def is_open(
        self,
        *,
        task_type: TaskType,
        provider_id: str,
        model_id: str,
    ) -> bool:
        """Return True while the target model is inside its cooldown/reset window."""
        key: BreakerKey = (task_type, provider_id, model_id)
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return False
            if now >= entry.open_until_monotonic:
                del self._entries[key]
                return False
            return True

    def record_failure(
        self,
        *,
        task_type: TaskType,
        provider_id: str,
        model_id: str,
        category: FailureCategory,
        cooldown_seconds: float,
        mark_daily_exhausted: bool = False,
    ) -> None:
        """Open the circuit for a specific model/task if cooldown_seconds > 0."""
        if cooldown_seconds <= 0.0:
            return
        key: BreakerKey = (task_type, provider_id, model_id)
        until = self._clock() + cooldown_seconds
        with self._lock:
            existing = self._entries.get(key)
            if existing is not None and existing.open_until_monotonic > until:
                return
            self._entries[key] = _BreakerEntry(
                open_until_monotonic=until,
                reason=category,
                mark_daily_exhausted=mark_daily_exhausted,
            )

    def record_success(
        self,
        *,
        task_type: TaskType,
        provider_id: str,
        model_id: str,
    ) -> None:
        """Close the circuit on successful completion."""
        key: BreakerKey = (task_type, provider_id, model_id)
        with self._lock:
            self._entries.pop(key, None)

    def snapshot(
        self,
        *,
        task_type: TaskType,
        provider_id: str,
        model_id: str,
    ) -> CircuitBreakerSnapshot:
        """Inspect current circuit state for observability and tests."""
        key: BreakerKey = (task_type, provider_id, model_id)
        now = self._clock()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or now >= entry.open_until_monotonic:
                if entry is not None:
                    del self._entries[key]
                return CircuitBreakerSnapshot(
                    task_type=task_type,
                    provider_id=provider_id,
                    model_id=model_id,
                    is_open=False,
                    reason=None,
                    remaining_cooldown_seconds=0.0,
                    mark_daily_exhausted=False,
                )
            return CircuitBreakerSnapshot(
                task_type=task_type,
                provider_id=provider_id,
                model_id=model_id,
                is_open=True,
                reason=entry.reason,
                remaining_cooldown_seconds=max(0.0, entry.open_until_monotonic - now),
                mark_daily_exhausted=entry.mark_daily_exhausted,
            )


class LocalUsageBudgetTracker:
    """Shared ``(provider_quota_scope_id, provider_id, model_id)`` RPM/TPM + RPD guardrails.

    Refuses to silently assign permissive global defaults to unlisted models.
    Approximate client-side protection only — never authoritative Google quota.
    """

    def __init__(
        self,
        *,
        model_budgets: Mapping[str, QuotaLimitsLike | ModelBudgetLimits | Mapping[str, int]]
        | None = None,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
        wall_clock: Callable[[], datetime] | None = None,
    ) -> None:
        parsed: dict[str, ModelBudgetLimits] = {}
        if model_budgets:
            for model_id, cfg in model_budgets.items():
                key = model_id.strip()
                if not key:
                    continue
                if isinstance(cfg, Mapping):
                    parsed[key] = ModelBudgetLimits(
                        rpm=max(1, int(cfg["rpm"])),
                        tpm=max(1, int(cfg["tpm"])),
                        rpd=max(1, int(cfg["rpd"])),
                    )
                else:
                    parsed[key] = ModelBudgetLimits(
                        rpm=max(1, int(cfg.rpm)),
                        tpm=max(1, int(cfg.tpm)),
                        rpd=max(1, int(cfg.rpd)),
                    )
        self._model_budgets = parsed
        self._window = max(1.0, float(window_seconds))
        self._clock = clock
        self._wall_clock = wall_clock or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._minute_events: dict[BudgetKey, deque[_BudgetEvent]] = {}
        self._daily_counts: dict[BudgetKey, tuple[str, int]] = {}

    def has_budget(self, model_id: str) -> bool:
        """Return True only if ``model_id`` has an explicit RPM/TPM/RPD budget entry."""
        return model_id.strip() in self._model_budgets

    def limits_for(self, model_id: str) -> ModelBudgetLimits:
        """Return explicit RPM/TPM/RPD limits for ``model_id``; fail closed if unlisted."""
        cleaned = model_id.strip()
        limits = self._model_budgets.get(cleaned)
        if limits is None:
            raise MissingModelQuotaError(
                f"No explicit quota budget configured for model '{cleaned}'; "
                "refusing to apply permissive global defaults."
            )
        return limits

    def _current_day_key(self) -> str:
        now = self._wall_clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=UTC)
        return now.astimezone(_PACIFIC_TZ).strftime("%Y-%m-%d")

    def _prune_minute(self, key: BudgetKey, now: float) -> deque[_BudgetEvent]:
        dq = self._minute_events.setdefault(key, deque())
        cutoff = now - self._window
        while dq and dq[0].ts <= cutoff:
            dq.popleft()
        return dq

    def _daily_used(self, key: BudgetKey, day_key: str) -> int:
        entry = self._daily_counts.get(key)
        if entry is None or entry[0] != day_key:
            self._daily_counts[key] = (day_key, 0)
            return 0
        return entry[1]

    def _check_exhausted_dimension(
        self,
        *,
        key: BudgetKey,
        now: float,
        day_key: str,
        estimated_tokens: int,
    ) -> Literal["RPM", "TPM", "RPD"] | None:
        limits = self.limits_for(key[2])
        dq = self._prune_minute(key, now)
        if len(dq) >= limits.rpm:
            return "RPM"
        used_tokens = sum(ev.tokens for ev in dq)
        if used_tokens + max(0, estimated_tokens) > limits.tpm:
            return "TPM"
        daily_used = self._daily_used(key, day_key)
        if daily_used >= limits.rpd:
            return "RPD"
        return None

    def try_acquire(
        self,
        *,
        provider_id: str,
        model_id: str,
        provider_quota_scope_id: str | None = None,
        estimated_tokens: int = 0,
    ) -> tuple[BudgetReservation | None, Literal["RPM", "TPM", "RPD"] | None]:
        """Atomically check and reserve one shared RPM/TPM/RPD slot under lock."""
        key: BudgetKey = (
            _normalize_scope(provider_quota_scope_id),
            provider_id,
            model_id.strip(),
        )
        est = max(0, int(estimated_tokens))
        now = self._clock()
        day_key = self._current_day_key()
        with self._lock:
            exhausted = self._check_exhausted_dimension(
                key=key,
                now=now,
                day_key=day_key,
                estimated_tokens=est,
            )
            if exhausted is not None:
                return None, exhausted
            dq = self._minute_events[key]
            dq.append(_BudgetEvent(ts=now, tokens=est))
            cur_day, cur_count = self._daily_counts[key]
            self._daily_counts[key] = (cur_day, cur_count + 1)
            return (
                BudgetReservation(
                    key=key,
                    minute_ts=now,
                    day_key=day_key,
                    estimated_tokens=est,
                ),
                None,
            )

    def reconcile_tokens(self, reservation: BudgetReservation, actual_tokens: int) -> None:
        """Adjust the reserved token estimate to the actual provider-reported count."""
        actual = max(0, int(actual_tokens))
        if actual <= 0:
            return
        with self._lock:
            dq = self._minute_events.get(reservation.key)
            if not dq:
                return
            for ev in reversed(dq):
                if ev.ts == reservation.minute_ts and ev.tokens == reservation.estimated_tokens:
                    ev.tokens = actual
                    return

    def allow(
        self,
        *,
        provider_id: str = "",
        model_id: str,
        provider_quota_scope_id: str | None = None,
        estimated_tokens: int = 0,
    ) -> bool:
        """Return True if a call fits inside the model's shared local RPM/TPM/RPD budget."""
        key: BudgetKey = (
            _normalize_scope(provider_quota_scope_id),
            provider_id,
            model_id.strip(),
        )
        now = self._clock()
        day_key = self._current_day_key()
        with self._lock:
            return (
                self._check_exhausted_dimension(
                    key=key,
                    now=now,
                    day_key=day_key,
                    estimated_tokens=max(0, estimated_tokens),
                )
                is None
            )

    def record(
        self,
        *,
        provider_id: str = "",
        model_id: str,
        provider_quota_scope_id: str | None = None,
        tokens: int = 0,
    ) -> None:
        """Record one request and token count against the shared local RPM/TPM/RPD windows."""
        # Validate explicit budget exists before recording usage.
        self.limits_for(model_id)
        key: BudgetKey = (
            _normalize_scope(provider_quota_scope_id),
            provider_id,
            model_id.strip(),
        )
        now = self._clock()
        day_key = self._current_day_key()
        with self._lock:
            dq = self._prune_minute(key, now)
            dq.append(_BudgetEvent(ts=now, tokens=max(0, int(tokens))))
            daily_used = self._daily_used(key, day_key)
            self._daily_counts[key] = (day_key, daily_used + 1)

    def snapshot(
        self,
        *,
        provider_id: str = "",
        model_id: str,
        provider_quota_scope_id: str | None = None,
    ) -> dict[str, int]:
        """Return approximate local window counters and configured limits for auditability."""
        key: BudgetKey = (
            _normalize_scope(provider_quota_scope_id),
            provider_id,
            model_id.strip(),
        )
        limits = self.limits_for(model_id)
        now = self._clock()
        day_key = self._current_day_key()
        with self._lock:
            dq = self._prune_minute(key, now)
            daily_used = self._daily_used(key, day_key)
            return {
                "requests_in_window": len(dq),
                "max_requests_per_minute": limits.rpm,
                "tokens_in_window": sum(ev.tokens for ev in dq),
                "max_tokens_per_minute": limits.tpm,
                "requests_today": daily_used,
                "max_requests_per_day": limits.rpd,
            }
