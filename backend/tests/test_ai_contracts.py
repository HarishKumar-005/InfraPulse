"""Offline unit tests for provider-independent AI inspection contracts (AI-01.2)."""
from __future__ import annotations

import ast
import asyncio
import logging
import math
import uuid
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.ai.domain import (
    DEFAULT_CRITERION_CATALOG,
    DEFAULT_INSPECTION_POLICY_VERSION,
    DEFAULT_VISUAL_PERMITTED_OUTCOMES,
    AdvisoryPolicyMetadata,
    AIExecutionStatus,
    CriterionResolutionStatus,
    EvidenceMediaMimeType,
    InspectionCriterion,
    RequiredEvidenceKind,
    VerificationMethod,
    VisualAssessmentOutcome,
    evaluate_advisory_policy,
    filter_visual_criteria,
    validate_criterion_outcome,
)
from app.ai.providers import (
    CriterionFinding,
    ImageInput,
    InspectionCriterionRequest,
    ProviderUsageMetadata,
    VisionAuthenticationError,
    VisionInspectionRequest,
    VisionInspectionResult,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionProvider,
    VisionProviderError,
    VisionProviderUnavailableError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
    VisionTimeoutError,
)

_SAMPLE_JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF_SECRET_PAYLOAD"
_SAMPLE_PNG = b"\x89PNG\r\n\x1a\nPNG_SECRET_PAYLOAD"


def _make_visual_criterion(
    *,
    criterion_id: str = "ROAD_RESTORATION.CUSTOM_CHECK.VISUAL_TEST",
    activity_code: str = "ROAD_RESTORATION",
    requirement_code: str = "CUSTOM_CHECK",
) -> InspectionCriterion:
    return InspectionCriterion(
        criterion_id=criterion_id,
        name="Custom Visual Check",
        description="Verify visible surface condition.",
        activity_code=activity_code,
        requirement_code=requirement_code,
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance="Capture well-lit perpendicular view.",
    )


class _MinimalFakeVisionProvider:
    """In-memory fake VisionProvider used solely to test interface conformance."""

    def __init__(self, *, provider_id: str = "fake_vision", model_id: str = "fake-v1") -> None:
        self._provider_id = provider_id
        self._model_id = model_id

    @property
    def provider_id(self) -> str:
        return self._provider_id

    @property
    def model_id(self) -> str:
        return self._model_id

    async def evaluate(self, request: VisionInspectionRequest) -> VisionInspectionResult:
        findings = tuple(
            CriterionFinding(
                criterion_id=criterion.criterion_id,
                outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
                confidence=0.82,
                explanation="Visible elements match criterion guidance.",
            )
            for criterion in request.criteria
        )
        return VisionInspectionResult(
            correlation_id=request.correlation_id,
            findings=findings,
            provider_id=self._provider_id,
            model_id=self._model_id,
            model_version="1.0.0",
            latency_ms=42,
            usage=ProviderUsageMetadata(input_tokens=120, output_tokens=30, total_tokens=150),
        )


def test_assessment_vocabulary_enums_and_qa_separation() -> None:
    assert [s.value for s in AIExecutionStatus] == ["PENDING", "COMPLETED", "FAILED"]
    assert {o.value for o in VisualAssessmentOutcome} == {
        "VISIBLY_SATISFIED",
        "VISIBLE_ISSUE",
        "INCONCLUSIVE",
        "INSUFFICIENT_EVIDENCE",
        "NOT_VISUALLY_VERIFIABLE",
    }
    # AI vocabulary must never include human QA acceptance/rejection or payment states.
    forbidden = {"APPROVED", "REJECTED", "ACCEPTED", "REWORK_REQUIRED", "PAYMENT_RELEASED"}
    assert forbidden.isdisjoint({o.value for o in VisualAssessmentOutcome})
    assert forbidden.isdisjoint({s.value for s in AIExecutionStatus})

    assert {m.value for m in VerificationMethod} == {
        "VISUAL",
        "INSTRUMENT_OR_DOCUMENT",
        "DETERMINISTIC",
    }
    assert {k.value for k in RequiredEvidenceKind} == {
        "PHOTOGRAPH",
        "CALIBRATED_GAUGE_PHOTO",
        "FIELD_INSTRUMENT_RECORD",
        "DOCUMENT_CERTIFICATE",
        "SYSTEM_TELEMETRY",
    }
    assert {t.value for t in EvidenceMediaMimeType} == {"image/jpeg", "image/png"}


