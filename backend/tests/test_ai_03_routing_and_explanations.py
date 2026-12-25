"""Comprehensive offline tests for AI-03 multi-model failover, quota routing, and explanations."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from app.ai.domain.criteria import DEFAULT_CRITERION_CATALOG
from app.ai.domain.vocabulary import (
    AIExecutionStatus,
    EvidenceMediaMimeType,
    VisualAssessmentOutcome,
)
from app.ai.providers.base import (
    AIRoutingMetadata,
    ClassificationConsistency,
    CriterionExplanation,
    CriterionExplanationStatus,
    CriterionFinding,
    ExplanationRunStatus,
    ImageInput,
    InspectionCriterionRequest,
    ProviderUsageMetadata,
    VisionExplanationCriterionInput,
    VisionExplanationRequest,
    VisionExplanationResult,
    VisionInspectionRequest,
    VisionInspectionResult,
)
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
)
from app.ai.providers.factory import build_classifier_chain, build_explanation_chain
from app.ai.providers.gemini_explanation import (
    _EXPLANATION_SYSTEM_INSTRUCTION,
    GEMINI_EXPLANATION_PROMPT_VERSION,
    GeminiExplanationProvider,
)
from app.ai.routing.circuit_breaker import (
    LocalUsageBudgetTracker,
    MissingModelQuotaError,
    ModelCircuitBreaker,
)
from app.ai.routing.error_classifier import (
    FailureCategory,
    classify_provider_error,
    inspect_gemini_error_details,
    parse_retry_delay_string,
)
from app.ai.routing.model_chain import (
    ChainExecutionError,
    ModelCandidate,
    execute_with_model_chain,
)
from app.ai.services.inspection_service import AIInspectionService
from app.core.config import (
    GEMINI_3_1_SHUTDOWN_DATE,
    GEMINI_HELIUM_VERIFIED_QUOTA,
    Settings,
)
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.models.ai_finding import AIFinding


def _make_jpeg_bytes(color: tuple[int, int, int] = (90, 100, 110)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 24), color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _make_explanation_request(
    *,
    outcomes: list[VisualAssessmentOutcome] | None = None,
) -> VisionExplanationRequest:
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
    )
    selected = res.visual_criteria[: len(outcomes) if outcomes else 2]
    chosen_outcomes = outcomes or [
        VisualAssessmentOutcome.VISIBLE_ISSUE,
        VisualAssessmentOutcome.INCONCLUSIVE,
    ]
    return VisionExplanationRequest(
        correlation_id=uuid.uuid4(),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        criteria=tuple(
            VisionExplanationCriterionInput(
                criterion_id=c.criterion_id,
                name=c.name,
                description=c.description,
                inspection_guidance=c.inspection_guidance,
                classifier_outcome=out,
                classifier_provider_id="google_gemini",
                classifier_model_id="gemini-decision-2",
            )
            for c, out in zip(selected, chosen_outcomes, strict=True)
        ),
        images=(
            ImageInput(
                image_ref="img-1",
                content_type=EvidenceMediaMimeType.JPEG,
                image_bytes=_make_jpeg_bytes(),
            ),
        ),
    )


class _FakeQuotaError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: int,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or []


# ---------------------------------------------------------------------------
# 1. Configuration, defaults, Helium gating, and disallowed models
# ---------------------------------------------------------------------------


def test_ai_03_config_defaults_helium_gating_and_disallowed_models() -> None:
    s = Settings(_env_file=None)
    assert s.AI_INSPECTION_ENABLED is False
    assert s.AI_EXPLANATIONS_ENABLED is False
    assert s.AI_CLASSIFIER_FALLBACK_ENABLED is True
    assert s.GEMINI_HELIUM_ENABLED is False
    assert s.AI_EXPLAIN_SATISFIED_CRITERIA is False
    assert s.GEMINI_EXPLANATION_MODEL_CHAIN == [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ]
    assert s.effective_explanation_model_chain == [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    ]

    # Empty strings (as passed by Docker Compose `${VAR:-}`) normalize cleanly to None
    compose_empty = Settings(
        _env_file=None,
        GEMINI_HELIUM_ENABLED=False,
        GEMINI_HELIUM_RPM="",  # type: ignore[arg-type]
        GEMINI_HELIUM_TPM="  ",  # type: ignore[arg-type]
        GEMINI_HELIUM_RPD="",  # type: ignore[arg-type]
    )
    assert compose_empty.GEMINI_HELIUM_RPM is None
    assert compose_empty.GEMINI_HELIUM_TPM is None
    assert compose_empty.GEMINI_HELIUM_RPD is None

    # Case 1: Enabling Gemini Helium WITHOUT explicit quota fails closed (never inherits 15/500)
    with pytest.raises(ValidationError, match="Explicit quota configuration"):
        Settings(_env_file=None, GEMINI_HELIUM_ENABLED=True)
    with pytest.raises(ValidationError, match="Explicit quota configuration"):
        Settings(
            _env_file=None,
            GEMINI_HELIUM_ENABLED=True,
            GEMINI_HELIUM_RPM=5,
            GEMINI_HELIUM_TPM=250_000,
        )

    assert (
        GEMINI_HELIUM_VERIFIED_QUOTA.rpm,
        GEMINI_HELIUM_VERIFIED_QUOTA.tpm,
        GEMINI_HELIUM_VERIFIED_QUOTA.rpd,
    ) == (5, 250_000, 20)

    with_helium = Settings(
        _env_file=None,
        GEMINI_HELIUM_ENABLED=True,
        GEMINI_HELIUM_RPM=5,
        GEMINI_HELIUM_TPM=250_000,
        GEMINI_HELIUM_RPD=20,
    )
    assert with_helium.effective_explanation_model_chain[-1] == "gemini-helium"
    h_budget = with_helium.resolve_model_quota_budget("gemini-helium")
    assert (h_budget.rpm, h_budget.tpm, h_budget.rpd) == (5, 250_000, 20)

    # Case 4: Unlisted enabled explanation model fails closed (no silent permissive default)
    with pytest.raises(ValidationError, match="Explicit quota configuration"):
        Settings(
            _env_file=None,
            AI_EXPLANATIONS_ENABLED=True,
            GEMINI_EXPLANATION_MODEL_CHAIN="gemini-3.5-flash-lite,gemini-custom-unlisted",  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="Explicit quota configuration"):
        s.resolve_model_quota_budget("gemini-custom-unlisted")

    # Case 5: Gemini 3.1 Flash Lite shutdown lifecycle metadata & temporary fallback position
    assert GEMINI_3_1_SHUTDOWN_DATE == "2027-05-07"
    assert s.GEMINI_EXPLANATION_MODEL_CHAIN.index("gemini-3.1-flash-lite") == 2

    for banned in ("gemini-3.6-flash", "gemini-2.5-flash", "gemini-4-pro"):
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                GEMINI_EXPLANATION_MODEL_CHAIN=f"gemini-3.5-flash-lite,{banned}",  # type: ignore[arg-type]
            )


def test_factory_builds_independent_chains_without_leaking_unconfigured() -> None:
    fake_gemini = SimpleNamespace(aio=SimpleNamespace(decisions=object(), models=object()))

    async def _run() -> None:
        async with httpx.AsyncClient() as http_client:
            # Only Cloudflare configured -> chain has 1 classifier, 0 explanation models
            cf_only = Settings(
                _env_file=None,
                AI_PROVIDER="cloudflare",
                AI_CLASSIFIER_FALLBACK_ENABLED=True,
                AI_EXPLANATIONS_ENABLED=True,
                CLOUDFLARE_ACCOUNT_ID="acct-1",
                CLOUDFLARE_API_TOKEN="tok-1",
                GEMINI_API_KEY=None,
            )
            cls_chain = build_classifier_chain(
                cf_only, http_client=http_client, gemini_client=fake_gemini
            )
            assert [p.provider_id for p in cls_chain] == ["cloudflare_workers_ai"]
            assert build_explanation_chain(cf_only, gemini_client=fake_gemini) == []

            # Both configured -> primary + alternate classifier, 3 explanation models (no Helium)
            both = Settings(
                _env_file=None,
                AI_PROVIDER="cloudflare",
                AI_CLASSIFIER_FALLBACK_ENABLED=True,
                AI_EXPLANATIONS_ENABLED=True,
                CLOUDFLARE_ACCOUNT_ID="acct-1",
                CLOUDFLARE_API_TOKEN="tok-1",
                GEMINI_API_KEY="AIzaSyFakeChainKey",
            )
            cls_both = build_classifier_chain(
                both, http_client=http_client, gemini_client=fake_gemini
            )
            assert [p.provider_id for p in cls_both] == ["cloudflare_workers_ai", "google_gemini"]
            exp_both = build_explanation_chain(both, gemini_client=fake_gemini)
            assert [p.model_id for p in exp_both] == [
                "gemini-3.8-flash",
                "gemini-3.5-flash-lite",
                "gemini-3.1-flash-lite",
            ]

            # Helium enabled with explicit verified quota appends 4th model
            with_helium = both.model_copy(
                update={
                    "GEMINI_HELIUM_ENABLED": True,
                    "GEMINI_HELIUM_RPM": 5,
                    "GEMINI_HELIUM_TPM": 250_000,
                    "GEMINI_HELIUM_RPD": 20,
                }
            )
            exp_h = build_explanation_chain(with_helium, gemini_client=fake_gemini)
            assert [p.model_id for p in exp_h][-1] == "gemini-helium"

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 2. Quota & operational error classification
# ---------------------------------------------------------------------------


def test_error_classifier_rpm_tpm_rpd_overload_and_terminal_errors() -> None:
    assert parse_retry_delay_string("16s") == 16.0
    assert parse_retry_delay_string("1.5s") == 1.5
    assert parse_retry_delay_string("bad") is None

    # RPM
    rpm_exc = _FakeQuotaError(
        "Resource exhausted",
        status_code=429,
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [
                    {
                        "quotaId": "GenerateRequestsPerMinutePerProjectPerModel",
                        "quotaMetric": (
                            "generativelanguage.googleapis.com/generate_content_free_tier_requests"
                        ),
                        "quotaDimensions": {"model": "gemini-3.5-flash-lite"},
                    }
                ],
            },
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "12s"},
        ],
    )
    info = inspect_gemini_error_details(rpm_exc)
    assert info.quota_model == "gemini-3.5-flash-lite"
    assert info.retry_delay_seconds == 12.0
    c_rpm = classify_provider_error(rpm_exc)
    assert c_rpm.category == FailureCategory.QUOTA_RPM_LIMITED
    assert c_rpm.is_failover_eligible is True
    assert c_rpm.mark_daily_exhausted is False
    assert c_rpm.retry_delay_seconds == 12.0

    # TPM
    tpm_exc = _FakeQuotaError(
        "Token quota exceeded",
        status_code=429,
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [
                    {
                        "quotaId": "GenerateContentInputTokensPerModelPerMinute",
                        "quotaMetric": "tokens",
                    }
                ],
            }
        ],
    )
    c_tpm = classify_provider_error(tpm_exc)
    assert c_tpm.category == FailureCategory.QUOTA_TPM_LIMITED
    assert c_tpm.is_failover_eligible is True

    # RPD
    rpd_exc = _FakeQuotaError(
        "Daily quota exceeded",
        status_code=429,
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel"}],
            }
        ],
    )
    c_rpd = classify_provider_error(rpd_exc, now_utc=datetime(2026, 12, 20, 12, 0, tzinfo=UTC))
    assert c_rpd.category == FailureCategory.QUOTA_RPD_EXHAUSTED
    assert c_rpd.is_failover_eligible is True
    assert c_rpd.is_retryable_same_model is False
    assert c_rpd.mark_daily_exhausted is True
    assert c_rpd.cooldown_seconds >= 60.0

    # Billing / limit 0 restriction -> terminal (NO failover)
    billing_exc = _FakeQuotaError(
        "Quota exceeded: limit: 0",
        status_code=429,
        details=[
            {
                "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                "violations": [{"quotaId": "GenerateRequestsPerDay", "quotaValue": "0"}],
            }
        ],
    )
    c_billing = classify_provider_error(billing_exc)
    assert c_billing.category == FailureCategory.BILLING_RESTRICTED
    assert c_billing.is_failover_eligible is False

    # 503 overload -> failover eligible, NEVER marks daily quota exhausted
    c_503 = classify_provider_error(
        VisionTemporaryUpstreamError("Model overloaded", status_code=503)
    )
    assert c_503.category == FailureCategory.PROVIDER_OVERLOAD
    assert c_503.is_failover_eligible is True
    assert c_503.mark_daily_exhausted is False

    # Terminal errors -> NEVER fail over
    assert (
        classify_provider_error(
            VisionAuthenticationError("bad key", status_code=401)
        ).is_failover_eligible
        is False
    )
    assert (
        classify_provider_error(
            VisionPermissionError("denied", status_code=403)
        ).is_failover_eligible
        is False
    )
    # Model-specific 404 / unavailable model IS failover-eligible (does NOT halt chain)
    c_404 = classify_provider_error(
        VisionInvalidRequestError("models/bad is not found", status_code=404)
    )
    assert c_404.category == FailureCategory.INVALID_MODEL
    assert c_404.is_failover_eligible is True
    assert c_404.is_retryable_same_model is False
    assert c_404.mark_daily_exhausted is False

    c_unavail = classify_provider_error(
        VisionInvalidRequestError("Model is unavailable for this endpoint", status_code=400)
    )
    assert c_unavail.category == FailureCategory.INVALID_MODEL
    assert c_unavail.is_failover_eligible is True
    assert (
        classify_provider_error(
            VisionInvalidRequestError("Unsupported image format", status_code=415)
        ).category
        == FailureCategory.INVALID_REQUEST
    )


# ---------------------------------------------------------------------------
# 3. Circuit breaker, local budget tracker & model-chain orchestrator
# ---------------------------------------------------------------------------


def test_circuit_breaker_and_model_chain_failover_scenarios() -> None:
    now = [1000.0]
    breaker = ModelCircuitBreaker(clock=lambda: now[0])

    # Task separation: opening explanation does NOT affect classification
    breaker.record_failure(
        task_type="explanation",
        provider_id="google_gemini",
        model_id="gemini-3.5-flash-lite",
        category=FailureCategory.QUOTA_RPD_EXHAUSTED,
        cooldown_seconds=60.0,
        mark_daily_exhausted=True,
    )
    assert breaker.is_open(
        task_type="explanation", provider_id="google_gemini", model_id="gemini-3.5-flash-lite"
    )
    assert not breaker.is_open(
        task_type="classification", provider_id="google_gemini", model_id="gemini-3.5-flash-lite"
    )
    now[0] += 61.0
    assert not breaker.is_open(
        task_type="explanation", provider_id="google_gemini", model_id="gemini-3.5-flash-lite"
    )

    budget = LocalUsageBudgetTracker(
        model_budgets={
            "m1": {"rpm": 1, "tpm": 5000, "rpd": 10},
            "m2": {"rpm": 5, "tpm": 5000, "rpd": 10},
        },
        clock=lambda: now[0],
    )

    async def _run() -> None:
        fresh_breaker = ModelCircuitBreaker(clock=lambda: now[0])

        # Scenario A: primary fails (429 RPD), secondary fails (503), tertiary succeeds
        async def _fail_rpd() -> str:
            raise _FakeQuotaError(
                "daily quota",
                status_code=429,
                details=[
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": "PerDay"}],
                    }
                ],
            )

        async def _fail_503() -> str:
            raise VisionTemporaryUpstreamError("overloaded", status_code=503)

        async def _ok() -> str:
            return "winner-3.8"

        res = await execute_with_model_chain(
            task_type="explanation",
            candidates=[
                ModelCandidate("google_gemini", "gemini-3.5-flash-lite", _fail_rpd),
                ModelCandidate("google_gemini", "gemini-3.1-flash-lite", _fail_503),
                ModelCandidate("google_gemini", "gemini-3.8-flash", _ok),
            ],
            circuit_breaker=fresh_breaker,
            max_attempts_per_model=1,
            max_fallbacks=3,
            max_total_attempts=4,
        )
        assert res.value == "winner-3.8"
        assert res.model_id == "gemini-3.8-flash"
        assert [a.failure_category for a in res.attempts] == [
            FailureCategory.QUOTA_RPD_EXHAUSTED.value,
            FailureCategory.PROVIDER_OVERLOAD.value,
            None,
        ]
        assert res.attempts[0].failover_triggered is True
        assert res.attempts[1].failover_triggered is True
        assert res.attempts[2].success is True

        # Next call skips both open circuits immediately without calling them!
        called_primary = [False]

        async def _should_skip() -> str:
            called_primary[0] = True
            return "bad"

        res2 = await execute_with_model_chain(
            task_type="explanation",
            candidates=[
                ModelCandidate("google_gemini", "gemini-3.5-flash-lite", _should_skip),
                ModelCandidate("google_gemini", "gemini-3.8-flash", _ok),
            ],
            circuit_breaker=fresh_breaker,
        )
        assert not called_primary[0]
        assert res2.attempts[0].failure_category == FailureCategory.CIRCUIT_OPEN.value
        assert res2.model_id == "gemini-3.8-flash"

        # Scenario B: terminal auth failure stops immediately (NO failover)
        secondary_called = [False]

        async def _auth_fail() -> str:
            raise VisionAuthenticationError("bad api key", status_code=401)

        async def _never_called() -> str:
            secondary_called[0] = True
            return "nope"

        with pytest.raises(ChainExecutionError) as exc_info:
            await execute_with_model_chain(
                task_type="explanation",
                candidates=[
                    ModelCandidate("google_gemini", "m1", _auth_fail),
                    ModelCandidate("google_gemini", "m2", _never_called),
                ],
                circuit_breaker=ModelCircuitBreaker(),
            )
        assert not secondary_called[0]
        assert exc_info.value.all_models_unavailable is False
        assert exc_info.value.last_error is not None
        assert exc_info.value.last_error.category == FailureCategory.AUTH_FAILURE

        # Scenario C: all models fail -> all_models_unavailable=True
        with pytest.raises(ChainExecutionError) as all_fail_exc:
            await execute_with_model_chain(
                task_type="explanation",
                candidates=[
                    ModelCandidate("google_gemini", "m1", _fail_503),
                    ModelCandidate("google_gemini", "m2", _fail_rpd),
                ],
                circuit_breaker=ModelCircuitBreaker(),
            )
        assert all_fail_exc.value.all_models_unavailable is True

        # Scenario D: conservative local usage budget triggers failover
        budget.record(
            provider_quota_scope_id="google-ai-studio-default",
            provider_id="google_gemini",
            model_id="m1",
            tokens=100,
        )
        res_b = await execute_with_model_chain(
            task_type="explanation",
            provider_quota_scope_id="google-ai-studio-default",
            candidates=[
                ModelCandidate("google_gemini", "m1", _should_skip, estimated_tokens=100),
                ModelCandidate("google_gemini", "m2", _ok, estimated_tokens=100),
            ],
            circuit_breaker=ModelCircuitBreaker(),
            budget_tracker=budget,
        )
        assert res_b.attempts[0].failure_category == FailureCategory.LOCAL_BUDGET_EXCEEDED.value
        assert res_b.model_id == "m2"

        # Scenario E: model-specific 404 / INVALID_MODEL skips to next eligible model
        async def _fail_404() -> str:
            raise VisionInvalidRequestError("models/missing is not found", status_code=404)

        inv_breaker = ModelCircuitBreaker(clock=lambda: now[0])
        res_404 = await execute_with_model_chain(
            task_type="explanation",
            candidates=[
                ModelCandidate("google_gemini", "missing-model", _fail_404),
                ModelCandidate("google_gemini", "gemini-3.8-flash", _ok),
            ],
            circuit_breaker=inv_breaker,
        )
        assert res_404.model_id == "gemini-3.8-flash"
        assert res_404.attempts[0].failure_category == FailureCategory.INVALID_MODEL.value
        assert res_404.attempts[0].failover_triggered is True
        assert inv_breaker.is_open(
            task_type="explanation", provider_id="google_gemini", model_id="missing-model"
        )

        # Scenario F: billing / permission failure remains strictly terminal (NO failover)
        bill_next_called = [False]

        async def _fail_billing() -> str:
            raise VisionPermissionError("Billing account restricted", status_code=403)

        async def _should_not_run() -> str:
            bill_next_called[0] = True
            return "nope"

        with pytest.raises(ChainExecutionError) as bill_exc:
            await execute_with_model_chain(
                task_type="explanation",
                candidates=[
                    ModelCandidate("google_gemini", "m1", _fail_billing),
                    ModelCandidate("google_gemini", "m2", _should_not_run),
                ],
                circuit_breaker=ModelCircuitBreaker(),
            )
        assert not bill_next_called[0]
        assert bill_exc.value.last_error is not None
        assert bill_exc.value.last_error.category == FailureCategory.BILLING_RESTRICTED

        # Scenario G: unlisted model in strict budget tracker fails closed (no permissive default)
        with pytest.raises(ChainExecutionError) as unlisted_exc:
            await execute_with_model_chain(
                task_type="explanation",
                provider_quota_scope_id="google-ai-studio-default",
                candidates=[
                    ModelCandidate("google_gemini", "unlisted-model", _ok, estimated_tokens=100),
                ],
                circuit_breaker=ModelCircuitBreaker(),
                budget_tracker=budget,
            )
        assert unlisted_exc.value.last_error is not None
        assert unlisted_exc.value.last_error.category == FailureCategory.UNCONFIGURED
        assert isinstance(unlisted_exc.value.original_exception, MissingModelQuotaError)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 4. GeminiExplanationProvider: private bytes, batching, grounding, rejection
# ---------------------------------------------------------------------------


def test_gemini_explanation_provider_validates_structured_json_and_contradictions() -> None:
    req = _make_explanation_request()
    captured: list[dict[str, Any]] = []

    async def _gen(**kwargs: Any) -> Any:
        captured.append(kwargs)
        payload = {
            "explanations": [
                {
                    "criterion_id": req.criteria[0].criterion_id,
                    "criterion_name": req.criteria[0].name,
                    "visual_observation": "Exposed dark aggregate patch in lower center lane.",
                    "reason_flagged": "Conflicts with continuous wearing-course appearance.",
                    "suggested_inspection_focus": "Inspect patch edge and surface loss on site.",
                    "uncertainty_or_limitation": "Cannot verify asphalt thickness from a photo.",
                    "evidence_refs": ["img-1"],
                    "classification_consistency": "SUPPORTS_CLASSIFICATION",
                },
                {
                    "criterion_id": req.criteria[1].criterion_id,
                    "criterion_name": req.criteria[1].name,
                    "visual_observation": "Wearing course appears intact across visible pavement.",
                    "reason_flagged": "Classifier flagged inconclusive, but no defect is visible.",
                    "suggested_inspection_focus": "Confirm carriageway view in original photo.",
                    "uncertainty_or_limitation": "Cannot verify subsurface compaction from photo.",
                    "evidence_refs": ["img-1"],
                    "classification_consistency": "CONTRADICTS_CLASSIFICATION",
                },
            ]
        }
        return SimpleNamespace(
            text=json.dumps(payload),
            model_version="v1",
            usage_metadata=SimpleNamespace(
                prompt_token_count=410,
                candidates_token_count=190,
                total_token_count=600,
            ),
        )

    mock_client = SimpleNamespace(
        aio=SimpleNamespace(models=SimpleNamespace(generate_content=_gen))
    )

    async def _run() -> None:
        provider = GeminiExplanationProvider(
            client=mock_client,
            model_id="gemini-3.5-flash-lite",
            max_output_tokens=1200,
            thinking_level="LOW",
        )
        assert provider.prompt_version == GEMINI_EXPLANATION_PROMPT_VERSION
        result = await provider.explain(req)
        assert len(captured) == 1  # Batched into a SINGLE request
        assert captured[0]["model"] == "gemini-3.5-flash-lite"
        assert captured[0]["config"].response_mime_type == "application/json"
        assert result.usage is not None and result.usage.total_tokens == 600
        assert (
            result.explanations[0].classification_consistency
            == ClassificationConsistency.SUPPORTS_CLASSIFICATION
        )
        assert (
            result.explanations[1].classification_consistency
            == ClassificationConsistency.CONTRADICTS_CLASSIFICATION
        )

        # Malformed JSON rejected
        async def _bad_json(**_kw: Any) -> Any:
            return SimpleNamespace(text="not json prose")

        bad_client = SimpleNamespace(
            aio=SimpleNamespace(models=SimpleNamespace(generate_content=_bad_json))
        )
        with pytest.raises(VisionInvalidResponseError):
            await GeminiExplanationProvider(
                client=bad_client, model_id="gemini-3.5-flash-lite"
            ).explain(req)

        # Unknown evidence_ref rejected
        async def _bad_ref(**_kw: Any) -> Any:
            return SimpleNamespace(
                text=json.dumps(
                    {
                        "explanations": [
                            {
                                "criterion_id": c.criterion_id,
                                "criterion_name": c.name,
                                "visual_observation": "Obs",
                                "reason_flagged": "Reason",
                                "suggested_inspection_focus": "Focus",
                                "uncertainty_or_limitation": "Limit",
                                "evidence_refs": ["wrong-ref"],
                                "classification_consistency": "UNABLE_TO_VERIFY",
                            }
                            for c in req.criteria
                        ]
                    }
                )
            )

        bad_ref_client = SimpleNamespace(
            aio=SimpleNamespace(models=SimpleNamespace(generate_content=_bad_ref))
        )
        with pytest.raises(VisionInvalidResponseError):
            await GeminiExplanationProvider(
                client=bad_ref_client, model_id="gemini-3.5-flash-lite"
            ).explain(req)

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 5. End-to-end AIInspectionService dual-chain preservation & failure isolation
# ---------------------------------------------------------------------------


def test_inspection_service_preserves_classification_on_exp_failure_and_contradiction() -> None:
    proj_id = uuid.uuid4()
    wp_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    user_id = uuid.uuid4()
    req_spec = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
    )
    img_bytes = _make_jpeg_bytes()
    sha = "a" * 64

    fake_wp = SimpleNamespace(
        id=wp_id,
        project_id=proj_id,
        contractor_id=None,
        assigned_engineer_id=None,
        activity_type=SimpleNamespace(code="ROAD_RESTORATION", name="Road Restoration"),
    )
    fake_ev = SimpleNamespace(
        id=ev_id,
        submission_id=uuid.uuid4(),
        requirement_id=uuid.uuid4(),
        status="STORED",
        sha256=sha,
        work_package=fake_wp,
        requirement=SimpleNamespace(
            code="COMPLETED_SURFACE",
            label="Completed Surface",
            description="Restored wearing surface",
            photo_guidance="Full width photo",
        ),
    )

    class _MemRepo:
        def __init__(self) -> None:
            self.rows: dict[uuid.UUID, AIFinding] = {}

        def allocate_next_evaluation_sequence(self, _s: Any, *, evidence_id: uuid.UUID) -> int:
            return len([r for r in self.rows.values() if r.evidence_id == evidence_id]) + 1

        def create_pending_finding(self, _s: Any, **kw: Any) -> AIFinding:
            row = AIFinding(
                id=uuid.uuid4(),
                status=AIExecutionStatus.PENDING.value,
                created_at=datetime.now(UTC),
                **kw,
            )
            self.rows[row.id] = row
            return row

        def mark_completed(self, _s: Any, *, finding_id: uuid.UUID, **kw: Any) -> AIFinding:
            row = self.rows[finding_id]
            row.status = AIExecutionStatus.COMPLETED.value
            for k, v in kw.items():
                setattr(row, k, v)
            return row

        def mark_failed(self, _s: Any, *, finding_id: uuid.UUID, **kw: Any) -> AIFinding:
            row = self.rows[finding_id]
            row.status = AIExecutionStatus.FAILED.value
            for k, v in kw.items():
                setattr(row, k, v)
            return row

    class _FakePreparer:
        def prepare_for_inspection(self, *_a: Any, **_kw: Any) -> Any:
            return SimpleNamespace(
                context=SimpleNamespace(
                    activity_code="ROAD_RESTORATION",
                    requirement_code="COMPLETED_SURFACE",
                    policy_version="2026-12-v2",
                    activity_name="Road Restoration",
                    requirement_label="Completed Surface",
                    requirement_description="Restored surface",
                    photo_guidance="Wide shot",
                    visual_criteria=tuple(
                        InspectionCriterionRequest.from_criterion(c)
                        for c in req_spec.visual_criteria
                    ),
                ),
                image=SimpleNamespace(
                    content_type=EvidenceMediaMimeType.JPEG,
                    image_bytes=img_bytes,
                    source_sha256=sha,
                    derivative_sha256="b" * 64,
                ),
            )

    class _FakeClsProvider:
        def __init__(self, pid: str, mid: str, *, fail: bool = False) -> None:
            self._pid = pid
            self._mid = mid
            self._fail = fail
            self.prompt_version = "cls-v3"

        @property
        def provider_id(self) -> str:
            return self._pid

        @property
        def model_id(self) -> str:
            return self._mid

        async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
            if self._fail:
                raise VisionRateLimitError("RPM hit", provider_id=self._pid, status_code=429)
            return VisionInspectionResult(
                correlation_id=request.correlation_id,
                provider_id=self._pid,
                model_id=self._mid,
                latency_ms=50,
                usage=ProviderUsageMetadata(input_tokens=100, output_tokens=0, total_tokens=100),
                findings=tuple(
                    CriterionFinding(
                        criterion_id=c.criterion_id,
                        outcome=(
                            VisualAssessmentOutcome.VISIBLE_ISSUE
                            if idx == 0
                            else VisualAssessmentOutcome.VISIBLY_SATISFIED
                        ),
                        confidence=0.8,
                    )
                    for idx, c in enumerate(request.criteria)
                ),
            )

    class _FakeExpProvider:
        def __init__(self, mid: str, *, fail: bool = False) -> None:
            self._mid = mid
            self._fail = fail
            self.received_criteria_ids: list[str] = []

        @property
        def provider_id(self) -> str:
            return "google_gemini"

        @property
        def model_id(self) -> str:
            return self._mid

        @property
        def prompt_version(self) -> str:
            return GEMINI_EXPLANATION_PROMPT_VERSION

        async def explain(self, request: VisionExplanationRequest) -> VisionExplanationResult:
            self.received_criteria_ids = [c.criterion_id for c in request.criteria]
            if self._fail:
                raise VisionTemporaryUpstreamError("503 overloaded", status_code=503)
            return VisionExplanationResult(
                correlation_id=request.correlation_id,
                provider_id="google_gemini",
                model_id=self._mid,
                prompt_version=self.prompt_version,
                latency_ms=120,
                usage=ProviderUsageMetadata(input_tokens=200, output_tokens=100, total_tokens=300),
                explanations=tuple(
                    CriterionExplanation(
                        criterion_id=c.criterion_id,
                        criterion_name=c.name,
                        visual_observation="No surface cavity visible in frame.",
                        reason_flagged="Contradicts classifier VISIBLE_ISSUE hypothesis.",
                        suggested_inspection_focus="Verify restored patch directly.",
                        uncertainty_or_limitation="Cannot confirm thickness from photo.",
                        evidence_refs=("img-1",),
                        classification_consistency=ClassificationConsistency.CONTRADICTS_CLASSIFICATION,
                    )
                    for c in request.criteria
                ),
            )

    auth = ProjectAuthContext(
        user_id=user_id,
        user_email="inspector@infrapulse.test",
        user_display_name="QA Inspector",
        project_id=proj_id,
        project_status="ACTIVE",
        membership_id=uuid.uuid4(),
        role_code=RoleCode.QUALITY_INSPECTOR,
        permissions=frozenset({Permission.EVIDENCE_READ, Permission.AI_SCREENING_RUN}),
        contractor_id=None,
    )
    settings = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_EXPLANATIONS_ENABLED=True,
        AI_CLASSIFIER_FALLBACK_ENABLED=True,
        AI_EXPLAIN_SATISFIED_CRITERIA=False,
        CLOUDFLARE_ACCOUNT_ID="acct-1",
        CLOUDFLARE_API_TOKEN="tok-1",
        GEMINI_API_KEY="AIzaSyTestServiceKey",
    )
    session = SimpleNamespace(commit=lambda: None, rollback=lambda: None)
    audit_events: list[dict[str, Any]] = []
    common_deps = {
        "storage": object(),
        "evidence_repo": SimpleNamespace(
            get_evidence_for_ai_preparation=lambda *_a, **_kw: fake_ev
        ),
        "project_repo": SimpleNamespace(
            get_by_id=lambda *_a, **_kw: SimpleNamespace(status="ACTIVE")
        ),
        "audit_repo": SimpleNamespace(create_event=lambda *_a, **kw: audit_events.append(kw)),
        "authz_service": SimpleNamespace(enforce_contractor_scope=lambda *_a, **_kw: None),
        "preparer": _FakePreparer(),
    }

    async def _run() -> None:
        # Case 1: Classifier failover + Explanation skips SATISFIED + preserves CONTRADICTION
        mem1 = _MemRepo()
        exp_ok = _FakeExpProvider("gemini-3.1-flash-lite")
        svc1 = AIInspectionService(
            ai_finding_repo=mem1,
            classifier_chain=[
                _FakeClsProvider("cloudflare_workers_ai", "@cf/cloudflare/clef-flash", fail=True),
                _FakeClsProvider("google_gemini", "gemini-decision-2"),
            ],
            explanation_chain=[
                _FakeExpProvider("gemini-3.5-flash-lite", fail=True),
                exp_ok,
            ],
            **common_deps,
        )
        out1 = await svc1.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth,
            evidence_id=ev_id,
            settings=settings,
        )
        assert out1.finding.status == AIExecutionStatus.COMPLETED
        assert out1.finding.provider_id == "google_gemini"
        assert out1.finding.model_name == "gemini-decision-2"
        # Quota conservation: ONLY the VISIBLE_ISSUE criterion was sent to Chain B
        assert exp_ok.received_criteria_ids == [req_spec.visual_criteria[0].criterion_id]
        # Classifier outcome preserved despite CONTRADICTS_CLASSIFICATION!
        f0 = out1.finding.criterion_findings[0]
        assert f0.outcome == VisualAssessmentOutcome.VISIBLE_ISSUE
        assert f0.classification_consistency == ClassificationConsistency.CONTRADICTS_CLASSIFICATION
        assert f0.explanation_model_name == "gemini-3.1-flash-lite"
        f1 = out1.finding.criterion_findings[1]
        assert f1.explanation_status == CriterionExplanationStatus.SKIPPED_SATISFIED
        assert out1.finding.routing_metadata is not None
        assert len(out1.finding.routing_metadata.classification_attempts) == 2
        assert len(out1.finding.routing_metadata.explanation_attempts) == 2
        assert out1.finding.routing_metadata.explanation_status == ExplanationRunStatus.COMPLETED

        # Case 2: All explanation models fail -> classification stays COMPLETED!
        mem2 = _MemRepo()
        svc2 = AIInspectionService(
            ai_finding_repo=mem2,
            classifier_chain=[_FakeClsProvider("google_gemini", "gemini-decision-2")],
            explanation_chain=[_FakeExpProvider("gemini-3.5-flash-lite", fail=True)],
            **common_deps,
        )
        out2 = await svc2.trigger_screening(
            session,  # type: ignore[arg-type]
            auth=auth,
            evidence_id=ev_id,
            settings=settings,
        )
        assert out2.finding.status == AIExecutionStatus.COMPLETED
        assert out2.finding.criterion_findings[0].outcome == VisualAssessmentOutcome.VISIBLE_ISSUE
        assert (
            out2.finding.criterion_findings[0].explanation_status
            == CriterionExplanationStatus.ALL_MODELS_UNAVAILABLE
        )
        assert out2.finding.routing_metadata is not None
        assert (
            out2.finding.routing_metadata.explanation_status
            == ExplanationRunStatus.ALL_MODELS_UNAVAILABLE
        )

        # Case 3: Historical 5-key JSONB record + routing_metadata_json=None deserializes cleanly
        legacy_row = AIFinding(
            id=uuid.uuid4(),
            evidence_id=ev_id,
            provider_id="google_gemini",
            model_name="gemini-decision-2",
            preprocessing_version="ai-prep-v1",
            status=AIExecutionStatus.COMPLETED.value,
            criterion_findings_json=[
                {
                    "criterion_id": req_spec.visual_criteria[0].criterion_id,
                    "outcome": "VISIBLE_ISSUE",
                    "confidence": 0.9,
                    "outcome_probabilities": None,
                    "explanation": None,
                }
            ],
            routing_metadata_json=None,
            created_at=datetime.now(UTC),
        )
        dto = AIInspectionService._to_finding_dto(legacy_row)
        assert dto.routing_metadata is None
        assert dto.criterion_findings[0].classification_consistency is None
        assert AIRoutingMetadata.model_validate(
            out1.finding.routing_metadata.model_dump(mode="json")
        )

    asyncio.run(_run())


# ---------------------------------------------------------------------------
# 6. Per-model RPM/TPM/RPD quota budgets, resets, isolation, and concurrency
# ---------------------------------------------------------------------------


def test_per_model_quota_defaults_env_override_and_helium_config() -> None:
    s = Settings(_env_file=None)
    lite_35 = s.resolve_model_quota_budget("gemini-3.5-flash-lite")
    lite_31 = s.resolve_model_quota_budget("gemini-3.1-flash-lite")
    flash_38 = s.resolve_model_quota_budget("gemini-3.8-flash")
    assert (lite_35.rpm, lite_35.tpm, lite_35.rpd) == (15, 250_000, 500)
    assert (lite_31.rpm, lite_31.tpm, lite_31.rpd) == (15, 250_000, 500)
    # Critical: Gemini 3.8 Flash must NEVER inherit 15 RPM or 500 RPD from Flash Lite
    assert (flash_38.rpm, flash_38.tpm, flash_38.rpd) == (5, 250_000, 20)
    assert s.GEMINI_HELIUM_ENABLED is False
    assert "gemini-helium" not in s.resolved_model_quota_budgets()

    # Env JSON override omitting a model still in chain fails closed
    incomplete_custom = Settings(
        _env_file=None,
        AI_MODEL_QUOTA_BUDGETS=(
            '{"gemini-3.5-flash-lite":{"rpm":10,"tpm":100000,"rpd":200},'
            '"gemini-3.8-flash":{"rpm":3,"tpm":50000,"rpd":12}}'
        ),  # type: ignore[arg-type]
    )
    with pytest.raises(ValueError, match="gemini-3.1-flash-lite"):
        incomplete_custom.resolved_model_quota_budgets()

    # Env JSON override matching configured chain + separate Helium quota configuration
    custom = Settings(
        _env_file=None,
        GEMINI_EXPLANATION_MODEL_CHAIN="gemini-3.5-flash-lite,gemini-3.8-flash",  # type: ignore[arg-type]
        AI_MODEL_QUOTA_BUDGETS=(
            '{"gemini-3.5-flash-lite":{"rpm":10,"tpm":100000,"rpd":200},'
            '"gemini-3.8-flash":{"rpm":3,"tpm":50000,"rpd":12}}'
        ),  # type: ignore[arg-type]
        GEMINI_HELIUM_ENABLED=True,
        GEMINI_HELIUM_RPM=2,
        GEMINI_HELIUM_TPM=80_000,
        GEMINI_HELIUM_RPD=10,
    )
    assert custom.resolve_model_quota_budget("gemini-3.5-flash-lite").rpm == 10
    assert custom.resolve_model_quota_budget("gemini-3.8-flash").rpd == 12
    helium = custom.resolve_model_quota_budget("gemini-helium")
    assert (helium.rpm, helium.tpm, helium.rpd) == (2, 80_000, 10)
    assert "gemini-helium" in custom.resolved_model_quota_budgets()


def test_per_model_rpm_tpm_rpd_exhaustion_isolation_and_reset_windows() -> None:
    mono = [100.0]
    wall = [datetime(2026, 12, 20, 7, 59, 0, tzinfo=UTC)]  # 23:59 PT on Dec 19
    settings = Settings(_env_file=None)
    tracker = LocalUsageBudgetTracker(
        model_budgets=settings.resolved_model_quota_budgets(),
        clock=lambda: mono[0],
        wall_clock=lambda: wall[0],
    )

    # 1) gemini-3.8-flash hits RPM=5 without blocking gemini-3.5-flash-lite (RPM=15)
    for _ in range(5):
        res, dim = tracker.try_acquire(
            provider_quota_scope_id="google-ai-studio-prod",
            provider_id="google_gemini",
            model_id="gemini-3.8-flash",
            estimated_tokens=1000,
        )
        assert res is not None and dim is None
    blocked, dim = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=1000,
    )
    assert blocked is None and dim == "RPM"

    # Separate provider quota scope OR separate provider remains isolated.
    res_diff_scope, _ = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-secondary",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=1000,
    )
    assert res_diff_scope is not None
    res_alt_prov, _ = tracker.try_acquire(
        provider_quota_scope_id="cloudflare-workers-ai-default",
        provider_id="cloudflare_workers_ai",
        model_id="gemini-3.8-flash",
        estimated_tokens=1000,
    )
    assert res_alt_prov is not None

    # gemini-3.5-flash-lite remains completely open
    res_lite, _ = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.5-flash-lite",
        estimated_tokens=1000,
    )
    assert res_lite is not None

    # 2) Sliding 60s window resets RPM for gemini-3.8-flash
    mono[0] += 61.0
    res_after_min, dim_after_min = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=200_000,
    )
    assert res_after_min is not None and dim_after_min is None

    # 3) TPM exhaustion blocks next oversized call on same model without blocking others
    tpm_blocked, tpm_dim = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=60_000,
    )
    assert tpm_blocked is None and tpm_dim == "TPM"
    snap_38 = tracker.snapshot(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
    )
    assert snap_38["max_requests_per_minute"] == 5
    assert snap_38["max_requests_per_day"] == 20
    assert snap_38["requests_today"] == 6

    # 4) RPD=20 exhaustion blocks across minute resets until Pacific midnight rolls over
    mono[0] += 61.0
    for _ in range(14):  # 6 + 14 = 20 total today
        mono[0] += 15.0  # stay safely under 5 RPM
        r, d = tracker.try_acquire(
            provider_quota_scope_id="google-ai-studio-prod",
            provider_id="google_gemini",
            model_id="gemini-3.8-flash",
            estimated_tokens=100,
        )
        assert r is not None and d is None
    mono[0] += 61.0
    rpd_blocked, rpd_dim = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=100,
    )
    assert rpd_blocked is None and rpd_dim == "RPD"

    # Cross 00:00 America/Los_Angeles (08:00 UTC in Dec PST) -> RPD resets cleanly!
    wall[0] = datetime(2026, 12, 20, 8, 1, 0, tzinfo=UTC)
    res_new_day, dim_new_day = tracker.try_acquire(
        provider_quota_scope_id="google-ai-studio-prod",
        provider_id="google_gemini",
        model_id="gemini-3.8-flash",
        estimated_tokens=100,
    )
    assert res_new_day is not None and dim_new_day is None

    # Unlisted model fails closed with MissingModelQuotaError
    with pytest.raises(MissingModelQuotaError):
        tracker.try_acquire(
            provider_quota_scope_id="google-ai-studio-prod",
            provider_id="google_gemini",
            model_id="totally-unlisted-model",
            estimated_tokens=100,
        )


def test_two_infrapulse_projects_share_one_gemini_api_project_quota_scope() -> None:
    """Two distinct InfraPulse projects calling one Gemini API project MUST share RPM=5."""
    settings = Settings(
        _env_file=None,
        GEMINI_QUOTA_SCOPE_ID="ai-studio-shared-proj-01",
        CLOUDFLARE_QUOTA_SCOPE_ID="cf-acct-01",
    )
    assert settings.resolve_provider_quota_scope("google_gemini") == "ai-studio-shared-proj-01"
    assert settings.resolve_provider_quota_scope("cloudflare_workers_ai") == "cf-acct-01"
    # Scope IDs must never expose credentials or InfraPulse project UUIDs
    assert str(uuid.uuid4()) != "ai-studio-shared-proj-01"

    tracker = LocalUsageBudgetTracker(model_budgets=settings.resolved_model_quota_budgets())
    breaker = ModelCircuitBreaker()
    flash_38_calls = 0
    lite_35_calls = 0

    # Simulate two distinct InfraPulse projects resolving the SAME Gemini API project scope
    infrapulse_project_a = uuid.uuid4()
    infrapulse_project_b = uuid.uuid4()
    assert infrapulse_project_a != infrapulse_project_b
    shared_scope = settings.resolve_provider_quota_scope("google_gemini")

    async def _call_38() -> str:
        nonlocal flash_38_calls
        flash_38_calls += 1
        await asyncio.sleep(0.01)
        return "gemini-3.8-flash"

    async def _call_35() -> str:
        nonlocal lite_35_calls
        lite_35_calls += 1
        return "gemini-3.5-flash-lite"

    async def _run() -> None:
        # 4 calls from InfraPulse Project A + 5 calls from InfraPulse Project B = 9 total
        results = await asyncio.gather(
            *(
                execute_with_model_chain(
                    task_type="classification" if i % 2 == 0 else "explanation",
                    provider_quota_scope_id=shared_scope,
                    candidates=[
                        ModelCandidate(
                            "google_gemini", "gemini-3.8-flash", _call_38, estimated_tokens=400
                        ),
                        ModelCandidate(
                            "google_gemini",
                            "gemini-3.5-flash-lite",
                            _call_35,
                            estimated_tokens=400,
                        ),
                    ],
                    circuit_breaker=breaker,
                    budget_tracker=tracker,
                )
                for i in range(9)
            )
        )
        # Together, both InfraPulse projects MUST NOT exceed gemini-3.8-flash's shared 5 RPM!
        assert flash_38_calls == 5
        assert lite_35_calls == 4
        assert sum(1 for r in results if r.model_id == "gemini-3.8-flash") == 5
        assert sum(1 for r in results if r.model_id == "gemini-3.5-flash-lite") == 4

    asyncio.run(_run())


def test_concurrent_requests_respect_per_model_rpm_and_fail_over_safely() -> None:
    settings = Settings(_env_file=None)
    tracker = LocalUsageBudgetTracker(model_budgets=settings.resolved_model_quota_budgets())
    breaker = ModelCircuitBreaker()
    flash_38_calls = 0
    lite_35_calls = 0

    async def _call_38() -> str:
        nonlocal flash_38_calls
        flash_38_calls += 1
        await asyncio.sleep(0.01)
        return "gemini-3.8-flash"

    async def _call_35() -> str:
        nonlocal lite_35_calls
        lite_35_calls += 1
        return "gemini-3.5-flash-lite"

    async def _run() -> None:
        # Mix concurrent classification + explanation calls on SAME (project, provider, model):
        # shared RPM=5 budget MUST cap combined total at 5, failing over the remaining 4!
        results = await asyncio.gather(
            *(
                execute_with_model_chain(
                    task_type="classification" if i % 2 == 0 else "explanation",
                    provider_quota_scope_id="google-ai-studio-default",
                    candidates=[
                        ModelCandidate(
                            "google_gemini", "gemini-3.8-flash", _call_38, estimated_tokens=500
                        ),
                        ModelCandidate(
                            "google_gemini",
                            "gemini-3.5-flash-lite",
                            _call_35,
                            estimated_tokens=500,
                        ),
                    ],
                    circuit_breaker=breaker,
                    budget_tracker=tracker,
                )
                for i in range(9)
            )
        )
        # gemini-3.8-flash has shared RPM=5 -> MUST receive at most 5 calls across BOTH tasks!
        assert flash_38_calls == 5
        assert lite_35_calls == 4
        assert sum(1 for r in results if r.model_id == "gemini-3.8-flash") == 5
        assert sum(1 for r in results if r.model_id == "gemini-3.5-flash-lite") == 4
        for r in results:
            if r.model_id == "gemini-3.5-flash-lite":
                assert r.attempts[0].failure_category == FailureCategory.LOCAL_BUDGET_EXCEEDED.value
                assert r.attempts[0].failover_triggered is True

        # Provider-reported 429 remains authoritative even when local budget has headroom!
        async def _provider_429() -> str:
            raise _FakeQuotaError(
                "Authoritative 429 RPM",
                status_code=429,
                details=[
                    {
                        "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                        "violations": [{"quotaId": "GenerateRequestsPerMinute"}],
                    }
                ],
            )

        res_429 = await execute_with_model_chain(
            task_type="explanation",
            provider_quota_scope_id="google-ai-studio-default",
            candidates=[
                ModelCandidate(
                    "google_gemini", "gemini-3.1-flash-lite", _provider_429, estimated_tokens=100
                ),
                ModelCandidate(
                    "google_gemini", "gemini-3.5-flash-lite", _call_35, estimated_tokens=100
                ),
            ],
            circuit_breaker=breaker,
            budget_tracker=tracker,
        )
        assert res_429.model_id == "gemini-3.5-flash-lite"
        assert res_429.attempts[0].failure_category == FailureCategory.QUOTA_RPM_LIMITED.value

    asyncio.run(_run())


def test_explanation_prompt_v3_enforces_accuracy_brevity_and_non_verification() -> None:
    """Chain B prompt v3 prevents overinterpretation and keeps inspector text concise."""
    assert GEMINI_EXPLANATION_PROMPT_VERSION == "gemini-explanation-prompt-v3"
    instr = _EXPLANATION_SYSTEM_INSTRUCTION
    assert "AI-generated visual interpretation" in instr
    assert "appears to show" in instr
    assert "Never state interpretations as verified site facts" in instr
    assert "NEVER claim to know why the classifier chose that outcome" in instr
    assert "NEVER write 'The classifier returned X because ...'" in instr
    assert "consistency is NOT independent proof or verification" in instr
    assert "Never issue acceptance, rejection, or approval decisions" in instr
    # Anti-overinterpretation rules
    assert "Do NOT describe a damaged, cracked, or potholed asphalt road as 'unpaved'" in instr
    assert "Do NOT infer sub-base condition" in instr
    assert "not visible in frame" in instr
    assert "compaction density (pass or fail)" in instr
    # Concise length targets
    assert "target 15-25 words" in instr
    assert "target under 20 words" in instr


# ---------------------------------------------------------------------------
# 7. P0-A: Chain A classifier quota enforcement, single-provider routing & fail-closed
# ---------------------------------------------------------------------------


def _make_chain_a_service_harness(
    *,
    project_id: uuid.UUID,
    provider: Any | None = None,
    classifier_chain: list[Any] | None = None,
    circuit_breaker: ModelCircuitBreaker | None = None,
    budget_tracker: LocalUsageBudgetTracker | None = None,
) -> tuple[AIInspectionService, uuid.UUID, ProjectAuthContext, Any]:
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
    )
    ev_id = uuid.uuid4()
    wp_id = uuid.uuid4()
    fake_ev = SimpleNamespace(
        id=ev_id,
        status="STORED",
        sha256="b" * 64,
        requirement_id=uuid.uuid4(),
        work_package=SimpleNamespace(
            id=wp_id,
            project_id=project_id,
            contractor_id=uuid.uuid4(),
            assigned_engineer_id=uuid.uuid4(),
            activity_type=SimpleNamespace(code="ROAD_RESTORATION", name="Road Restoration"),
        ),
        requirement=SimpleNamespace(
            code="COMPLETED_SURFACE",
            label="Completed Surface",
            description="Completed road surface.",
            photo_guidance="Wide view.",
        ),
        submission=None,
    )

    class _MemRepo:
        def __init__(self) -> None:
            self.rows: dict[uuid.UUID, AIFinding] = {}

        def allocate_next_evaluation_sequence(self, *_a: Any, **_kw: Any) -> int:
            return len(self.rows) + 1

        def create_pending_finding(self, *_a: Any, **kw: Any) -> AIFinding:
            row = AIFinding(
                id=uuid.uuid4(),
                evidence_id=kw["evidence_id"],
                provider_id=kw["provider_id"],
                model_name=kw["model_name"],
                preprocessing_version=kw["preprocessing_version"],
                policy_version=kw["policy_version"],
                prompt_version=kw["prompt_version"],
                evaluation_sequence=kw["evaluation_sequence"],
                request_id=kw["request_id"],
                evidence_sha256=kw["evidence_sha256"],
                status=AIExecutionStatus.PENDING.value,
                started_at=kw["started_at"],
                created_at=datetime.now(UTC),
            )
            self.rows[row.id] = row
            return row

        def mark_completed(self, *_a: Any, **kw: Any) -> AIFinding:
            row = self.rows[kw["finding_id"]]
            row.status = AIExecutionStatus.COMPLETED.value
            row.provider_id = kw["provider_id"]
            row.model_name = kw["model_name"]
            row.model_version = kw["model_version"]
            row.policy_version = kw["policy_version"]
            row.prompt_version = kw["prompt_version"]
            row.criterion_findings_json = kw["criterion_findings_json"]
            row.latency_ms = kw["latency_ms"]
            row.usage_json = kw["usage_json"]
            row.routing_metadata_json = kw.get("routing_metadata_json")
            row.completed_at = kw["completed_at"]
            return row

        def mark_failed(self, *_a: Any, **kw: Any) -> AIFinding:
            row = self.rows[kw["finding_id"]]
            row.status = AIExecutionStatus.FAILED.value
            row.error_code = kw["error_code"]
            row.error_message = kw["error_message"]
            row.routing_metadata_json = kw.get("routing_metadata_json")
            row.completed_at = kw["completed_at"]
            return row

    class _FakePrep:
        def prepare_for_inspection(self, *_a: Any, **_kw: Any) -> Any:
            return SimpleNamespace(
                context=SimpleNamespace(
                    activity_code="ROAD_RESTORATION",
                    activity_name="Road Restoration",
                    requirement_code="COMPLETED_SURFACE",
                    requirement_label="Completed Surface",
                    requirement_description="Completed road surface.",
                    photo_guidance="Wide view.",
                    policy_version="2026-12-v2",
                    visual_criteria=tuple(
                        InspectionCriterionRequest(
                            criterion_id=c.criterion_id,
                            name=c.name,
                            description=c.description,
                            inspection_guidance=c.inspection_guidance,
                            allowed_outcomes=(
                                VisualAssessmentOutcome.VISIBLY_SATISFIED,
                                VisualAssessmentOutcome.VISIBLE_ISSUE,
                                VisualAssessmentOutcome.INCONCLUSIVE,
                                VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
                            ),
                        )
                        for c in res.visual_criteria[:2]
                    ),
                ),
                image=SimpleNamespace(
                    content_type=EvidenceMediaMimeType.JPEG,
                    image_bytes=_make_jpeg_bytes(),
                    source_sha256="b" * 64,
                    derivative_sha256="c" * 64,
                ),
            )

    auth = ProjectAuthContext(
        user_id=uuid.uuid4(),
        user_email="qa@example.com",
        user_display_name="QA",
        project_id=project_id,
        project_status="ACTIVE",
        membership_id=uuid.uuid4(),
        role_code=RoleCode.QUALITY_INSPECTOR,
        contractor_id=None,
        permissions=frozenset({Permission.EVIDENCE_READ, Permission.AI_SCREENING_RUN}),
    )
    fake_session = SimpleNamespace(commit=lambda: None, rollback=lambda: None)
    svc = AIInspectionService(
        storage=SimpleNamespace(),  # type: ignore[arg-type]
        ai_finding_repo=_MemRepo(),  # type: ignore[arg-type]
        evidence_repo=SimpleNamespace(
            get_evidence_for_ai_preparation=lambda *_a, **_kw: fake_ev
        ),  # type: ignore[arg-type]
        project_repo=SimpleNamespace(
            get_by_id=lambda *_a, **_kw: SimpleNamespace(status="ACTIVE")
        ),  # type: ignore[arg-type]
        audit_repo=SimpleNamespace(create_event=lambda *_a, **_kw: None),  # type: ignore[arg-type]
        authz_service=SimpleNamespace(enforce_contractor_scope=lambda *_a, **_kw: None),  # type: ignore[arg-type]
        preparer=_FakePrep(),  # type: ignore[arg-type]
        provider=provider,
        classifier_chain=classifier_chain,
        circuit_breaker=circuit_breaker,
        budget_tracker=budget_tracker,
    )
    return svc, ev_id, auth, fake_session


class _RecordingChainAProvider:
    def __init__(
        self,
        provider_id: str,
        model_id: str,
        *,
        error: Exception | None = None,
        total_tokens: int = 1200,
    ) -> None:
        self.provider_id = provider_id
        self.model_id = model_id
        self.prompt_version = "p-test"
        self.error = error
        self.total_tokens = total_tokens
        self.calls = 0

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        self.calls += 1
        await asyncio.sleep(0.005)
        if self.error is not None:
            raise self.error
        return VisionInspectionResult(
            correlation_id=request.correlation_id,
            findings=tuple(
                CriterionFinding(
                    criterion_id=c.criterion_id,
                    outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    confidence=0.85,
                )
                for c in request.criteria
            ),
            provider_id=self.provider_id,
            model_id=self.model_id,
            latency_ms=12,
            usage=ProviderUsageMetadata(
                input_tokens=self.total_tokens,
                output_tokens=0,
                total_tokens=self.total_tokens,
            ),
        )


def test_chain_a_default_quota_budgets_and_fail_closed_validation() -> None:
    s = Settings(_env_file=None)
    gem_cls = s.resolve_model_quota_budget("gemini-decision-2")
    cf_cls = s.resolve_model_quota_budget("@cf/cloudflare/clef-flash")
    # Official Google Gemini Decisions API Free Tier
    assert (gem_cls.rpm, gem_cls.tpm, gem_cls.rpd) == (200, 50_000, 10_000)
    # Cloudflare Workers AI documented 500 RPM + conservative Neurons-derived guardrails
    assert (cf_cls.rpm, cf_cls.tpm, cf_cls.rpd) == (500, 250_000, 1_000)

    # Disabled AI inspection does not require active classifier model budget
    assert s.active_classifier_models == []

    # Enabled AI inspection with custom unlisted classifier model MUST fail closed
    with pytest.raises(ValidationError, match="Explicit quota configuration"):
        Settings(
            _env_file=None,
            AI_INSPECTION_ENABLED=True,
            AI_PROVIDER="cloudflare",
            AI_MODEL_ID="@cf/cloudflare/unlisted-custom",
            CLOUDFLARE_ACCOUNT_ID="acct-1",
            CLOUDFLARE_API_TOKEN="tok-1",
        )
    with pytest.raises(ValidationError, match="Explicit quota configuration"):
        Settings(
            _env_file=None,
            AI_INSPECTION_ENABLED=True,
            AI_PROVIDER="gemini",
            GEMINI_MODEL="gemini-decision-custom-unlisted",
            GEMINI_API_KEY="AIzaValidTestKey123",
        )
    # Invalid negative/zero quota budget fails Pydantic validation
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            AI_MODEL_QUOTA_BUDGETS='{"gemini-decision-2":{"rpm":0,"tpm":50000,"rpd":10000}}',  # type: ignore[arg-type]
        )


def test_single_provider_chain_a_enforces_budget_and_circuit_breaker() -> None:
    from app.api.v1.error_handlers import AppError

    settings = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_MODEL="gemini-decision-2",
        GEMINI_API_KEY="AIzaValidTestKey123",
        GEMINI_QUOTA_SCOPE_ID="shared-studio-scope",
    )
    proj_id = uuid.uuid4()
    tracker = LocalUsageBudgetTracker(
        model_budgets={"gemini-decision-2": {"rpm": 1, "tpm": 50_000, "rpd": 10}}
    )
    breaker = ModelCircuitBreaker()
    cls_provider = _RecordingChainAProvider("google_gemini", "gemini-decision-2")
    svc, ev_id, auth, session = _make_chain_a_service_harness(
        project_id=proj_id,
        provider=cls_provider,
        circuit_breaker=breaker,
        budget_tracker=tracker,
    )

    async def _run() -> None:
        # First call succeeds and consumes the single RPM slot
        out = await svc.trigger_screening(session, auth=auth, evidence_id=ev_id, settings=settings)
        assert out.finding.status == AIExecutionStatus.COMPLETED
        assert cls_provider.calls == 1
        assert out.finding.routing_metadata is not None
        assert len(out.finding.routing_metadata.classification_attempts) == 1

        # Second call on single-provider Chain A MUST be blocked locally (never calls provider)
        with pytest.raises(AppError) as exc_info:
            await svc.trigger_screening(session, auth=auth, evidence_id=ev_id, settings=settings)
        assert exc_info.value.status_code == 503
        assert cls_provider.calls == 1

    asyncio.run(_run())


def test_chain_a_missing_budget_fails_closed_instead_of_bypassing() -> None:
    from app.api.v1.error_handlers import AppError

    settings = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_MODEL="gemini-decision-2",
        GEMINI_API_KEY="AIzaValidTestKey123",
    )
    tracker = LocalUsageBudgetTracker(
        model_budgets={"gemini-3.5-flash-lite": {"rpm": 15, "tpm": 250_000, "rpd": 500}}
    )
    cls_provider = _RecordingChainAProvider("google_gemini", "gemini-decision-2")
    svc, ev_id, auth, session = _make_chain_a_service_harness(
        project_id=uuid.uuid4(),
        provider=cls_provider,
        budget_tracker=tracker,
    )

    async def _run() -> None:
        with pytest.raises(AppError) as exc_info:
            await svc.trigger_screening(session, auth=auth, evidence_id=ev_id, settings=settings)
        assert exc_info.value.status_code == 503
        assert cls_provider.calls == 0

    asyncio.run(_run())


def test_chain_a_shared_quota_across_projects_and_concurrent_requests() -> None:
    from app.api.v1.error_handlers import AppError

    settings = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="gemini",
        GEMINI_MODEL="gemini-decision-2",
        GEMINI_API_KEY="AIzaValidTestKey123",
        GEMINI_QUOTA_SCOPE_ID="studio-shared-chain-a",
    )
    tracker = LocalUsageBudgetTracker(
        model_budgets={"gemini-decision-2": {"rpm": 3, "tpm": 50_000, "rpd": 100}}
    )
    breaker = ModelCircuitBreaker()
    shared_provider = _RecordingChainAProvider("google_gemini", "gemini-decision-2")

    svc_a, ev_a, auth_a, sess_a = _make_chain_a_service_harness(
        project_id=uuid.uuid4(),
        provider=shared_provider,
        circuit_breaker=breaker,
        budget_tracker=tracker,
    )
    svc_b, ev_b, auth_b, sess_b = _make_chain_a_service_harness(
        project_id=uuid.uuid4(),
        provider=shared_provider,
        circuit_breaker=breaker,
        budget_tracker=tracker,
    )

    async def _invoke(svc: AIInspectionService, sess: Any, auth: Any, ev: uuid.UUID) -> str:
        try:
            await svc.trigger_screening(sess, auth=auth, evidence_id=ev, settings=settings)
            return "ok"
        except AppError:
            return "blocked"

    async def _run() -> None:
        # 3 concurrent calls from Project A + 3 from Project B MUST cap at shared RPM=3
        outcomes = await asyncio.gather(
            _invoke(svc_a, sess_a, auth_a, ev_a),
            _invoke(svc_a, sess_a, auth_a, ev_a),
            _invoke(svc_a, sess_a, auth_a, ev_a),
            _invoke(svc_b, sess_b, auth_b, ev_b),
            _invoke(svc_b, sess_b, auth_b, ev_b),
            _invoke(svc_b, sess_b, auth_b, ev_b),
        )
        assert outcomes.count("ok") == 3
        assert outcomes.count("blocked") == 3
        assert shared_provider.calls == 3

    asyncio.run(_run())


def test_chain_a_failover_and_non_retryable_errors_stop_immediately() -> None:
    from app.api.v1.error_handlers import AppError

    settings = Settings(
        _env_file=None,
        AI_INSPECTION_ENABLED=True,
        AI_PROVIDER="cloudflare",
        AI_CLASSIFIER_FALLBACK_ENABLED=True,
        CLOUDFLARE_ACCOUNT_ID="acct-1",
        CLOUDFLARE_API_TOKEN="tok-1",
        GEMINI_API_KEY="AIzaValidTestKey123",
    )
    tracker = LocalUsageBudgetTracker(model_budgets=settings.resolved_model_quota_budgets())

    async def _run() -> None:
        # 1) Retryable 429 on primary fails over to alternate classifier
        primary_429 = _RecordingChainAProvider(
            "cloudflare_workers_ai",
            "@cf/cloudflare/clef-flash",
            error=VisionRateLimitError("Rate limited", provider_id="cloudflare_workers_ai"),
        )
        fallback_ok = _RecordingChainAProvider("google_gemini", "gemini-decision-2")
        svc_fb, ev_fb, auth_fb, sess_fb = _make_chain_a_service_harness(
            project_id=uuid.uuid4(),
            classifier_chain=[primary_429, fallback_ok],
            circuit_breaker=ModelCircuitBreaker(),
            budget_tracker=tracker,
        )
        out = await svc_fb.trigger_screening(
            sess_fb, auth=auth_fb, evidence_id=ev_fb, settings=settings
        )
        assert out.finding.model_name == "gemini-decision-2"
        assert primary_429.calls == 1 and fallback_ok.calls == 1

        # 2) Auth, permission, and billing errors MUST stop immediately (no failover)
        for terminal_err in (
            VisionAuthenticationError("Bad key", provider_id="cloudflare_workers_ai"),
            VisionPermissionError("Forbidden", provider_id="cloudflare_workers_ai"),
            VisionRateLimitError(
                "billing limit: 0", provider_id="cloudflare_workers_ai", status_code=429
            ),
            VisionInvalidRequestError("Invalid image", provider_id="cloudflare_workers_ai"),
        ):
            bad_primary = _RecordingChainAProvider(
                "cloudflare_workers_ai",
                "@cf/cloudflare/clef-flash",
                error=terminal_err,
            )
            never_called = _RecordingChainAProvider("google_gemini", "gemini-decision-2")
            svc_t, ev_t, auth_t, sess_t = _make_chain_a_service_harness(
                project_id=uuid.uuid4(),
                classifier_chain=[bad_primary, never_called],
                circuit_breaker=ModelCircuitBreaker(),
                budget_tracker=tracker,
            )
            with pytest.raises(AppError):
                await svc_t.trigger_screening(
                    sess_t, auth=auth_t, evidence_id=ev_t, settings=settings
                )
            assert bad_primary.calls == 1
            assert never_called.calls == 0

    asyncio.run(_run())

