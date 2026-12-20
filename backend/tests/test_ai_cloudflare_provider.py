"""Mocked HTTP tests for CloudflareClefProvider (@cf/cloudflare/clef-flash).

All tests run cleanly with ``--noconftest`` (zero live Postgres, SeaweedFS, or
Cloudflare API calls). External HTTP behavior is simulated strictly via
``httpx.MockTransport``.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
import struct
import uuid
import zlib
from io import BytesIO
from typing import Any

import httpx
import pytest
from PIL import Image

from app.ai.domain.criteria import DEFAULT_CRITERION_CATALOG
from app.ai.domain.vocabulary import EvidenceMediaMimeType, VisualAssessmentOutcome
from app.ai.providers.base import (
    ImageInput,
    InspectionCriterionRequest,
    VisionInspectionRequest,
    VisionProvider,
)
from app.ai.providers.cloudflare_clef import (
    CLEF_2_MODEL_ID,
    CLEF_2_REQUEST_MODEL,
    CLEF_FLASH_REQUEST_MODEL,
    CLOUDFLARE_PROVIDER_ID,
    DEFAULT_CLOUDFLARE_CLEF_MODEL_ID,
    MAX_CLEF_IMAGE_BYTES,
    CloudflareClefProvider,
)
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
from app.core.config import Settings


def _make_jpeg_bytes(
    width: int = 32,
    height: int = 24,
    color: tuple[int, int, int] = (40, 90, 140),
) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


def _make_png_bytes(
    width: int = 32,
    height: int = 24,
    color: tuple[int, int, int] = (180, 120, 40),
) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_header_only_large_png(width: int, height: int) -> bytes:
    """Create a tiny valid-header PNG claiming large dimensions for megapixel checks."""
    sig = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr_crc = zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data + struct.pack(">I", ihdr_crc)
    iend_crc = zlib.crc32(b"IEND") & 0xFFFFFFFF
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", iend_crc)
    return sig + ihdr + iend


def _build_sample_request(
    *,
    activity_code: str = "ROAD_CUTTING",
    requirement_code: str = "ACTIVE_EXCAVATION_SAFETY",
    image_count: int = 1,
    binary_only: bool = False,
) -> VisionInspectionRequest:
    resolution = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code=activity_code,
        requirement_code=requirement_code,
    )
    criteria = []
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
        policy_version="2026-12-v1",
        activity_name="Road Cutting & Trench Excavation",
        requirement_label="Active Excavation Safety Barricades",
        requirement_description="Photo must show active safety barriers and hazard signage.",
        photo_guidance="Stand back far enough to capture full trench perimeter.",
    )


def _success_choice_payload(request: VisionInspectionRequest) -> dict[str, Any]:
    answers: dict[str, Any] = {}
    for idx, crit in enumerate(request.criteria):
        selected = (
            VisualAssessmentOutcome.VISIBLY_SATISFIED.value
            if idx % 2 == 0
            else VisualAssessmentOutcome.INCONCLUSIVE.value
        )
        probs = {o.value: 0.05 for o in crit.allowed_outcomes}
        probs[selected] = round(1.0 - 0.05 * (len(crit.allowed_outcomes) - 1), 4)
        answers[crit.criterion_id] = {
            "type": "choice",
            "selected": selected,
            "probabilities": probs,
            "confidence": 0.88,
        }
    return {
        "success": True,
        "errors": [],
        "messages": [],
        "result": {
            "model": "clef-flash",
            "answers": answers,
            "usage": {
                "prompt_tokens": 512,
                "completion_tokens": 0,
                "total_tokens": 512,
            },
        },
    }


def test_provider_protocol_factory_and_secret_redaction() -> None:
    async def _run() -> None:
        settings = Settings(
            CLOUDFLARE_ACCOUNT_ID="cf_account_123",
            CLOUDFLARE_API_TOKEN="cf_super_secret_token_999",
            AI_INSPECTION_ENABLED=False,
            VISION_ENABLED=False,
        )
        transport = httpx.MockTransport(lambda req: pytest.fail("Init must not send HTTP requests"))
        async with httpx.AsyncClient(transport=transport) as client:
            provider = CloudflareClefProvider.from_settings(settings, http_client=client)
            assert isinstance(provider, VisionProvider)
            assert provider.provider_id == CLOUDFLARE_PROVIDER_ID
            assert provider.model_id == DEFAULT_CLOUDFLARE_CLEF_MODEL_ID
            rendered = f"{provider!r} {provider!s}"
            assert "cf_super_secret_token_999" not in rendered
            assert "cf_account_123" not in rendered
            assert "credentials_configured=True" in rendered

            missing_creds = CloudflareClefProvider(
                http_client=client,
                account_id=None,
                api_token=None,
            )
            req = _build_sample_request()
            with pytest.raises(VisionAuthenticationError) as exc_info:
                await missing_creds.evaluate(req)
            assert exc_info.value.code == "vision_authentication_failed"
            assert exc_info.value.retryable is False

    asyncio.run(_run())


def test_request_construction_and_sanitized_state_no_leakage(
    caplog: pytest.LogCaptureFixture,
) -> None:
    captured_requests: list[httpx.Request] = []
    req = _build_sample_request(image_count=2)

    async def _run() -> None:
        def handler(http_req: httpx.Request) -> httpx.Response:
            captured_requests.append(http_req)
            return httpx.Response(200, json=_success_choice_payload(req))

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-abc-123",
                api_token="tok-secret-xyz",
            )
            with caplog.at_level(logging.DEBUG):
                result = await provider.evaluate(req)

        assert len(captured_requests) == 1
        sent = captured_requests[0]
        assert sent.method == "POST"
        assert (
            str(sent.url)
            == "https://api.cloudflare.com/client/v4/accounts/acct-abc-123/ai/run/@cf/cloudflare/clef-flash"
        )
        assert sent.headers["Authorization"] == "Bearer tok-secret-xyz"
        assert sent.headers["Content-Type"] == "application/json"

        payload = json.loads(sent.content.decode("utf-8"))
        assert payload["model"] == CLEF_FLASH_REQUEST_MODEL
        assert len(payload["images"]) == 2
        assert payload["images"][0] == (
            "data:image/jpeg;base64,"
            + base64.b64encode(req.images[0].image_bytes).decode("ascii")
        )
        assert payload["images"][1] == (
            "data:image/png;base64,"
            + base64.b64encode(req.images[1].image_bytes).decode("ascii")
        )

        # Sanitized state & opaque image_ref boundary
        state = payload["state"]
        assert state["work_activity_code"] == "ROAD_CUTTING"
        assert state["evidence_requirement_code"] == "ACTIVE_EXCAVATION_SAFETY"
        assert state["work_activity_name"] == "Road Cutting & Trench Excavation"
        assert state["evidence_requirement_label"] == "Active Excavation Safety Barricades"
        assert state["image_count"] == 2
        raw_payload_text = sent.content.decode("utf-8")
        assert "img-1" not in raw_payload_text
        assert "img-2" not in raw_payload_text
        for forbidden_term in (
            "evidence_id",
            "project_id",
            "work_package_id",
            "work_zone_id",
            "latitude",
            "longitude",
            "presigned",
            "object_key",
            "seaweedfs",
            "tok-secret-xyz",
        ):
            assert forbidden_term not in raw_payload_text

        # Typed Clef choice questions match request criteria strictly
        questions = payload["questions"]
        assert set(questions.keys()) == {c.criterion_id for c in req.criteria}
        for c in req.criteria:
            q = questions[c.criterion_id]
            assert q["type"] == "choice"
            assert c.description in q["instructions"]
            assert set(q["criteria"].keys()) == {o.value for o in c.allowed_outcomes}
            assert "NOT_VISUALLY_VERIFIABLE" not in q["criteria"]
            assert "APPROVED" not in q["criteria"]

        # Normalized response alignment
        result.validate_against_request(req)
        assert result.provider_id == CLOUDFLARE_PROVIDER_ID
        assert result.model_id == DEFAULT_CLOUDFLARE_CLEF_MODEL_ID
        assert result.usage is not None
        assert result.usage.input_tokens == 512
        assert all(f.explanation is None for f in result.findings)

        # Logs must never contain token, Authorization header, base64 image data, or raw body
        assert "tok-secret-xyz" not in caplog.text
        assert "Authorization" not in caplog.text
        assert "data:image/" not in caplog.text
        ai_logs = "\n".join(
            rec.getMessage() for rec in caplog.records if rec.name.startswith("app.ai")
        )
        assert "acct-abc-123" not in ai_logs

    asyncio.run(_run())


def test_request_rejects_prohibited_criteria_and_model_limits() -> None:
    async def _run() -> None:
        called = False

        def handler(_req: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(200, json={})

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
            )
            base_req = _build_sample_request()

            # Non-visual outcome constructed directly via model_construct must still be blocked
            bad_crit = InspectionCriterionRequest.model_construct(
                criterion_id="ROAD_CUTTING.NON_VISUAL",
                name="Compaction Test",
                description="Density measurement",
                allowed_outcomes=(
                    VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,
                ),
                inspection_guidance=None,
            )
            bad_req_non_visual = VisionInspectionRequest.model_construct(
                correlation_id=uuid.uuid4(),
                activity_code="ROAD_CUTTING",
                requirement_code="ACTIVE_EXCAVATION_SAFETY",
                criteria=(bad_crit,),
                images=base_req.images,
                policy_version="2026-12-v1",
                activity_name=None,
                requirement_label=None,
                requirement_description=None,
                photo_guidance=None,
            )
            with pytest.raises(VisionInvalidRequestError):
                await provider.evaluate(bad_req_non_visual)

            # > 4 images rejected
            too_many_imgs = _build_sample_request(image_count=5)
            with pytest.raises(VisionInvalidRequestError, match="at most 4 images"):
                await provider.evaluate(too_many_imgs)

            # > 4 MiB single image rejected
            oversize_bytes = b"\xff\xd8\xff\xe0" + (b"0" * MAX_CLEF_IMAGE_BYTES)
            oversize_req = VisionInspectionRequest(
                correlation_id=uuid.uuid4(),
                activity_code="ROAD_CUTTING",
                requirement_code="ACTIVE_EXCAVATION_SAFETY",
                criteria=base_req.criteria,
                images=(
                    ImageInput(
                        image_ref="img-1",
                        content_type=EvidenceMediaMimeType.JPEG,
                        image_bytes=oversize_bytes,
                    ),
                ),
            )
            with pytest.raises(VisionInvalidRequestError, match="byte limit"):
                await provider.evaluate(oversize_req)

            # > 8 MiB decoded total (e.g. 3 valid images totaling 9 MiB)
            three_mb_bytes = _make_png_bytes(64, 64) + (b"\x00" * (3 * 1024 * 1024))
            over_total_req = VisionInspectionRequest(
                correlation_id=uuid.uuid4(),
                activity_code="ROAD_CUTTING",
                requirement_code="ACTIVE_EXCAVATION_SAFETY",
                criteria=base_req.criteria,
                images=tuple(
                    ImageInput(
                        image_ref=f"img-{i + 1}",
                        content_type=EvidenceMediaMimeType.PNG,
                        image_bytes=three_mb_bytes,
                    )
                    for i in range(3)
                ),
            )
            with pytest.raises(VisionInvalidRequestError, match="Total decoded image size"):
                await provider.evaluate(over_total_req)

            # > 16 MP image rejected cleanly via header dimension check
            huge_dim_png = _make_header_only_large_png(5000, 4000)  # 20 MP
            huge_dim_req = VisionInspectionRequest(
                correlation_id=uuid.uuid4(),
                activity_code="ROAD_CUTTING",
                requirement_code="ACTIVE_EXCAVATION_SAFETY",
                criteria=base_req.criteria,
                images=(
                    ImageInput(
                        image_ref="img-1",
                        content_type=EvidenceMediaMimeType.PNG,
                        image_bytes=huge_dim_png,
                    ),
                ),
            )
            with pytest.raises(VisionInvalidRequestError, match="pixel limit"):
                await provider.evaluate(huge_dim_req)

            assert called is False

    asyncio.run(_run())


def test_response_parsing_noul_and_validation_failures() -> None:
    async def _run() -> None:
        # 1. Valid noul mode evaluation with 2 binary criteria
        base_binary = _build_sample_request(binary_only=True)
        second_crit = InspectionCriterionRequest(
            criterion_id="ROAD_CUTTING.BARRIER_VISIBILITY",
            name="Barrier Visibility",
            description="Safety barriers must remain clearly visible around the trench.",
            allowed_outcomes=(
                VisualAssessmentOutcome.VISIBLY_SATISFIED,
                VisualAssessmentOutcome.VISIBLE_ISSUE,
            ),
        )
        binary_req = VisionInspectionRequest(
            correlation_id=base_binary.correlation_id,
            activity_code=base_binary.activity_code,
            requirement_code=base_binary.requirement_code,
            criteria=(base_binary.criteria[0], second_crit),
            images=base_binary.images,
            policy_version=base_binary.policy_version,
        )
        qid_0 = binary_req.criteria[0].criterion_id
        qid_1 = binary_req.criteria[1].criterion_id

        def noul_handler(http_req: httpx.Request) -> httpx.Response:
            body = json.loads(http_req.content.decode("utf-8"))
            assert body["questions"][qid_0]["type"] == "noul"
            assert body["questions"][qid_1]["type"] == "noul"
            return httpx.Response(
                200,
                json={
                    "success": True,
                    "errors": [],
                    "messages": [],
                    "result": {
                        "model": "clef-flash",
                        "answers": {
                            qid_0: {"type": "noul", "noul": 0.91},
                            qid_1: {"type": "noul", "noul": 0.20},
                        },
                    },
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(noul_handler)) as client:
            noul_provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                use_noul_for_binary=True,
            )
            res = await noul_provider.evaluate(binary_req)
            res.validate_against_request(binary_req)
            assert res.findings[0].outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED
            assert res.findings[1].outcome == VisualAssessmentOutcome.VISIBLE_ISSUE
            assert res.findings[0].outcome_probabilities == {
                VisualAssessmentOutcome.VISIBLY_SATISFIED: 0.91,
                VisualAssessmentOutcome.VISIBLE_ISSUE: 0.09,
            }

        # 2. Malformed responses for choice mode must fail closed with VisionInvalidResponseError
        base_choice = _build_sample_request()
        choice_req = VisionInspectionRequest(
            correlation_id=base_choice.correlation_id,
            activity_code=base_choice.activity_code,
            requirement_code=base_choice.requirement_code,
            criteria=(
                base_choice.criteria[0],
                InspectionCriterionRequest(
                    criterion_id="ROAD_CUTTING.BARRIER_VISIBILITY",
                    name="Barrier Visibility",
                    description="Safety barriers must remain clearly visible around the trench.",
                    allowed_outcomes=base_choice.criteria[0].allowed_outcomes,
                ),
            ),
            images=base_choice.images,
            policy_version=base_choice.policy_version,
        )
        valid_answers = _success_choice_payload(choice_req)["result"]["answers"]
        first_qid = choice_req.criteria[0].criterion_id

        bad_payloads: list[tuple[str, httpx.Response]] = [
            ("invalid json", httpx.Response(200, content=b"{not-json")),
            ("non-dict json", httpx.Response(200, json=["unexpected"])),
            (
                "missing result",
                httpx.Response(200, json={"success": True, "errors": [], "messages": []}),
            ),
            (
                "wrong model",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {"model": "llama-3", "answers": valid_answers},
                    },
                ),
            ),
            (
                "missing answer",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {
                            "model": "clef-flash",
                            "answers": {first_qid: valid_answers[first_qid]},
                        },
                    },
                ),
            ),
            (
                "unexpected question id",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {
                            "model": "clef-flash",
                            "answers": {
                                **valid_answers,
                                "UNKNOWN_Q": {"selected": "VISIBLE_ISSUE"},
                            },
                        },
                    },
                ),
            ),
            (
                "invalid outcome",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {
                            "model": "clef-flash",
                            "answers": {
                                **valid_answers,
                                first_qid: {"type": "choice", "selected": "APPROVED"},
                            },
                        },
                    },
                ),
            ),
            (
                "bool confidence",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {
                            "model": "clef-flash",
                            "answers": {
                                **valid_answers,
                                first_qid: {
                                    "type": "choice",
                                    "selected": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                                    "confidence": True,
                                },
                            },
                        },
                    },
                ),
            ),
            (
                "probabilities out of range / wrong sum",
                httpx.Response(
                    200,
                    json={
                        "success": True,
                        "result": {
                            "model": "clef-flash",
                            "answers": {
                                **valid_answers,
                                first_qid: {
                                    "type": "choice",
                                    "selected": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                                    "probabilities": {
                                        o.value: 0.5
                                        for o in choice_req.criteria[0].allowed_outcomes
                                    },
                                },
                            },
                        },
                    },
                ),
            ),
        ]

        for label, bad_resp in bad_payloads:
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _r, resp=bad_resp: resp)
            ) as client:
                provider = CloudflareClefProvider(
                    http_client=client,
                    account_id="acct-1",
                    api_token="tok-1",
                )
                with pytest.raises(VisionInvalidResponseError, match=".") as exc_info:
                    await provider.evaluate(choice_req)
                assert exc_info.value.code == "vision_invalid_response", label

    asyncio.run(_run())


def test_http_errors_retry_safety_and_backoff_jitter() -> None:
    async def _run() -> None:
        req = _build_sample_request()

        # 401, 403, 400, 502 must NOT be retried
        cases: list[tuple[int, dict[str, Any] | bytes, type[Exception]]] = [
            (
                401,
                {
                    "success": False,
                    "errors": [{"code": 10000, "message": "Auth Bearer tok-secret"}],
                },
                VisionAuthenticationError,
            ),
            (
                403,
                {"success": False, "errors": [{"code": 9109, "message": "Forbidden"}]},
                VisionPermissionError,
            ),
            (
                400,
                {"success": False, "errors": [{"code": 7000, "message": "Bad input"}]},
                VisionInvalidRequestError,
            ),
            (
                502,
                b"<html><body>Bad Gateway SECRET_RAW_HTML</body></html>",
                VisionTemporaryUpstreamError,
            ),
        ]
        for status_code, body, expected_exc in cases:
            attempts = 0

            def err_handler(
                _r: httpx.Request,
                sc: int = status_code,
                b: Any = body,
            ) -> httpx.Response:
                nonlocal attempts
                attempts += 1
                if isinstance(b, bytes):
                    return httpx.Response(sc, content=b)
                return httpx.Response(sc, json=b)

            async with httpx.AsyncClient(transport=httpx.MockTransport(err_handler)) as client:
                provider = CloudflareClefProvider(
                    http_client=client,
                    account_id="acct-1",
                    api_token="tok-secret",
                    max_retries=2,
                )
                with pytest.raises(expected_exc) as exc_info:
                    await provider.evaluate(req)
                assert attempts == 1
                assert "tok-secret" not in str(exc_info.value)
                assert "SECRET_RAW_HTML" not in str(exc_info.value)

        # 429 respects Retry-After, uses bounded backoff + jitter, and recovers on retry
        sleep_calls: list[float] = []

        async def record_sleep(delay: float) -> None:
            sleep_calls.append(delay)

        rate_attempts = 0

        def rate_then_ok(_r: httpx.Request) -> httpx.Response:
            nonlocal rate_attempts
            rate_attempts += 1
            if rate_attempts <= 2:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "1.5"},
                    json={
                        "success": False,
                        "errors": [{"code": 429, "message": "Too many requests"}],
                    },
                )
            return httpx.Response(200, json=_success_choice_payload(req))

        async with httpx.AsyncClient(transport=httpx.MockTransport(rate_then_ok)) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_retries=2,
                initial_backoff_seconds=0.5,
                max_backoff_seconds=4.0,
                max_retry_after_seconds=10.0,
                sleep_fn=record_sleep,
                jitter_fn=lambda: 0.75,
            )
            res = await provider.evaluate(req)
            assert res.provider_id == CLOUDFLARE_PROVIDER_ID
            assert rate_attempts == 3
            assert sleep_calls == [1.5, 1.5]

        # 429 with excessive Retry-After fails immediately without sleeping beyond cap
        sleep_excess: list[float] = []
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(429, headers={"Retry-After": "120"})
            )
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_retries=2,
                max_retry_after_seconds=10.0,
                sleep_fn=lambda d: sleep_excess.append(d) or asyncio.sleep(0),  # type: ignore[func-returns-value]
            )
            with pytest.raises(VisionRateLimitError) as rl_exc:
                await provider.evaluate(req)
            assert rl_exc.value.retry_after_seconds == 120.0
            assert sleep_excess == []

        # ConnectTimeout retried safely; ReadTimeout NOT blindly retried
        connect_attempts = 0
        connect_sleeps: list[float] = []

        def connect_timeout_handler(http_req: httpx.Request) -> httpx.Response:
            nonlocal connect_attempts
            connect_attempts += 1
            raise httpx.ConnectTimeout("connect timed out", request=http_req)

        async def _rec_conn_sleep(delay: float) -> None:
            connect_sleeps.append(delay)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(connect_timeout_handler)
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_retries=2,
                initial_backoff_seconds=0.4,
                max_backoff_seconds=2.0,
                sleep_fn=_rec_conn_sleep,
                jitter_fn=lambda: 0.5,
            )
            with pytest.raises(VisionTimeoutError):
                await provider.evaluate(req)
            assert connect_attempts == 3
            assert connect_sleeps == [0.2, 0.4]

        read_attempts = 0

        def read_timeout_handler(http_req: httpx.Request) -> httpx.Response:
            nonlocal read_attempts
            read_attempts += 1
            raise httpx.ReadTimeout("read timed out", request=http_req)

        async with httpx.AsyncClient(transport=httpx.MockTransport(read_timeout_handler)) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_retries=2,
            )
            with pytest.raises(VisionTimeoutError) as rt_exc:
                await provider.evaluate(req)
            assert read_attempts == 1
            assert rt_exc.value.retryable is False

        # ConnectError retried safely and maps to VisionProviderUnavailableError
        conn_err_attempts = 0

        def conn_err_handler(http_req: httpx.Request) -> httpx.Response:
            nonlocal conn_err_attempts
            conn_err_attempts += 1
            raise httpx.ConnectError("dns fail", request=http_req)

        async def _no_sleep(_d: float) -> None:
            return None

        async with httpx.AsyncClient(transport=httpx.MockTransport(conn_err_handler)) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_retries=1,
                sleep_fn=_no_sleep,
            )
            with pytest.raises(VisionProviderUnavailableError):
                await provider.evaluate(req)
            assert conn_err_attempts == 2

    asyncio.run(_run())


def test_concurrency_limit_and_cancellation_release() -> None:
    async def _run() -> None:
        req = _build_sample_request()
        in_flight = 0
        max_in_flight = 0
        call_num = 0

        class SlowAsyncTransport(httpx.AsyncBaseTransport):
            async def handle_async_request(self, http_req: httpx.Request) -> httpx.Response:
                nonlocal in_flight, max_in_flight, call_num
                call_num += 1
                idx = call_num
                in_flight += 1
                max_in_flight = max(max_in_flight, in_flight)
                try:
                    await asyncio.sleep(0.03)
                    if idx == 1:
                        return httpx.Response(500, json={"success": False, "errors": []})
                    return httpx.Response(200, json=_success_choice_payload(req))
                finally:
                    in_flight -= 1

        async with httpx.AsyncClient(transport=SlowAsyncTransport()) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                max_concurrency=2,
                max_retries=0,
            )

            outcomes = await asyncio.gather(
                provider.evaluate(req),
                provider.evaluate(req),
                provider.evaluate(req),
                provider.evaluate(req),
                provider.evaluate(req),
                return_exceptions=True,
            )
            assert max_in_flight <= 2
            assert isinstance(outcomes[0], VisionTemporaryUpstreamError)
            assert sum(1 for item in outcomes[1:] if not isinstance(item, Exception)) == 4

            # Cancellation must propagate cleanly AND release semaphore slots
            started = asyncio.Event()

            class CancelTransport(httpx.AsyncBaseTransport):
                async def handle_async_request(self, http_req: httpx.Request) -> httpx.Response:
                    started.set()
                    await asyncio.sleep(5.0)
                    return httpx.Response(200, json=_success_choice_payload(req))

            async with httpx.AsyncClient(transport=CancelTransport()) as cancel_client:
                cancel_provider = CloudflareClefProvider(
                    http_client=cancel_client,
                    account_id="acct-1",
                    api_token="tok-1",
                    max_concurrency=1,
                    max_retries=0,
                )
                task = asyncio.create_task(cancel_provider.evaluate(req))
                await started.wait()
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task

                # Verify semaphore slot was released after cancellation
                assert cancel_provider._semaphore._value == 1  # noqa: SLF001

    asyncio.run(_run())


def test_http_200_success_false_usage_errors_and_question_cap() -> None:
    async def _run() -> None:
        base_req = _build_sample_request()
        first_qid = base_req.criteria[0].criterion_id
        valid_answers = _success_choice_payload(base_req)["result"]["answers"]

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={
                        "success": False,
                        "errors": [{"code": 10000, "message": "Token expired Bearer tok-abc"}],
                    },
                )
            )
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            with pytest.raises(VisionAuthenticationError) as err:
                await provider.evaluate(base_req)
            assert "tok-abc" not in str(err.value)

        for bad_resp in (
            httpx.Response(
                200,
                json={"success": False, "errors": [{"code": 5001, "message": "Model failure"}]},
            ),
            httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "model": "clef-flash",
                        "answers": valid_answers,
                        "usage": {"input_tokens": True},
                    },
                },
            ),
            httpx.Response(
                200,
                json={
                    "success": True,
                    "result": {
                        "model": "clef-flash",
                        "answers": {
                            first_qid: {
                                "type": "noul",
                                "selected": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                            }
                        },
                    },
                },
            ),
        ):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(lambda _r, resp=bad_resp: resp)
            ) as client:
                provider = CloudflareClefProvider(
                    http_client=client, account_id="acct-1", api_token="tok-1"
                )
                with pytest.raises(VisionInvalidResponseError):
                    await provider.evaluate(base_req)

        # >64 criteria must fail pre-flight with VisionInvalidRequestError
        many_criteria = tuple(
            InspectionCriterionRequest(
                criterion_id=f"ROAD_CUTTING.CRIT_{i:02d}",
                name=f"Criterion {i}",
                description="Check visible element in photo.",
                allowed_outcomes=(
                    VisualAssessmentOutcome.VISIBLY_SATISFIED,
                    VisualAssessmentOutcome.VISIBLE_ISSUE,
                ),
            )
            for i in range(65)
        )
        many_req = VisionInspectionRequest(
            correlation_id=uuid.uuid4(),
            activity_code="ROAD_CUTTING",
            requirement_code="ACTIVE_EXCAVATION_SAFETY",
            criteria=many_criteria,
            images=base_req.images,
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: pytest.fail("Should not call HTTP"))
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            with pytest.raises(VisionInvalidRequestError, match="at most 64 questions"):
                await provider.evaluate(many_req)

    asyncio.run(_run())


def test_official_clef_flash_choice_schema_and_conflicting_fields() -> None:
    req = _build_sample_request(image_count=1)
    answers: dict[str, Any] = {}
    for crit in req.criteria:
        probs = {o.value: 0.05 for o in crit.allowed_outcomes}
        chosen = VisualAssessmentOutcome.VISIBLY_SATISFIED.value
        probs[chosen] = round(1.0 - 0.05 * (len(crit.allowed_outcomes) - 1), 4)
        answers[crit.criterion_id] = {
            "type": "choice",
            "choice": chosen,
            "probabilities": probs,
            "confidence": 0.91,
        }

    async def _run() -> None:
        official_resp = httpx.Response(
            200,
            json={
                "success": True,
                "errors": [],
                "messages": [],
                "result": {
                    "model": "clef-flash",
                    "answers": answers,
                    "usage": {"input_tokens": 310, "output_tokens": 0},
                },
            },
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: official_resp)
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            result = await provider.evaluate(req)
            result.validate_against_request(req)
            assert result.findings[0].outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED
            assert result.findings[0].confidence == pytest.approx(0.91)
            assert result.usage is not None
            assert result.usage.input_tokens == 310
            assert result.usage.output_tokens == 0

        first_qid = req.criteria[0].criterion_id
        conflict_answers = dict(answers)
        conflict_answers[first_qid] = {
            **answers[first_qid],
            "selected": VisualAssessmentOutcome.VISIBLE_ISSUE.value,
        }
        conflict_resp = httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": "clef-flash",
                    "answers": conflict_answers,
                    "usage": {"input_tokens": 310, "output_tokens": 0},
                },
            },
        )
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _r: conflict_resp)
        ) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            with pytest.raises(VisionInvalidResponseError, match="conflicting"):
                await provider.evaluate(req)

    asyncio.run(_run())


def test_clef_2_model_selector_and_response_validation() -> None:
    req = _build_sample_request()
    captured: dict[str, Any] = {}

    def _handler(http_req: httpx.Request) -> httpx.Response:
        captured["url"] = str(http_req.url)
        captured["body"] = json.loads(http_req.content.decode("utf-8"))
        answers = {
            c.criterion_id: {
                "type": "choice",
                "choice": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                "probabilities": {
                    VisualAssessmentOutcome.VISIBLY_SATISFIED.value: 0.88,
                    VisualAssessmentOutcome.VISIBLE_ISSUE.value: 0.06,
                    VisualAssessmentOutcome.INCONCLUSIVE.value: 0.04,
                    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value: 0.02,
                },
                "confidence": 0.88,
            }
            for c in req.criteria
        }
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": CLEF_2_REQUEST_MODEL,
                    "answers": answers,
                    "usage": {"input_tokens": 280, "output_tokens": 0},
                },
            },
        )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            provider = CloudflareClefProvider(
                http_client=client,
                account_id="acct-1",
                api_token="tok-1",
                model_id=CLEF_2_MODEL_ID,
            )
            result = await provider.evaluate(req)
            result.validate_against_request(req)
            assert result.model_id == CLEF_2_MODEL_ID
            assert result.findings[0].outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED

    asyncio.run(_run())
    assert captured["url"].endswith(f"/ai/run/{CLEF_2_MODEL_ID}")
    assert captured["body"]["model"] == CLEF_2_REQUEST_MODEL


def test_clef_structured_explanations_and_prompt_guardrails() -> None:
    req = _build_sample_request()
    captured_payloads: list[dict[str, Any]] = []

    def _handler_rich(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_payloads.append(body)
        answers = {}
        for idx, qid in enumerate(body["questions"].keys(), start=1):
            answers[qid] = {
                "type": "choice",
                "choice": (
                    VisualAssessmentOutcome.VISIBLE_ISSUE.value
                    if idx == 1
                    else VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value
                ),
                "confidence": 0.77,
                "probabilities": {
                    VisualAssessmentOutcome.VISIBLY_SATISFIED.value: 0.06,
                    VisualAssessmentOutcome.VISIBLE_ISSUE.value: 0.80 if idx == 1 else 0.08,
                    VisualAssessmentOutcome.INCONCLUSIVE.value: 0.07,
                    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value: 0.07 if idx == 1 else 0.79,
                },
                "visual_observation": f"Clef visual finding #{idx}.",
                "reason_flagged": f"Flag reason #{idx}.",
                "evidence_refs": ["img-1"],
                "suggested_inspection_focus": f"Check focus #{idx}.",
                "uncertainty_or_limitation": "Photograph cannot verify depth or compaction.",
            }
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {
                    "model": CLEF_FLASH_REQUEST_MODEL,
                    "answers": answers,
                    "usage": {"input_tokens": 300, "output_tokens": 0},
                },
            },
        )

    def _handler_malformed(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        first_qid = next(iter(body["questions"].keys()))
        answers = {
            qid: {
                "type": "choice",
                "choice": VisualAssessmentOutcome.VISIBLY_SATISFIED.value,
                "confidence": 0.9,
                "probabilities": {
                    VisualAssessmentOutcome.VISIBLY_SATISFIED.value: 0.9,
                    VisualAssessmentOutcome.VISIBLE_ISSUE.value: 0.04,
                    VisualAssessmentOutcome.INCONCLUSIVE.value: 0.03,
                    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE.value: 0.03,
                },
                **({"evidence_refs": ["not a valid ref!"]} if qid == first_qid else {}),
            }
            for qid in body["questions"]
        }
        return httpx.Response(
            200,
            json={
                "success": True,
                "result": {"model": CLEF_FLASH_REQUEST_MODEL, "answers": answers},
            },
        )

    async def _run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler_rich)) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            assert provider.prompt_version == "clef-prompt-v3"
            result = await provider.evaluate(req)
            assert result.findings[0].visual_observation == "Clef visual finding #1."
            assert result.findings[0].reason_flagged == "Flag reason #1."
            assert result.findings[0].evidence_refs == ("img-1",)
            assert result.findings[0].suggested_inspection_focus == "Check focus #1."
            assert result.findings[0].criterion_name == req.criteria[0].name
            assert result.findings[1].outcome == VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE
            note = captured_payloads[0]["state"]["inspection_scope_note"].lower()
            assert "compaction density" in note
            assert "material strength" in note
            assert "thickness" in note

        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler_malformed)) as client:
            provider = CloudflareClefProvider(
                http_client=client, account_id="acct-1", api_token="tok-1"
            )
            with pytest.raises(VisionInvalidResponseError):
                await provider.evaluate(req)

    asyncio.run(_run())