def test_criterion_validation_rules() -> None:
    valid = _make_visual_criterion()
    assert valid.is_visually_assessable is True
    assert valid.policy_version == DEFAULT_INSPECTION_POLICY_VERSION

    # Visual criteria cannot permit NOT_VISUALLY_VERIFIABLE
    with pytest.raises(ValidationError):
        InspectionCriterion(
            criterion_id="ROAD_CUTTING.TEST.BAD_VISUAL",
            name="Bad Visual",
            description="Invalid visual criterion.",
            activity_code="ROAD_CUTTING",
            requirement_code="TEST",
            verification_method=VerificationMethod.VISUAL,
            required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
            permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        )

    # Visual criteria require photographic evidence
    with pytest.raises(ValidationError):
        InspectionCriterion(
            criterion_id="ROAD_CUTTING.TEST.BAD_EVIDENCE_KIND",
            name="Bad Evidence Kind",
            description="Invalid evidence kind.",
            activity_code="ROAD_CUTTING",
            requirement_code="TEST",
            verification_method=VerificationMethod.VISUAL,
            required_evidence_type=RequiredEvidenceKind.DOCUMENT_CERTIFICATE,
            permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        )

    # Instrument / deterministic criteria must only permit NOT_VISUALLY_VERIFIABLE
    with pytest.raises(ValidationError):
        InspectionCriterion(
            criterion_id="ROAD_CUTTING.TEST.BAD_INSTRUMENT",
            name="Bad Instrument",
            description="Instrument check incorrectly permitting visual pass.",
            activity_code="ROAD_CUTTING",
            requirement_code="TEST",
            verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
            required_evidence_type=RequiredEvidenceKind.FIELD_INSTRUMENT_RECORD,
            permitted_outcomes=(VisualAssessmentOutcome.VISIBLY_SATISFIED,),
        )

    # Blank or null-byte descriptions are rejected
    with pytest.raises(ValidationError):
        InspectionCriterion(
            criterion_id="ROAD_CUTTING.TEST.BLANK_DESC",
            name="Blank",
            description="   ",
            activity_code="ROAD_CUTTING",
            requirement_code="TEST",
            verification_method=VerificationMethod.VISUAL,
            required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
            permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        )


def test_visual_instrument_and_deterministic_separation() -> None:
    visual_crit = _make_visual_criterion()
    instrument_crit = InspectionCriterion(
        criterion_id="ROAD_RESTORATION.CUSTOM_CHECK.COMPACTION_TEST",
        name="Compaction Test",
        description="Proctor density measurement.",
        activity_code="ROAD_RESTORATION",
        requirement_code="CUSTOM_CHECK",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.FIELD_INSTRUMENT_RECORD,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
    )
    deterministic_crit = InspectionCriterion(
        criterion_id="ROAD_RESTORATION.CUSTOM_CHECK.GEOFENCE_CHECK",
        name="Geofence Check",
        description="PostGIS boundary check.",
        activity_code="ROAD_RESTORATION",
        requirement_code="CUSTOM_CHECK",
        verification_method=VerificationMethod.DETERMINISTIC,
        required_evidence_type=RequiredEvidenceKind.SYSTEM_TELEMETRY,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
    )

    policy = AdvisoryPolicyMetadata()
    assert policy.allow_autonomous_approval is False
    assert policy.requires_human_inspector_decision is True
    assert policy.confidence_is_engineering_quality is False

    submittable = filter_visual_criteria([visual_crit, instrument_crit, deterministic_crit])
    assert submittable == (visual_crit,)

    decision = evaluate_advisory_policy([visual_crit, instrument_crit, deterministic_crit])
    assert decision.has_visual_checks is True
    assert decision.submittable_visual_criteria == (visual_crit,)
    assert decision.excluded_non_visual_criteria == (instrument_crit, deterministic_crit)

    with pytest.raises(ValueError, match="cannot be submitted"):
        InspectionCriterionRequest.from_criterion(instrument_crit)
    with pytest.raises(ValueError, match="cannot be submitted"):
        InspectionCriterionRequest.from_criterion(deterministic_crit)

    assert (
        validate_criterion_outcome(
            criterion=instrument_crit,
            outcome=VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,
        )
        == VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE
    )
    with pytest.raises(ValueError, match="not permitted"):
        validate_criterion_outcome(
            criterion=instrument_crit,
            outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
        )


