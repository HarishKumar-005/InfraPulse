"""Offline unit tests for AI-01.4 image derivative preparation and sanitized context."""
from __future__ import annotations

import hashlib
import logging
import uuid
from io import BytesIO

import pytest
from PIL import Image, PngImagePlugin
from pydantic import ValidationError

from app.ai.domain.criteria import InspectionCriterion, InspectionCriterionCatalog
from app.ai.domain.vocabulary import (
    EvidenceMediaMimeType,
    RequiredEvidenceKind,
    VerificationMethod,
    VisualAssessmentOutcome,
)
from app.ai.infrastructure import (
    ImageDerivativePreparationError,
    InvalidEvidenceImageError,
    PreparedEvidenceImage,
    SanitizedInspectionContext,
    UnsupportedEvidenceMediaTypeError,
    UnsupportedInspectionContextError,
    assemble_sanitized_inspection_context,
    prepare_ai_image_derivative,
)
from app.core.config import Settings


def _prep_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "APP_ENV": "test",
        "AI_INSPECTION_ENABLED": False,
        "VISION_ENABLED": False,
        "AI_IMAGE_MAX_DIMENSION": 1024,
        "AI_IMAGE_MAX_BYTES": 250_000,
        "AI_IMAGE_MAX_PIXELS": 10_000_000,
        "AI_IMAGE_JPEG_QUALITY": 88,
        "AI_PREPROCESSING_VERSION": "ai-prep-v1",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)  # type: ignore[arg-type]


def _make_jpeg(
    *,
    width: int = 320,
    height: int = 200,
    orientation: int | None = None,
    artist: str | None = None,
    quality: int = 92,
) -> bytes:
    img = Image.new("RGB", (width, height), color=(110, 140, 170))
    # Add deterministic visual texture so resize/re-encode tests are realistic
    for x in range(0, width, 4):
        for y in range(0, height, 4):
            img.putpixel((x, y), ((x * 7) % 255, (y * 11) % 255, ((x + y) * 3) % 255))
    buf = BytesIO()
    if orientation is not None or artist is not None:
        exif = img.getexif()
        if orientation is not None:
            exif[274] = orientation
        if artist is not None:
            exif[315] = artist
        img.save(buf, format="JPEG", quality=quality, exif=exif.tobytes())
    else:
        img.save(buf, format="JPEG", quality=quality)
    return buf.getvalue()


def _make_png(
    *,
    width: int = 160,
    height: int = 120,
    mode: str = "RGBA",
    text_comment: str | None = None,
) -> bytes:
    color: tuple[int, ...] = (40, 120, 160, 200) if mode == "RGBA" else (40, 120, 160)
    img = Image.new(mode, (width, height), color=color)
    for x in range(0, width, 3):
        for y in range(0, height, 3):
            px: tuple[int, ...] = (
                ((x * 13) % 255, (y * 17) % 255, 90, 220)
                if mode == "RGBA"
                else ((x * 13) % 255, (y * 17) % 255, 90)
            )
            img.putpixel((x, y), px)
    buf = BytesIO()
    if text_comment is not None:
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Comment", text_comment)
        meta.add_text("Author", "Private Operator")
        img.save(buf, format="PNG", pnginfo=meta)
    else:
        img.save(buf, format="PNG")
    return buf.getvalue()


