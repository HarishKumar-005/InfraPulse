"""Offline unit and lifecycle tests for GeminiDecisionProvider (gemini-decision-2).

All tests run cleanly with ``--noconftest`` (zero live network, DB, or Google AI Studio calls).
"""
from __future__ import annotations

import asyncio
import base64
import logging
import math
import re
import uuid
from io import BytesIO
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import httpx
import httpx2
import pytest
from fastapi.testclient import TestClient
from google.genai import Client
from google.genai import errors as genai_errors
from google.genai.decisions import (
    ChoiceAnswer,
    CreateDecisionRequest,
    CreateDecisionResponse,
    NoulAnswer,
    PromptFeedback,
    ScoreAnswer,
)
from google.genai.interactions import Usage
from PIL import Image

from app.ai.domain.criteria import DEFAULT_CRITERION_CATALOG
from app.ai.domain.vocabulary import EvidenceMediaMimeType, VisualAssessmentOutcome
from app.ai.providers import _gemini_sdk_compat as sdk_compat
from app.ai.providers.base import (
    ImageInput,
    InspectionCriterionRequest,
    VisionInspectionRequest,
    VisionProvider,
)
from app.ai.providers.cloudflare_clef import CLOUDFLARE_PROVIDER_ID, CloudflareClefProvider
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionProviderUnavailableError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
    VisionTimeoutError,
)
from app.ai.providers.factory import build_vision_provider
from app.ai.providers.gemini_decision import (
    DEFAULT_GEMINI_DECISION_MODEL_ID,
    GEMINI_API_VERSION,
    GEMINI_PROMPT_VERSION,
    GEMINI_PROVIDER_ID,
    GeminiDecisionProvider,
    build_gemini_sdk_client,
)
from app.core.config import Settings
from app.main import create_app


def _make_jpeg_bytes(width: int = 32, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), (50, 95, 130)).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _make_png_bytes(width: int = 32, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), (140, 100, 60)).save(buf, format="PNG")
    return buf.getvalue()


def _build_sample_request(
    *,
    activity_code: str = "ROAD_CUTTING",
    requirement_code: str = "ACTIVE_EXCAVATION_SAFETY",
    image_count: int = 2,
    binary_only: bool = False,
) -> VisionInspectionRequest:
    resolution = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code=activity_code,
        requirement_code=requirement_code,
    )
    criteria: list[InspectionCriterionRequest] = []
    for crit in resolution.visual_criteria:
        req_crit = InspectionCriterionRequest.from_criterion(crit)
        if binary_only:
            req_crit = InspectionCriterionRequest(
                criterion_id=req_crit.criterion_id,
                name=req_crit.name,
                description=req_crit.description,
                allowed_outcomes=(
                    VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    VisualAssessmentOutcome.VISIBLE_ISSUE,
                ),
                inspection_guidance=req_crit.inspection_guidance,
            )
        criteria.append(req_crit)

    images = tuple(
        ImageInput(
            image_ref=f"img-{idx + 1}",
            content_type=(
                EvidenceMediaMimeType.JPEG if idx % 2 == 0 else EvidenceMediaMimeType.PNG
            ),
            image_bytes=_make_jpeg_bytes() if idx % 2 == 0 else _make_png_bytes(),
        )
        for idx in range(image_count)
    )
    return VisionInspectionRequest(
        correlation_id=uuid.uuid4(),
        activity_code=activity_code,
        requirement_code=requirement_code,
        criteria=tuple(criteria),
        images=images,
        policy_version="2026-12-v2",
        activity_name="Road Cutting",
        requirement_label="Active Excavation Safety",
        requirement_description="Photo shows active trench protection and perimeter safety.",
        photo_guidance="Stand back to capture perimeter barricades and trench walls.",
    )