def test_seeded_requirement_mapping_and_extensibility() -> None:
    expected_pairs = [
        ("ROAD_CUTTING", "TRENCH_MARKOUT", True, False),
        ("ROAD_CUTTING", "ACTIVE_EXCAVATION_SAFETY", True, False),
        ("ROAD_CUTTING", "TRENCH_COMPLETION", True, True),
        ("UNDERGROUND_CABLE_INSTALLATION", "TRENCH_BEDDING", True, True),
        ("UNDERGROUND_CABLE_INSTALLATION", "CONDUIT_PLACEMENT", True, False),
        ("UNDERGROUND_CABLE_INSTALLATION", "WARNING_TAPE_LAYER", True, False),
        ("ROAD_RESTORATION", "BEFORE_RESTORATION", True, True),
        ("ROAD_RESTORATION", "COMPLETED_SURFACE", True, True),
        ("ROAD_RESTORATION", "FINAL_WIDE_VIEW", True, False),
    ]
    for activity_code, req_code, expect_visual, expect_non_visual in expected_pairs:
        res = DEFAULT_CRITERION_CATALOG.resolve(
            activity_code=activity_code,
            requirement_code=req_code,
        )
        assert res.status == CriterionResolutionStatus.SUPPORTED
        assert bool(res.visual_criteria) is expect_visual
        assert bool(res.non_visual_criteria) is expect_non_visual

    # Catalog is extensible without modifying core code
    custom = _make_visual_criterion(
        criterion_id="CONCRETE_CURB.FORMWORK.ALIGNMENT",
        activity_code="CONCRETE_CURB",
        requirement_code="FORMWORK",
    )
    extended = DEFAULT_CRITERION_CATALOG.with_criteria([custom])
    resolved_custom = extended.resolve(activity_code="concrete_curb", requirement_code="formwork")
    assert resolved_custom.status == CriterionResolutionStatus.SUPPORTED
    assert resolved_custom.visual_criteria == (custom,)


def test_unsupported_requirement_behavior() -> None:
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="PROJECT_CUSTOM_UNKNOWN",
    )
    assert res.status == CriterionResolutionStatus.UNSUPPORTED_REQUIREMENT
    assert res.criteria == ()
    assert res.visual_criteria == ()
    assert res.recommended_fallback_outcome == VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE
    assert res.unsupported_reason is not None and "PROJECT_CUSTOM_UNKNOWN" in res.unsupported_reason