def test_clean_jpeg_and_png_reuse_without_unnecessary_reencoding() -> None:
    settings = _prep_settings()

    clean_jpg = _make_jpeg(width=400, height=300)
    jpg_sha = hashlib.sha256(clean_jpg).hexdigest()
    prep_jpg = prepare_ai_image_derivative(
        raw_bytes=clean_jpg,
        expected_content_type=EvidenceMediaMimeType.JPEG,
        source_sha256=jpg_sha,
        settings=settings,
    )
    assert prep_jpg.was_reencoded is False
    assert prep_jpg.was_resized is False
    assert prep_jpg.derivative_sha256 == jpg_sha
    assert prep_jpg.image_bytes == clean_jpg
    assert (prep_jpg.derivative_width, prep_jpg.derivative_height) == (400, 300)

    clean_png = _make_png(width=200, height=150)
    png_sha = hashlib.sha256(clean_png).hexdigest()
    prep_png = prepare_ai_image_derivative(
        raw_bytes=clean_png,
        expected_content_type=EvidenceMediaMimeType.PNG,
        source_sha256=png_sha,
        settings=settings,
    )
    assert prep_png.was_reencoded is False
    assert prep_png.was_resized is False
    assert prep_png.derivative_sha256 == png_sha
    assert prep_png.content_type == EvidenceMediaMimeType.PNG


def test_oversized_jpeg_resizes_proportionally_and_preserves_original() -> None:
    settings = _prep_settings(AI_IMAGE_MAX_DIMENSION=1024)
    raw_jpg = _make_jpeg(width=2048, height=1024)
    orig_copy = bytes(raw_jpg)
    src_sha = hashlib.sha256(raw_jpg).hexdigest()

    prep = prepare_ai_image_derivative(
        raw_bytes=raw_jpg,
        expected_content_type="image/jpeg",
        source_sha256=src_sha,
        settings=settings,
    )
    assert prep.was_resized is True
    assert prep.was_reencoded is True
    assert (prep.original_width, prep.original_height) == (2048, 1024)
    assert (prep.derivative_width, prep.derivative_height) == (1024, 512)
    assert prep.source_sha256 == src_sha
    assert raw_jpg == orig_copy
    assert hashlib.sha256(raw_jpg).hexdigest() == src_sha


def test_orientation_and_metadata_stripping_for_jpeg_and_png() -> None:
    settings = _prep_settings()

    # JPEG with orientation=6 (90 CW) + private EXIF artist
    exif_jpg = _make_jpeg(width=300, height=150, orientation=6, artist="Private GPS/Name")
    prep_jpg = prepare_ai_image_derivative(
        raw_bytes=exif_jpg,
        expected_content_type=EvidenceMediaMimeType.JPEG,
        source_sha256=hashlib.sha256(exif_jpg).hexdigest(),
        settings=settings,
    )
    assert prep_jpg.was_reencoded is True
    assert (prep_jpg.derivative_width, prep_jpg.derivative_height) == (150, 300)
    assert b"Private GPS/Name" not in prep_jpg.image_bytes
    with Image.open(BytesIO(prep_jpg.image_bytes)) as out_jpg:
        assert len(out_jpg.getexif()) == 0

    # PNG with text chunks stripped cleanly
    meta_png = _make_png(width=180, height=120, text_comment="Private site note")
    prep_png = prepare_ai_image_derivative(
        raw_bytes=meta_png,
        expected_content_type=EvidenceMediaMimeType.PNG,
        source_sha256=hashlib.sha256(meta_png).hexdigest(),
        settings=settings,
    )
    assert prep_png.was_reencoded is True
    assert b"Private site note" not in prep_png.image_bytes
    assert b"Private Operator" not in prep_png.image_bytes
    with Image.open(BytesIO(prep_png.image_bytes)) as out_png:
        assert len(out_png.getexif()) == 0
        assert not getattr(out_png, "text", {})