def _make_choice_response(
    request: VisionInspectionRequest,
    *,
    probs_override: dict[str, dict[str, float]] | None = None,
    choice_override: dict[str, str] | None = None,
    usage: Usage | None = None,
) -> CreateDecisionResponse:
    answers: dict[str, ChoiceAnswer] = {}
    for idx, crit in enumerate(request.criteria, start=1):
        qkey = f"criterion_{idx:03d}"
        selected = (choice_override or {}).get(
            qkey,
            VisualAssessmentOutcome.VISIBLY_SATISFIED.value
            if idx % 2 == 1
            else VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value,
        )
        default_probs = {o.value: 0.05 for o in crit.allowed_outcomes}
        default_probs[selected] = round(1.0 - 0.05 * (len(crit.allowed_outcomes) - 1), 4)
        probs = (probs_override or {}).get(qkey, default_probs)
        conf = probs.get(selected, 0.85)
        answers[qkey] = ChoiceAnswer(
            choice=selected,
            confidence=conf,
            probabilities=probs,
        )
    return CreateDecisionResponse(
        answers=answers,  # type: ignore[arg-type]
        usage=usage or Usage(total_input_tokens=640, total_output_tokens=0, total_tokens=640),
    )


class _RecordingMockDecisions:
    def __init__(self, handler: Any) -> None:
        self._handler = handler
        self.calls: list[dict[str, Any]] = []

    async def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        result = self._handler(kwargs)
        if asyncio.iscoroutine(result):
            return await result
        return result


def _make_mock_sdk_client(handler: Any) -> tuple[SimpleNamespace, _RecordingMockDecisions]:
    decisions = _RecordingMockDecisions(handler)
    client = SimpleNamespace(aio=SimpleNamespace(decisions=decisions, aclose=AsyncMock()))
    return client, decisions