def test_request_contract_rejects_pii_gps_and_malformed_fields() -> None:
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
    )
    criterion_req = InspectionCriterionRequest.from_criterion(res.visual_criteria[0])
    image = ImageInput(
        image_ref="img-1",
        content_type=EvidenceMediaMimeType.JPEG,
        image_bytes=_SAMPLE_JPEG,
    )

    req = VisionInspectionRequest(
        correlation_id=uuid.uuid4(),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        criteria=(criterion_req,),
        images=(image,),
    )
    assert req.activity_code == "ROAD_CUTTING"

    # Extra forbidden privacy/storage/credential fields must be rejected (extra="forbid")
    for forbidden_key, forbidden_val in (
        ("latitude", 13.0827),
        ("longitude", 80.2707),
        ("contractor_name", "Alpha Infra"),
        ("user_email", "engineer@example.com"),
        ("object_key", "projects/1/original.jpg"),
        ("presigned_url", "https://example.com/signed"),
        ("cloudflare_api_token", "secret"),
    ):
        with pytest.raises(ValidationError):
            VisionInspectionRequest.model_validate(
                {
                    "correlation_id": uuid.uuid4(),
                    "activity_code": "ROAD_CUTTING",
                    "requirement_code": "ACTIVE_EXCAVATION_SAFETY",
                    "criteria": [criterion_req],
                    "images": [image],
                    forbidden_key: forbidden_val,
                }
            )

    # Duplicate criterion IDs rejected
    with pytest.raises(ValidationError):
        VisionInspectionRequest(
            correlation_id=uuid.uuid4(),
            activity_code="ROAD_CUTTING",
            requirement_code="ACTIVE_EXCAVATION_SAFETY",
            criteria=(criterion_req, criterion_req),
            images=(image,),
        )


    # Duplicate image_ref values rejected
    with pytest.raises(ValidationError):
        VisionInspectionRequest(
            correlation_id=uuid.uuid4(),
            activity_code="ROAD_CUTTING",
            requirement_code="ACTIVE_EXCAVATION_SAFETY",
            criteria=(criterion_req,),
            images=(image, image),
        )


def test_image_input_mime_bytes_and_redaction(caplog: pytest.LogCaptureFixture) -> None:
    jpeg = ImageInput(
        image_ref="img-1",
        content_type=EvidenceMediaMimeType.JPEG,
        image_bytes=_SAMPLE_JPEG,
        sha256="a" * 64,
    )
    png = ImageInput(
        image_ref="img-2",
        content_type=EvidenceMediaMimeType.PNG,
        image_bytes=_SAMPLE_PNG,
    )
    assert jpeg.sha256 == "a" * 64
    assert png.content_type == EvidenceMediaMimeType.PNG

    # Binary bytes must never appear in repr(), str(), nested request repr(), or log records
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
    )
    req = VisionInspectionRequest(
        correlation_id=uuid.uuid4(),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        criteria=(InspectionCriterionRequest.from_criterion(res.visual_criteria[0]),),
        images=(jpeg, png),
    )
    for rendered in (repr(jpeg), str(jpeg), repr(png), repr(req), str(req)):
        assert "SECRET_PAYLOAD" not in rendered
        assert "bytes redacted" in rendered

    with caplog.at_level(logging.INFO):
        logging.getLogger("test.ai.contracts").info("Inspecting request: %s", req)
    assert "SECRET_PAYLOAD" not in caplog.text

    # Empty, mismatched magic bytes, invalid sha256, or UUID/bad image_ref rejected
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref="img-bad-empty",
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=b"",
        )
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref="img-bad-png-magic",
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=_SAMPLE_PNG,
        )
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref="img-bad-jpeg-magic",
            content_type=EvidenceMediaMimeType.PNG,
            image_bytes=_SAMPLE_JPEG,
        )
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref="img-bad-sha",
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=_SAMPLE_JPEG,
            sha256="not-a-sha",
        )
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref=str(uuid.uuid4()),
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=_SAMPLE_JPEG,
        )
    with pytest.raises(ValidationError):
        ImageInput(
            image_ref="projects/1/img.jpg",
            content_type=EvidenceMediaMimeType.JPEG,
            image_bytes=_SAMPLE_JPEG,
        )