def test_oversized_png_byte_budget_converts_cleanly_or_fails_explicitly() -> None:
    # Oversized PNG in bytes (mild sensor texture) converts cleanly to JPEG within budget
    tight_png_settings = _prep_settings(AI_IMAGE_MAX_DIMENSION=1024, AI_IMAGE_MAX_BYTES=65_536)
    mild_noise = Image.effect_noise((600, 400), 10.0).convert("RGBA")
    grad_buf = BytesIO()
    mild_noise.save(grad_buf, format="PNG")
    big_png = grad_buf.getvalue()
    assert len(big_png) > 65_536

    prep = prepare_ai_image_derivative(
        raw_bytes=big_png,
        expected_content_type=EvidenceMediaMimeType.PNG,
        source_sha256=hashlib.sha256(big_png).hexdigest(),
        settings=tight_png_settings,
    )
    assert prep.was_reencoded is True
    assert prep.content_type == EvidenceMediaMimeType.JPEG
    assert prep.derivative_size_bytes <= 65_536

    # When even quality-70 JPEG cannot fit configured max_bytes, fail explicitly
    huge_noise = Image.effect_noise((1500, 1500), 80.0).convert("RGB")
    huge_buf = BytesIO()
    huge_noise.save(huge_buf, format="JPEG", quality=92)
    huge_jpg = huge_buf.getvalue()
    impossible_settings = _prep_settings(
        AI_IMAGE_MAX_DIMENSION=1500,
        AI_IMAGE_MAX_BYTES=65_536,
    )
    with pytest.raises(ImageDerivativePreparationError, match="byte limit"):
        prepare_ai_image_derivative(
            raw_bytes=huge_jpg,
            expected_content_type=EvidenceMediaMimeType.JPEG,
            source_sha256=hashlib.sha256(huge_jpg).hexdigest(),
            settings=impossible_settings,
        )


def test_invalid_corrupt_unsupported_and_decompression_bomb_images() -> None:
    settings = _prep_settings(AI_IMAGE_MAX_PIXELS=100_000)

    with pytest.raises(InvalidEvidenceImageError):
        prepare_ai_image_derivative(
            raw_bytes=b"",
            expected_content_type=EvidenceMediaMimeType.JPEG,
            source_sha256="a" * 64,
            settings=settings,
        )

    with pytest.raises(UnsupportedEvidenceMediaTypeError):
        prepare_ai_image_derivative(
            raw_bytes=b"GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff",
            expected_content_type="image/gif",
            source_sha256="a" * 64,
            settings=settings,
        )

    with pytest.raises(InvalidEvidenceImageError):
        prepare_ai_image_derivative(
            raw_bytes=_make_png(),
            expected_content_type=EvidenceMediaMimeType.JPEG,
            source_sha256="a" * 64,
            settings=settings,
        )

    with pytest.raises(InvalidEvidenceImageError):
        prepare_ai_image_derivative(
            raw_bytes=b"\xff\xd8\xff\xe0\x00\x10BROKEN_TRUNCATED_JPEG",
            expected_content_type=EvidenceMediaMimeType.JPEG,
            source_sha256="a" * 64,
            settings=settings,
        )

    # 400x400 = 160,000 pixels > AI_IMAGE_MAX_PIXELS=100,000
    bomb_png = _make_png(width=400, height=400)
    with pytest.raises(InvalidEvidenceImageError, match="pixel bounds"):
        prepare_ai_image_derivative(
            raw_bytes=bomb_png,
            expected_content_type=EvidenceMediaMimeType.PNG,
            source_sha256=hashlib.sha256(bomb_png).hexdigest(),
            settings=settings,
        )


def test_prepared_image_redacts_bytes_from_repr_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    raw_jpg = _make_jpeg(width=120, height=90)
    # Append trailing harmless marker in JPEG comment via raw Pillow or verify header bytes absent
    marker = b"SECRET_IMAGE_BINARY_MARKER"
    exif_jpg = _make_jpeg(width=120, height=90, artist="Tag")
    assert b"\xff\xd8\xff" in exif_jpg
    prep = prepare_ai_image_derivative(
        raw_bytes=raw_jpg,
        expected_content_type=EvidenceMediaMimeType.JPEG,
        source_sha256=hashlib.sha256(raw_jpg).hexdigest(),
        settings=_prep_settings(),
    )
    rendered = f"{repr(prep)} {str(prep)}"
    assert "bytes redacted" in rendered
    assert "\\xff\\xd8\\xff" not in rendered
    assert str(raw_jpg[:12]) not in rendered

    with caplog.at_level(logging.INFO):
        logging.getLogger("test.ai.prep").info("Prepared derivative: %s", prep)
    assert "bytes redacted" in caplog.text
    assert "\\xff\\xd8\\xff" not in caplog.text
    _ = marker

    # PreparedEvidenceImage must forbid DB/storage/GPS/PII extra fields
    for forbidden_key in (
        "evidence_id",
        "object_key",
        "presigned_url",
        "latitude",
        "longitude",
        "user_id",
        "contractor_id",
        "project_id",
        "work_zone_id",
    ):
        with pytest.raises(ValidationError):
            PreparedEvidenceImage.model_validate(
                {
                    **prep.model_dump(),
                    forbidden_key: str(uuid.uuid4()),
                }
            )