def test_sdk_client_construction_no_network_and_lifespan_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fail_connect(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("SDK client initialization must never make network calls.")

    monkeypatch.setattr(httpx2.AsyncClient, "send", _fail_connect)

    sdk_client = build_gemini_sdk_client(api_key="AIzaSyFakeTestKeyNotReal12345")
    assert isinstance(sdk_client, Client)
    assert sdk_client.vertexai is False
    assert sdk_client._api_client.api_key == "AIzaSyFakeTestKeyNotReal12345"  # noqa: SLF001
    assert sdk_client._api_client._http_options.api_version == GEMINI_API_VERSION  # noqa: SLF001
    assert hasattr(sdk_client.aio.decisions, "create")

    with pytest.raises(VisionAuthenticationError):
        build_gemini_sdk_client(api_key="   ")
    with pytest.raises(VisionAuthenticationError):
        build_gemini_sdk_client(api_key="replace_with_gemini_key")

    # FastAPI lifespan creates once, reuses across app lifetime, and closes aio on shutdown.
    closed_calls = 0

    async def _track_aclose(self_client: Any) -> None:
        nonlocal closed_calls
        closed_calls += 1
        _ = self_client

    monkeypatch.setattr(type(sdk_client.aio), "aclose", _track_aclose)

    settings = Settings(
        _env_file=None,
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        AI_INSPECTION_ENABLED=False,
        VISION_ENABLED=False,
        AI_PROVIDER="gemini",
        GEMINI_API_KEY="AIzaSyFakeLifespanKey12345",
    )
    app = create_app(settings=settings)
    with TestClient(app) as http_test_client:
        assert isinstance(app.state.gemini_client, Client)
        assert isinstance(app.state.http_client, httpx.AsyncClient)
        assert app.state.gemini_client.vertexai is False
        assert http_test_client.get("/api/v1/health").status_code == 200
    assert closed_calls == 1


def test_provider_factory_selection_and_fail_closed_behavior() -> None:
    async def _run() -> None:
        req = _build_sample_request()
        fake_gemini_client, _ = _make_mock_sdk_client(lambda _kw: _make_choice_response(req))

        async with httpx.AsyncClient() as http_client:
            cf_settings = Settings(
                _env_file=None,
                AI_PROVIDER="cloudflare",
                CLOUDFLARE_ACCOUNT_ID="cf-acct",
                CLOUDFLARE_API_TOKEN="cf-tok",
            )
            cf_provider = build_vision_provider(
                cf_settings, http_client=http_client, gemini_client=fake_gemini_client
            )
            assert isinstance(cf_provider, CloudflareClefProvider)
            assert cf_provider.provider_id == CLOUDFLARE_PROVIDER_ID

            gem_settings = Settings(
                _env_file=None,
                AI_PROVIDER="gemini",
                GEMINI_API_KEY="AIzaSyFakeGeminiFactoryKey",
                GEMINI_MODEL=DEFAULT_GEMINI_DECISION_MODEL_ID,
            )
            gem_provider = build_vision_provider(
                gem_settings, http_client=http_client, gemini_client=fake_gemini_client
            )
            assert isinstance(gem_provider, GeminiDecisionProvider)
            assert isinstance(gem_provider, VisionProvider)
            assert gem_provider.provider_id == GEMINI_PROVIDER_ID
            assert gem_provider.model_id == DEFAULT_GEMINI_DECISION_MODEL_ID
            assert gem_provider.prompt_version == GEMINI_PROMPT_VERSION
            rendered = f"{gem_provider!r} {gem_provider!s}"
            assert "AIzaSyFakeGeminiFactoryKey" not in rendered
            assert "credentials_configured=True" in rendered

            # Missing key fails only when Gemini is selected or invoked
            missing_gem = Settings(_env_file=None, AI_PROVIDER="gemini", GEMINI_API_KEY=None)
            with pytest.raises(VisionAuthenticationError):
                build_vision_provider(
                    missing_gem, http_client=http_client, gemini_client=fake_gemini_client
                )

            # Missing shared Gemini client fails closed (does NOT silently fall back to Cloudflare)
            with pytest.raises(VisionProviderUnavailableError):
                build_vision_provider(gem_settings, http_client=http_client, gemini_client=None)

            # Direct provider with blank/missing key fails on invoke, not construction
            blank_provider = GeminiDecisionProvider(client=fake_gemini_client, api_key="   ")
            with pytest.raises(VisionAuthenticationError):
                await blank_provider.evaluate(req)

    asyncio.run(_run())


def test_request_mapping_batching_mime_question_keys_and_no_sensitive_leakage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        req = _build_sample_request(image_count=2)
        assert len(req.criteria) == 4  # all ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY visual criteria
        mock_client, decisions = _make_mock_sdk_client(lambda _kw: _make_choice_response(req))

        provider = GeminiDecisionProvider(
            client=mock_client,
            api_key="AIzaSySecretKeyNeverLeak",
        )
        with caplog.at_level(logging.DEBUG):
            result = await provider.evaluate(req)

        # Batched into exactly one SDK call per evidence item
        assert len(decisions.calls) == 1
        call = decisions.calls[0]
        assert call["model"] == "gemini-decision-2"
        assert call["timeout"] == 30.0

        # Validates against real generated Google SDK schema
        validated_sdk_req = CreateDecisionRequest.model_validate(
            {"model": call["model"], "input": call["input"], "questions": call["questions"]}
        )
        assert validated_sdk_req.model == "gemini-decision-2"

        input_blocks = call["input"]
        assert input_blocks[0]["type"] == "text"
        text_ctx = input_blocks[0]["text"]
        assert "\nWork Activity Code: ROAD_CUTTING\n" in text_ctx
        assert "\nEvidence Requirement Code: ACTIVE_EXCAVATION_SAFETY\n" in text_ctx
        assert "\nPolicy Version: 2026-12-v2\n" in text_ctx
        assert input_blocks[1] == {
            "type": "image",
            "data": base64.b64encode(req.images[0].image_bytes).decode("ascii"),
            "mime_type": "image/jpeg",
        }
        assert input_blocks[2] == {
            "type": "image",
            "data": base64.b64encode(req.images[1].image_bytes).decode("ascii"),
            "mime_type": "image/png",
        }

        questions = call["questions"]
        assert list(questions.keys()) == [
            "criterion_001",
            "criterion_002",
            "criterion_003",
            "criterion_004",
        ]
        for qkey, qspec in questions.items():
            assert re.match(r"^[A-Za-z0-9_-]{1,64}$", qkey)
            assert qspec["type"] == "choice"
            assert set(qspec["criteria"].keys()) == {
                "VISIBLY_SATISFIED",
                "VISIBLE_ISSUE",
                "INCONCLUSIVE",
                "INSUFFICIENT_EVIDENCE",
            }
            assert "NOT_VISUALLY_VERIFIABLE" not in qspec["criteria"]

        # Original criterion_ids restored faithfully
        result.validate_against_request(req)
        assert [f.criterion_id for f in result.findings] == [c.criterion_id for c in req.criteria]
        assert result.provider_id == GEMINI_PROVIDER_ID
        assert result.model_id == "gemini-decision-2"
        assert result.usage is not None
        assert result.usage.input_tokens == 640
        assert result.usage.output_tokens == 0

        # No sensitive data leaked in payload or logs
        serialized_call = repr(call)
        for forbidden in (
            "img-1",
            "img-2",
            "evidence_id",
            "project_id",
            "work_package_id",
            "work_zone_id",
            "latitude",
            "longitude",
            "seaweedfs",
            "object_key",
            "presigned",
            "AIzaSySecretKeyNeverLeak",
        ):
            assert forbidden not in serialized_call
            assert forbidden not in caplog.text

    asyncio.run(_run())


def test_request_validation_rejects_bad_images_and_nonvisual_criteria() -> None:
    async def _run() -> None:
        mock_client, decisions = _make_mock_sdk_client(
            lambda _kw: pytest.fail("Invalid request must never hit Gemini SDK")
        )
        provider = GeminiDecisionProvider(client=mock_client, api_key="AIzaSyTest1234")
        base_req = _build_sample_request(image_count=1)

        bad_crit = InspectionCriterionRequest.model_construct(
            criterion_id="ROAD_CUTTING.NON_VISUAL",
            name="Compaction Test",
            description="Field density reading.",
            allowed_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        )
        with pytest.raises(VisionInvalidRequestError):
            await provider.evaluate(base_req.model_copy(update={"criteria": (bad_crit,)}))

        # Corrupt container masquerading as JPEG
        bad_img = ImageInput.model_construct(
            image_ref="img-1",
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=b"\xff\xd8\xff\xe0corrupt-not-real-jpeg",
        )
        with pytest.raises(VisionInvalidRequestError):
            await provider.evaluate(base_req.model_copy(update={"images": (bad_img,)}))

        # Excessive image count
        with pytest.raises(VisionInvalidRequestError):
            await provider.evaluate(
                base_req.model_copy(update={"images": base_req.images * 5})
            )

        assert decisions.calls == []

    asyncio.run(_run())


def test_response_parsing_full_probability_range_noul_score_and_malformed_cases() -> None:
    async def _run() -> None:
        # 1. Exact 0.0 and 1.0 probabilities allowed (no obsolete Decision 1 [0.01, 0.99] rule)
        req = _build_sample_request(
            activity_code="UNDERGROUND_CABLE_INSTALLATION",
            requirement_code="TRENCH_BEDDING",
            image_count=1,
        )
        extreme_probs = {
            "criterion_001": {
                "VISIBLY_SATISFIED": 1.0,
                "VISIBLE_ISSUE": 0.0,
                "INCONCLUSIVE": 0.0,
                "INSUFFICIENT_EVIDENCE": 0.0,
            }
        }
        client_ok, _ = _make_mock_sdk_client(
            lambda _kw: _make_choice_response(
                req,
                choice_override={"criterion_001": "VISIBLY_SATISFIED"},
                probs_override=extreme_probs,
            )
        )
        provider_ok = GeminiDecisionProvider(client=client_ok, api_key="AIzaSyTest1")
        res_ok = await provider_ok.evaluate(req)
        assert res_ok.findings[0].outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED
        assert res_ok.findings[0].confidence == 1.0
        assert res_ok.findings[0].outcome_probabilities is not None
        probs_0 = res_ok.findings[0].outcome_probabilities
        assert probs_0[VisualAssessmentOutcome.VISIBLY_SATISFIED] == 1.0
        assert probs_0[VisualAssessmentOutcome.VISIBLE_ISSUE] == 0.0

        # 2. Noul binary question handling & complementary 1 - p_yes probability
        binary_req = _build_sample_request(
            activity_code="UNDERGROUND_CABLE_INSTALLATION",
            requirement_code="TRENCH_BEDDING",
            image_count=1,
            binary_only=True,
        )
        client_noul, _ = _make_mock_sdk_client(
            lambda _kw: CreateDecisionResponse(
                answers={"criterion_001": NoulAnswer(noul=0.25, confidence=0.75)},
            )
        )
        provider_noul = GeminiDecisionProvider(
            client=client_noul,
            api_key="AIzaSyTest1",
            use_noul_for_binary=True,
        )
        res_noul = await provider_noul.evaluate(binary_req)
        assert res_noul.findings[0].outcome == VisualAssessmentOutcome.VISIBLE_ISSUE
        assert res_noul.findings[0].outcome_probabilities == {
            VisualAssessmentOutcome.VISIBLY_SATISFIED: 0.25,
            VisualAssessmentOutcome.VISIBLE_ISSUE: 0.75,
        }

        # 3. Direct ScoreAnswer helper validation & rejection when returned unexpectedly
        score_finding = provider_ok._parse_score_answer(  # noqa: SLF001
            qkey="criterion_001",
            answer=ScoreAnswer(
                score=1.0,
                confidence=0.8,
                probabilities={"0": 0.2, "1": 0.8},
                legend={"0": "Issue", "1": "Satisfied"},
            ),
            criterion_req=binary_req.criteria[0],
            ordered_outcomes=(
                VisualAssessmentOutcome.VISIBLE_ISSUE,
                VisualAssessmentOutcome.VISIBLY_SATISFIED,
            ),
        )
        assert score_finding.outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED

        # 4. Comprehensive malformed/adversarial responses -> VisionInvalidResponseError/Request
        bad_payloads: list[tuple[str, Any, type[Exception]]] = [
            ("none_response", None, VisionInvalidResponseError),
            (
                "missing_answers",
                CreateDecisionResponse(answers=None),
                VisionInvalidResponseError,
            ),
            (
                "safety_blocked",
                CreateDecisionResponse(
                    answers=None,
                    prompt_feedback=PromptFeedback(block_reason="image_safety"),
                ),
                VisionInvalidRequestError,
            ),
            (
                "unexpected_answer_key",
                CreateDecisionResponse(
                    answers={
                        "criterion_999": ChoiceAnswer(
                            choice="VISIBLY_SATISFIED",
                            confidence=0.9,
                            probabilities={
                                o.value: 0.25 for o in req.criteria[0].allowed_outcomes
                            },
                        )
                    }
                ),
                VisionInvalidResponseError,
            ),
            (
                "wrong_answer_type",
                CreateDecisionResponse(
                    answers={"criterion_001": NoulAnswer(noul=0.9, confidence=0.9)}
                ),
                VisionInvalidResponseError,
            ),
            (
                "unknown_answer",
                CreateDecisionResponse.model_validate(
                    {"answers": {"criterion_001": {"type": "future_variant", "foo": "bar"}}}
                ),
                VisionInvalidResponseError,
            ),
            (
                "invalid_choice_option",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "APPROVED_FOREVER",
                            "confidence": 0.9,
                            "probabilities": {
                                o.value: 0.25 for o in req.criteria[0].allowed_outcomes
                            },
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
            (
                "boolean_probability",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "VISIBLY_SATISFIED",
                            "confidence": 0.9,
                            "probabilities": {
                                "VISIBLY_SATISFIED": True,
                                "VISIBLE_ISSUE": 0.0,
                                "INCONCLUSIVE": 0.0,
                                "INSUFFICIENT_EVIDENCE": 0.0,
                            },
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
            (
                "nan_confidence",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "VISIBLY_SATISFIED",
                            "confidence": math.nan,
                            "probabilities": {
                                "VISIBLY_SATISFIED": 1.0,
                                "VISIBLE_ISSUE": 0.0,
                                "INCONCLUSIVE": 0.0,
                                "INSUFFICIENT_EVIDENCE": 0.0,
                            },
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
            (
                "inf_probability",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "VISIBLY_SATISFIED",
                            "confidence": 0.9,
                            "probabilities": {
                                "VISIBLY_SATISFIED": math.inf,
                                "VISIBLE_ISSUE": 0.0,
                                "INCONCLUSIVE": 0.0,
                                "INSUFFICIENT_EVIDENCE": 0.0,
                            },
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
            (
                "prob_sum_drift",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "VISIBLY_SATISFIED",
                            "confidence": 0.5,
                            "probabilities": {
                                "VISIBLY_SATISFIED": 0.5,
                                "VISIBLE_ISSUE": 0.1,
                                "INCONCLUSIVE": 0.1,
                                "INSUFFICIENT_EVIDENCE": 0.1,
                            },
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
            (
                "missing_prob_key",
                {
                    "answers": {
                        "criterion_001": {
                            "type": "choice",
                            "choice": "VISIBLY_SATISFIED",
                            "confidence": 1.0,
                            "probabilities": {"VISIBLY_SATISFIED": 1.0},
                        }
                    }
                },
                VisionInvalidResponseError,
            ),
        ]

        for label, bad_payload, expected_exc in bad_payloads:
            bad_client, _ = _make_mock_sdk_client(lambda _kw, p=bad_payload: p)
            bad_provider = GeminiDecisionProvider(client=bad_client, api_key="AIzaSyBad")
            with pytest.raises(expected_exc), pytest.MonkeyPatch.context():
                await bad_provider.evaluate(req)
            _ = label

    asyncio.run(_run())


def test_sdk_error_mapping_bounded_retries_sanitization_and_cancellation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        req = _build_sample_request(
            activity_code="UNDERGROUND_CABLE_INSTALLATION",
            requirement_code="TRENCH_BEDDING",
            image_count=1,
        )
        dummy_http_req = httpx2.Request("POST", "https://generativelanguage.googleapis.com/v1beta/decisions")

        ie = sdk_compat._interactions_errors
        assert ie is not None

        def _http_err_cls(
            cls: type[Any], status: int, headers: dict[str, str] | None = None, msg: str = "fail"
        ) -> Any:
            resp = httpx2.Response(
                status,
                headers=headers or {},
                json={"error": {"message": msg}},
                request=dummy_http_req,
            )
            return cls(msg, response=resp, body={"error": {"message": msg}})

        class _FutureGenaiStatusError(Exception):
            __module__ = "google.genai.future_errors"

            def __init__(self, status_code: int, message: str) -> None:
                super().__init__(message)
                self.status_code = status_code

        no_retry_cases: list[tuple[Any, type[Exception]]] = [
            (
                _http_err_cls(ie.BadRequestError, 400, msg="Bad key=AIzaSyLeakyKey123456"),
                VisionInvalidRequestError,
            ),
            (
                _http_err_cls(ie.AuthenticationError, 401, msg="Bearer secret_tok"),
                VisionAuthenticationError,
            ),
            (
                _http_err_cls(ie.PermissionDeniedError, 403, msg="Forbidden"),
                VisionPermissionError,
            ),
            (
                _http_err_cls(ie.NotFoundError, 404, msg="Model not found"),
                VisionInvalidRequestError,
            ),
            (
                _http_err_cls(ie.InternalServerError, 500, msg="Internal error"),
                VisionTemporaryUpstreamError,
            ),
            (
                _http_err_cls(ie.InternalServerError, 503, msg="Service unavailable"),
                VisionTemporaryUpstreamError,
            ),
            (
                genai_errors.ClientError(403, {"error": {"message": "Public client error"}}),
                VisionPermissionError,
            ),
            (
                genai_errors.ServerError(503, {"error": {"message": "Public server error"}}),
                VisionTemporaryUpstreamError,
            ),
            (
                _FutureGenaiStatusError(401, "Future SDK auth failure key=AIzaSyLeakyKey123456"),
                VisionAuthenticationError,
            ),
            (
                RuntimeError("unrecognized SDK exception"),
                VisionProviderUnavailableError,
            ),
            (
                ie.APIResponseValidationError(
                    httpx2.Response(200, request=dummy_http_req), body="bad"
                ),
                VisionInvalidResponseError,
            ),
            (ie.APITimeoutError(request=dummy_http_req), VisionTimeoutError),
        ]

        for sdk_exc, expected_exc in no_retry_cases:
            attempts = 0

            def _raise_once(_kw: Any, err: Any = sdk_exc) -> Any:
                nonlocal attempts
                attempts += 1
                raise err

            mock_c, _ = _make_mock_sdk_client(_raise_once)
            prov = GeminiDecisionProvider(
                client=mock_c,
                api_key="AIzaSySecretToken",
                max_retries=2,
            )
            with caplog.at_level(logging.DEBUG), pytest.raises(expected_exc) as raised:
                await prov.evaluate(req)
            assert attempts == 1
            assert "AIzaSyLeakyKey123456" not in str(raised.value)
            assert "secret_tok" not in str(raised.value)
            assert "AIzaSySecretToken" not in caplog.text

        # ConnectTimeout retried cleanly up to max_retries
        conn_timeout = ie.APITimeoutError(request=dummy_http_req)
        conn_timeout.__cause__ = httpx2.ConnectTimeout("connect timeout", request=dummy_http_req)
        conn_attempts = 0
        sleeps: list[float] = []

        async def _rec_sleep(delay: float) -> None:
            sleeps.append(delay)

        def _raise_conn_timeout(_kw: Any) -> Any:
            nonlocal conn_attempts
            conn_attempts += 1
            raise conn_timeout

        mock_ct, _ = _make_mock_sdk_client(_raise_conn_timeout)
        prov_ct = GeminiDecisionProvider(
            client=mock_ct,
            api_key="AIzaSyCT",
            max_retries=2,
            initial_backoff_seconds=0.4,
            jitter_fn=lambda: 0.5,
            sleep_fn=_rec_sleep,
        )
        with pytest.raises(VisionTimeoutError):
            await prov_ct.evaluate(req)
        assert conn_attempts == 3
        assert sleeps == [0.2, 0.4]

        # Connection error retries bounded and maps to VisionProviderUnavailableError
        net_attempts = 0

        def _raise_net(_kw: Any) -> Any:
            nonlocal net_attempts
            net_attempts += 1
            raise ie.APIConnectionError(message="dns error", request=dummy_http_req)

        mock_net, _ = _make_mock_sdk_client(_raise_net)
        prov_net = GeminiDecisionProvider(
            client=mock_net,
            api_key="AIzaSyNet",
            max_retries=1,
            sleep_fn=_rec_sleep,
        )
        with pytest.raises(VisionProviderUnavailableError):
            await prov_net.evaluate(req)
        assert net_attempts == 2

        # 429 retries with Retry-After header and succeeds on 3rd attempt
        rate_attempts = 0
        rate_sleeps: list[float] = []

        async def _rec_rate_sleep(delay: float) -> None:
            rate_sleeps.append(delay)

        def _rate_then_ok(_kw: Any) -> Any:
            nonlocal rate_attempts
            rate_attempts += 1
            if rate_attempts <= 2:
                raise _http_err_cls(
                    ie.RateLimitError, 429, headers={"Retry-After": "1.5"}, msg="quota"
                )
            return _make_choice_response(req)

        mock_429, _ = _make_mock_sdk_client(_rate_then_ok)
        prov_429 = GeminiDecisionProvider(
            client=mock_429,
            api_key="AIzaSyRL",
            max_retries=2,
            max_retry_after_seconds=10.0,
            sleep_fn=_rec_rate_sleep,
        )
        res_429 = await prov_429.evaluate(req)
        assert res_429.provider_id == GEMINI_PROVIDER_ID
        assert rate_attempts == 3
        assert rate_sleeps == [1.5, 1.5]

        # 429 exceeding max_retry_after_seconds fails immediately without sleeping
        mock_excess, _ = _make_mock_sdk_client(
            lambda _kw: (_ for _ in ()).throw(
                _http_err_cls(ie.RateLimitError, 429, headers={"Retry-After": "120"})
            )
        )
        prov_excess = GeminiDecisionProvider(
            client=mock_excess,
            api_key="AIzaSyRLExcess",
            max_retries=2,
            max_retry_after_seconds=10.0,
        )
        with pytest.raises(VisionRateLimitError) as rl_exc:
            await prov_excess.evaluate(req)
        assert rl_exc.value.retry_after_seconds == 120.0

        # Cancellation releases semaphore cleanly
        started = asyncio.Event()

        async def _slow(_kw: Any) -> Any:
            started.set()
            await asyncio.sleep(5.0)
            return _make_choice_response(req)

        mock_slow, _ = _make_mock_sdk_client(_slow)
        prov_cancel = GeminiDecisionProvider(
            client=mock_slow,
            api_key="AIzaSyCancel",
            max_concurrency=1,
            max_retries=0,
        )
        task = asyncio.create_task(prov_cancel.evaluate(req))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert prov_cancel._semaphore._value == 1  # noqa: SLF001

    asyncio.run(_run())


def test_gemini_structured_explanations_and_prompt_guardrails() -> None:
    async def _run() -> None:
        req = _build_sample_request()
        captured_calls: list[dict[str, Any]] = []

        # 1) Standard zero-output-token Gemini response yields truthful None fields
        def _plain(kw: dict[str, Any]) -> Any:
            captured_calls.append(kw)
            return _make_choice_response(req)

        mock_plain, _ = _make_mock_sdk_client(_plain)
        provider = GeminiDecisionProvider(client=mock_plain, api_key="AIzaSyStructPlain")
        assert provider.prompt_version == "gemini-decision-prompt-v3"
        res_plain = await provider.evaluate(req)
        assert all(f.explanation is None for f in res_plain.findings)
        assert all(f.visual_observation is None for f in res_plain.findings)
        assert all(f.criterion_name is None for f in res_plain.findings)
        scope_text = captured_calls[0]["input"][0]["text"]
        assert "compaction density" in scope_text.lower()
        assert "material strength" in scope_text.lower()
        assert "thickness" in scope_text.lower()
        assert "inconclusive" in scope_text.lower()
        assert "insufficient_evidence" in scope_text.lower()

        # 2) Distinct structured explanation fields per criterion are preserved when supplied
        def _rich(kw: dict[str, Any]) -> Any:
            answers = {}
            for idx, qkey in enumerate(kw["questions"].keys(), start=1):
                answers[qkey] = {
                    "type": "choice",
                    "choice": (
                        VisualAssessmentOutcome.VISIBLE_ISSUE.value
                        if idx == 1
                        else VisualAssessmentOutcome.INCONCLUSIVE.value
                    ),
                    "confidence": 0.85,
                    "probabilities": {
                        VisualAssessmentOutcome.VISIBLY_SATISFIED.value: 0.05,
                        VisualAssessmentOutcome.VISIBLE_ISSUE.value: 0.85 if idx == 1 else 0.10,
                        VisualAssessmentOutcome.INCONCLUSIVE.value: 0.05 if idx == 1 else 0.80,
                        VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value: 0.05,
                    },
                    "visual_observation": f"Specific visible observation #{idx} in photo frame.",
                    "reason_flagged": f"Criterion concern #{idx}.",
                    "evidence_refs": ["img-1"],
                    "suggested_inspection_focus": f"Verify area #{idx} directly on site.",
                    "uncertainty_or_limitation": (
                        "Non-visual strength cannot be verified from photo."
                    ),
                    "explanation": f"Combined explanation #{idx}.",
                }
            return SimpleNamespace(answers=answers, usage=None, prompt_feedback=None)

        mock_rich, _ = _make_mock_sdk_client(_rich)
        rich_provider = GeminiDecisionProvider(client=mock_rich, api_key="AIzaSyStructRich")
        res_rich = await rich_provider.evaluate(req)
        assert (
            res_rich.findings[0].visual_observation
            == "Specific visible observation #1 in photo frame."
        )
        assert res_rich.findings[0].reason_flagged == "Criterion concern #1."
        assert res_rich.findings[0].evidence_refs == ("img-1",)
        assert res_rich.findings[0].suggested_inspection_focus == "Verify area #1 directly on site."
        assert res_rich.findings[0].criterion_name == req.criteria[0].name
        assert res_rich.findings[1].outcome == VisualAssessmentOutcome.INCONCLUSIVE
        assert (
            res_rich.findings[1].visual_observation
            == "Specific visible observation #2 in photo frame."
        )

        # 3) Malformed structured explanation type fails closed
        def _bad(kw: dict[str, Any]) -> Any:
            first_q = next(iter(kw["questions"].keys()))
            answers = {
                qkey: {
                    "type": "choice",
                    "choice": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                    "confidence": 0.9,
                    "probabilities": {
                        VisualAssessmentOutcome.VISIBLY_SATISFIED.value: 0.9,
                        VisualAssessmentOutcome.VISIBLE_ISSUE.value: 0.04,
                        VisualAssessmentOutcome.INCONCLUSIVE.value: 0.03,
                        VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value: 0.03,
                    },
                    **({"visual_observation": {"bad": True}} if qkey == first_q else {}),
                }
                for qkey in kw["questions"]
            }
            return SimpleNamespace(answers=answers, usage=None, prompt_feedback=None)

        mock_bad, _ = _make_mock_sdk_client(_bad)
        bad_provider = GeminiDecisionProvider(client=mock_bad, api_key="AIzaSyStructBad")
        with pytest.raises(VisionInvalidResponseError):
            await bad_provider.evaluate(req)

    asyncio.run(_run())