def test_response_contract_confidence_usage_and_validation() -> None:
    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="WARNING_TAPE_LAYER",
    )
    criterion_req = InspectionCriterionRequest.from_criterion(res.visual_criteria[0])
    req = VisionInspectionRequest(
        correlation_id=uuid.uuid4(),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="WARNING_TAPE_LAYER",
        criteria=(criterion_req,),
        images=(
            ImageInput(
                image_ref="img-1",
                content_type=EvidenceMediaMimeType.JPEG,
                image_bytes=_SAMPLE_JPEG,
            ),
        ),
    )

    # Confidence and probabilities are optional
    minimal_finding = CriterionFinding(
        criterion_id=criterion_req.criterion_id,
        outcome=VisualAssessmentOutcome.INCONCLUSIVE,
    )
    result = VisionInspectionResult(
        correlation_id=req.correlation_id,
        findings=(minimal_finding,),
        provider_id="cloudflare_workers_ai",
        model_id="@cf/cloudflare/clef-flash",
    )
    result.validate_against_request(req)
    assert result.usage is None

    # Valid probability distribution and usage metadata accepted
    detailed_finding = CriterionFinding(
        criterion_id=criterion_req.criterion_id,
        outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
        confidence=0.91,
        outcome_probabilities={
            VisualAssessmentOutcome.VISIBLY_SATISFIED: 0.91,
            VisualAssessmentOutcome.VISIBLE_ISSUE: 0.04,
            VisualAssessmentOutcome.INCONCLUSIVE: 0.03,
            VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE: 0.02,
        },
        explanation="Continuous yellow warning tape is visible above the trench.",
    )
    detailed_result = VisionInspectionResult(
        correlation_id=req.correlation_id,
        findings=(detailed_finding,),
        provider_id="fake_provider",
        model_id="fake-model",
        latency_ms=110,
        usage=ProviderUsageMetadata(
            input_tokens=200,
            output_tokens=25,
            total_tokens=225,
            extra_metrics={"requests": 1},
        ),
    )
    detailed_result.validate_against_request(req)

    # Invalid confidence / probabilities / booleans rejected
    with pytest.raises(ValidationError):
        CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
            confidence=True,  # type: ignore[arg-type]
        )
    with pytest.raises(ValidationError):
        CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
            confidence=math.nan,
        )
    with pytest.raises(ValidationError):
        CriterionFinding(
            criterion_id=criterion_req.criterion_id,
            outcome=VisualAssessmentOutcome.VISIBLY_SATISFIED,
            outcome_probabilities={VisualAssessmentOutcome.VISIBLY_SATISFIED: 0.4},
        )
    with pytest.raises(ValidationError):
        ProviderUsageMetadata(input_tokens=True)  # type: ignore[arg-type]

    # Mismatched correlation_id or unpermitted outcome rejected by validate_against_request
    wrong_corr = VisionInspectionResult(
        correlation_id=uuid.uuid4(),
        findings=(minimal_finding,),
        provider_id="fake",
        model_id="fake-1",
    )
    with pytest.raises(ValueError, match="correlation_id"):
        wrong_corr.validate_against_request(req)

    wrong_outcome = VisionInspectionResult(
        correlation_id=req.correlation_id,
        findings=(
            CriterionFinding(
                criterion_id=criterion_req.criterion_id,
                outcome=VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,
            ),
        ),
        provider_id="fake",
        model_id="fake-1",
    )
    with pytest.raises(ValueError, match="not allowed"):
        wrong_outcome.validate_against_request(req)


def test_vision_provider_protocol_conformance_with_fake() -> None:
    provider = _MinimalFakeVisionProvider()
    assert isinstance(provider, VisionProvider)

    res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_MARKOUT",
    )
    req = VisionInspectionRequest(
        correlation_id=uuid.uuid4(),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_MARKOUT",
        criteria=(InspectionCriterionRequest.from_criterion(res.visual_criteria[0]),),
        images=(
            ImageInput(
                image_ref="img-1",
                content_type=EvidenceMediaMimeType.PNG,
                image_bytes=_SAMPLE_PNG,
            ),
        ),
    )
    result = asyncio.run(provider.evaluate(req))
    result.validate_against_request(req)
    assert result.provider_id == "fake_vision"
    assert result.findings[0].outcome == VisualAssessmentOutcome.VISIBLY_SATISFIED