def test_sanitized_context_assembly_and_fail_closed_exclusions() -> None:
    # 1. Mixed visual + instrument requirement keeps ONLY VISUAL criteria
    ctx = assemble_sanitized_inspection_context(
        activity_code="ROAD_CUTTING",
        activity_name="Road Cutting\x00\nCorridor",
        requirement_code="TRENCH_COMPLETION",
        requirement_label="Completed Trench Depth & Geometry\tCheck",
        requirement_description="Documents trench depth and sidewalls.",
        photo_guidance="Photograph down into trench.",
        policy_version="2026-12-v1",
    )
    assert ctx.activity_code == "ROAD_CUTTING"
    assert "\x00" not in ctx.activity_name and "\n" not in ctx.activity_name
    assert "\t" not in ctx.requirement_label
    assert [c.criterion_id for c in ctx.visual_criteria] == [
        "ROAD_CUTTING.TRENCH_COMPLETION.SIDEWALLS_AND_SUBGRADE"
    ]
    assert ctx.excluded_non_visual_criterion_ids == (
        "ROAD_CUTTING.TRENCH_COMPLETION.EXACT_DEPTH_MEASUREMENT",
    )

    # 2. Unknown/unsupported requirement fails closed
    with pytest.raises(UnsupportedInspectionContextError, match="No governed AI"):
        assemble_sanitized_inspection_context(
            activity_code="ROAD_RESTORATION",
            activity_name="Road Restoration",
            requirement_code="UNKNOWN_CUSTOM_REQ",
            requirement_label="Ad-hoc Free Text Prompt",
        )

    # 3. Non-visual-only requirement fails closed (never submits instrument/deterministic checks)
    non_visual_only = InspectionCriterion(
        criterion_id="ROAD_RESTORATION.LAB_CORE.ASPHALT_DENSITY",
        name="Lab Asphalt Core Density",
        description="Laboratory density test certificate.",
        activity_code="ROAD_RESTORATION",
        requirement_code="LAB_CORE",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.DOCUMENT_CERTIFICATE,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
    )
    custom_catalog = InspectionCriterionCatalog([non_visual_only])
    with pytest.raises(UnsupportedInspectionContextError, match="no visually verifiable"):
        assemble_sanitized_inspection_context(
            activity_code="ROAD_RESTORATION",
            activity_name="Road Restoration",
            requirement_code="LAB_CORE",
            requirement_label="Lab Core Certificate",
            catalog=custom_catalog,
        )

    # 4. Forbidden GPS/user/contractor/project/storage/auth keys cannot enter context
    for forbidden_key, forbidden_val in (
        ("latitude", 13.08),
        ("longitude", 80.27),
        ("user_email", "fe@example.com"),
        ("contractor_name", "Alpha Civil"),
        ("project_id", str(uuid.uuid4())),
        ("work_package_id", str(uuid.uuid4())),
        ("work_zone_id", str(uuid.uuid4())),
        ("object_key", "projects/1/original.jpg"),
        ("presigned_url", "https://example.com"),
        ("cloudflare_api_token", "secret"),
    ):
        with pytest.raises(ValidationError):
            SanitizedInspectionContext.model_validate(
                {
                    **ctx.model_dump(),
                    forbidden_key: forbidden_val,
                }
            )