def test_provider_error_hierarchy_and_message_redaction() -> None:
    error_classes = [
        (VisionAuthenticationError, "vision_authentication_failed", False),
        (VisionPermissionError, "vision_permission_denied", False),
        (VisionRateLimitError, "vision_rate_limited", True),
        (VisionTimeoutError, "vision_timeout", True),
        (VisionInvalidRequestError, "vision_invalid_request", False),
        (VisionInvalidResponseError, "vision_invalid_response", False),
        (VisionTemporaryUpstreamError, "vision_temporary_upstream_error", True),
        (VisionProviderUnavailableError, "vision_provider_unavailable", True),
    ]
    for exc_cls, expected_code, expected_retryable in error_classes:
        err = exc_cls(
            "Upstream failure Bearer secret_token_123 data:image/jpeg;base64,AAAAbbbb==\nnext",
            provider_id="test_provider",
        )
        assert isinstance(err, VisionProviderError)
        assert err.code == expected_code
        assert err.retryable is expected_retryable
        assert "secret_token_123" not in str(err)
        assert "AAAAbbbb" not in str(err)
        assert "Bearer [REDACTED]" in str(err)
        assert "[REDACTED_IMAGE_DATA]" in str(err)

    rate_err = VisionRateLimitError(retry_after_seconds=12.5)
    assert rate_err.retry_after_seconds == 12.5
    assert rate_err.status_code == 429


def test_domain_and_provider_contracts_have_no_cloudflare_or_infra_imports() -> None:
    ai_root = Path(__file__).resolve().parents[1] / "app" / "ai"
    forbidden_prefixes = (
        "cloudflare",
        "httpx",
        "aiohttp",
        "requests",
        "sqlalchemy",
        "geoalchemy2",
        "fastapi",
        "starlette",
        "app.repositories",
        "app.models",
        "app.services",
        "app.core.config",
    )
    target_files = [
        ai_root / "domain" / "vocabulary.py",
        ai_root / "domain" / "criteria.py",
        ai_root / "domain" / "policy.py",
        ai_root / "providers" / "base.py",
        ai_root / "providers" / "errors.py",
    ]
    for path in target_files:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imported_modules: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported_modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported_modules.append(node.module)
        for mod in imported_modules:
            assert not any(
                mod == prefix or mod.startswith(f"{prefix}.") for prefix in forbidden_prefixes
            ), f"Forbidden import '{mod}' found in {path}"
        if "domain" in path.parts:
            assert not any(mod.startswith("app.ai.providers") for mod in imported_modules)


def test_refined_v2_atomic_criteria_and_outcome_semantics() -> None:
    from app.ai.domain.policy import ALL_OUTCOME_SEMANTICS, describe_outcome_semantics
    from app.ai.domain.vocabulary import OUTCOME_SEMANTICS

    assert DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
    ).visual_criteria
    excav_ids = {
        c.criterion_id
        for c in DEFAULT_CRITERION_CATALOG.resolve(
            activity_code="ROAD_CUTTING",
            requirement_code="ACTIVE_EXCAVATION_SAFETY",
        ).visual_criteria
    }
    assert excav_ids == {
        "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
        "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
        "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
        "ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
    }

    road_res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
    )
    assert {c.criterion_id for c in road_res.visual_criteria} == {
        "ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
        "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
        "ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
    }
    assert {c.criterion_id for c in road_res.non_visual_criteria} == {
        "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_THICKNESS_CORE",
    }

    conduit_res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="CONDUIT_PLACEMENT",
    )
    assert {c.criterion_id for c in conduit_res.visual_criteria} == {
        "UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_ARRANGEMENT",
        "UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_PHYSICAL_CONDITION",
    }

    tape_res = DEFAULT_CRITERION_CATALOG.resolve(
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="WARNING_TAPE_LAYER",
    )
    assert len(tape_res.visual_criteria) == 1
    guidance_l = (tape_res.visual_criteria[0].inspection_guidance or "").lower()
    assert "backfilled" in guidance_l
    assert "insufficient_evidence" in guidance_l

    # All 5 outcomes must remain semantically distinct and non-empty
    assert set(OUTCOME_SEMANTICS.keys()) == set(VisualAssessmentOutcome)
    assert len({describe_outcome_semantics(o) for o in VisualAssessmentOutcome}) == 5
    assert ALL_OUTCOME_SEMANTICS == OUTCOME_SEMANTICS


def test_criterion_finding_structured_explanation_backward_compat_and_validation() -> None:
    from app.ai.providers.base import extract_structured_finding_details

    # Historical 5-key JSONB record without new structured fields stays readable.
    legacy = CriterionFinding.model_validate(
        {
            "criterion_id": "ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            "outcome": "VISIBLE_ISSUE",
            "confidence": 0.91,
            "outcome_probabilities": {
                "VISIBLY_SATISFIED": 0.04,
                "VISIBLE_ISSUE": 0.91,
                "INCONCLUSIVE": 0.03,
                "INSUFFICIENT_EVIDENCE": 0.02,
            },
            "explanation": None,
        }
    )
    assert legacy.explanation is None
    assert legacy.criterion_name is None
    assert legacy.visual_observation is None
    assert legacy.reason_flagged is None
    assert legacy.evidence_refs is None
    assert legacy.suggested_inspection_focus is None
    assert legacy.uncertainty_or_limitation is None

    # Full structured finding round-trips cleanly.
    rich = CriterionFinding(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
        criterion_name="Visible Surface Absence of Potholes & Cracks",
        outcome=VisualAssessmentOutcome.VISIBLE_ISSUE,
        confidence=0.88,
        visual_observation="Linear depression with broken edges along the left wheel track.",
        reason_flagged="Surface void conflicts with intact restored wearing-course criterion.",
        evidence_refs=("img-1", "img-1"),
        suggested_inspection_focus="Inspect edge raveling and check whether repair patch settled.",
        uncertainty_or_limitation=(
            "Subsurface compaction and asphalt thickness cannot be verified from a photo."
        ),
        explanation="Visible surface depression near the left lane edge.",
    )
    assert rich.evidence_refs == ("img-1",)
    dumped = rich.model_dump(mode="json")
    assert CriterionFinding.model_validate(dumped) == rich

    # Blank narrative fields collapse to None; UUIDs in evidence_refs are rejected.
    blank_collapsed = CriterionFinding(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
        outcome=VisualAssessmentOutcome.INCONCLUSIVE,
        explanation="   ",
        visual_observation="",
        reason_flagged=None,
    )
    assert blank_collapsed.explanation is None
    assert blank_collapsed.visual_observation is None

    with pytest.raises(ValidationError):
        CriterionFinding(
            criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
            outcome=VisualAssessmentOutcome.VISIBLE_ISSUE,
            evidence_refs=(str(uuid.uuid4()),),
        )

    # extract_structured_finding_details returns None fields when absent and rejects bad types.
    empty = extract_structured_finding_details({"choice": "VISIBLE_ISSUE"}, provider_id="test")
    assert all(v is None for v in empty.values())

    with pytest.raises(VisionInvalidResponseError):
        extract_structured_finding_details({"visual_observation": 123}, provider_id="test")
    with pytest.raises(VisionInvalidResponseError):
        extract_structured_finding_details({"explanation": "ok\x00bad"}, provider_id="test")
    with pytest.raises(VisionInvalidResponseError):
        extract_structured_finding_details({"evidence_refs": "img-1"}, provider_id="test")
    with pytest.raises(VisionInvalidResponseError):
        extract_structured_finding_details(
            {"evidence_refs": [str(uuid.uuid4())]}, provider_id="test"
        )
