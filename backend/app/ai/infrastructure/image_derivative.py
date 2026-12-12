"""In-memory, metadata-free AI image derivative preparation preserving original evidence."""
from __future__ import annotations

import hashlib
import warnings
from io import BytesIO
from typing import Any, Literal

from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field

from app.ai.domain.vocabulary import EvidenceMediaMimeType
from app.ai.infrastructure.errors import (
    ImageDerivativePreparationError,
    InvalidEvidenceImageError,
    UnsupportedEvidenceMediaTypeError,
)
from app.core.config import Settings

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_SENSITIVE_INFO_KEYS = frozenset(
    {
        "exif",
        "icc_profile",
        "xmp",
        "xml:com.adobe.xmp",
        "comment",
        "photoshop",
        "app1",
        "app13",
        "iptc",
        "raw profile type exif",
    }
)
_SENSITIVE_INFO_PREFIXES = ("exif", "xmp", "icc", "iptc", "comment")


class PreparedEvidenceImage(BaseModel):
    """Provider-independent in-memory image derivative prepared for future AI evaluation.

    Binary ``image_bytes`` are redacted from ``repr()`` and ``str()`` output and no
    SeaweedFS keys, DB IDs, GPS, or user/project identifiers are stored here.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    image_bytes: bytes = Field(repr=False)
    content_type: EvidenceMediaMimeType
    derivative_sha256: str = Field(min_length=64, max_length=64)
    source_sha256: str = Field(min_length=64, max_length=64)
    original_width: int = Field(ge=1)
    original_height: int = Field(ge=1)
    derivative_width: int = Field(ge=1)
    derivative_height: int = Field(ge=1)
    original_size_bytes: int = Field(ge=1)
    derivative_size_bytes: int = Field(ge=1)
    preprocessing_version: str = Field(min_length=1, max_length=32)
    was_reencoded: bool
    was_resized: bool

    def __repr_args__(self) -> Any:
        for name, value in super().__repr_args__():
            if name != "image_bytes":
                yield (name, value)
        yield ("image_bytes", f"<{len(self.image_bytes)} bytes redacted>")

    def __str__(self) -> str:
        return repr(self)


def _sniff_magic_mime(raw_bytes: bytes) -> EvidenceMediaMimeType:
    if raw_bytes.startswith(_JPEG_MAGIC):
        return EvidenceMediaMimeType.JPEG
    if raw_bytes.startswith(_PNG_MAGIC):
        return EvidenceMediaMimeType.PNG
    raise UnsupportedEvidenceMediaTypeError(
        "Unsupported image signature; only valid JPEG and PNG images are accepted."
    )


def _has_residual_metadata(img: Image.Image) -> bool:
    if len(img.getexif()) > 0:
        return True
    png_text = getattr(img, "text", None)
    if isinstance(png_text, dict) and len(png_text) > 0:
        return True
    for raw_key in img.info:
        lowered = str(raw_key).strip().lower()
        if lowered in _SENSITIVE_INFO_KEYS or lowered.startswith(_SENSITIVE_INFO_PREFIXES):
            return True
    return False


def _encode_clean_jpeg(img: Image.Image, *, quality: int) -> bytes:
    rgb_img = img.convert("RGB") if img.mode != "RGB" else img
    clean = Image.frombytes("RGB", rgb_img.size, rgb_img.tobytes())
    out = BytesIO()
    clean.save(out, format="JPEG", quality=quality, optimize=True)
    return out.getvalue()


def _encode_clean_png(img: Image.Image) -> bytes:
    mode = img.mode
    if mode in ("RGBA", "LA", "RGB", "L"):
        target_img = img
    elif mode == "P":
        has_alpha = "transparency" in img.info
        target_img = img.convert("RGBA" if has_alpha else "RGB")
    elif mode in ("PA", "RGBa"):
        target_img = img.convert("RGBA")
    else:
        target_img = img.convert("RGB")

    clean_png = Image.frombytes(target_img.mode, target_img.size, target_img.tobytes())
    out_png = BytesIO()
    clean_png.save(out_png, format="PNG", optimize=True)
    return out_png.getvalue()


def _flatten_alpha_to_rgb(img: Image.Image) -> Image.Image:
    if img.mode in ("RGBA", "LA", "PA", "RGBa"):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return img.convert("RGB")


def _encode_within_budget(
    img: Image.Image,
    *,
    preferred_mime: EvidenceMediaMimeType,
    max_bytes: int,
    initial_jpeg_quality: int,
) -> tuple[bytes, EvidenceMediaMimeType]:
    if preferred_mime == EvidenceMediaMimeType.PNG:
        png_bytes = _encode_clean_png(img)
        if len(png_bytes) <= max_bytes:
            return png_bytes, EvidenceMediaMimeType.PNG
        rgb_img = _flatten_alpha_to_rgb(img)
    else:
        rgb_img = img

    qualities: list[int] = [initial_jpeg_quality]
    for fallback_q in (82, 76, 70):
        if fallback_q < initial_jpeg_quality:
            qualities.append(fallback_q)

    for quality in qualities:
        candidate = _encode_clean_jpeg(rgb_img, quality=quality)
        if len(candidate) <= max_bytes:
            return candidate, EvidenceMediaMimeType.JPEG

    raise ImageDerivativePreparationError(
        "Unable to prepare image derivative within configured byte limit without "
        "excessive quality degradation."
    )


def _verify_output_image(
    data: bytes,
    *,
    expected_mime: EvidenceMediaMimeType,
    max_dimension: int,
    max_bytes: int,
    max_pixels: int,
) -> tuple[int, int]:
    if not data or len(data) > max_bytes:
        raise ImageDerivativePreparationError(
            "Prepared image derivative violates configured byte size limits."
        )
    expected_pil: Literal["JPEG", "PNG"] = (
        "JPEG" if expected_mime == EvidenceMediaMimeType.JPEG else "PNG"
    )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as out_img:
                if out_img.format != expected_pil:
                    raise ImageDerivativePreparationError(
                        "Prepared image derivative format verification failed."
                    )
                w, h = out_img.size
                if w <= 0 or h <= 0 or w > max_dimension or h > max_dimension or w * h > max_pixels:
                    raise ImageDerivativePreparationError(
                        "Prepared image derivative dimensions exceed configured bounds."
                    )
                if _has_residual_metadata(out_img):
                    raise ImageDerivativePreparationError(
                        "Prepared image derivative unexpectedly retained metadata."
                    )
                out_img.load()
                return w, h
    except ImageDerivativePreparationError:
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ImageDerivativePreparationError(
            "Prepared image derivative exceeded decompression bounds."
        ) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageDerivativePreparationError(
            "Prepared image derivative failed verification decode."
        ) from exc


def prepare_ai_image_derivative(
    *,
    raw_bytes: bytes,
    expected_content_type: EvidenceMediaMimeType | str,
    source_sha256: str,
    settings: Settings,
) -> PreparedEvidenceImage:
    """Validate retrieved evidence bytes and produce a safe in-memory AI derivative.

    If the source image already meets dimension, byte, orientation, and metadata-free
    constraints, the existing normalized bytes are reused without needless re-encoding.
    Original stored SeaweedFS bytes and ``evidence.sha256`` are never mutated.
    """
    if not raw_bytes:
        raise InvalidEvidenceImageError("Retrieved evidence image bytes must not be empty.")

    try:
        expected_mime = EvidenceMediaMimeType(str(expected_content_type).strip().lower())
    except ValueError as exc:
        raise UnsupportedEvidenceMediaTypeError(
            "Unsupported evidence content type; only JPEG and PNG are permitted."
        ) from exc

    detected_mime = _sniff_magic_mime(raw_bytes)
    if detected_mime != expected_mime:
        raise InvalidEvidenceImageError(
            "Image binary signature does not match persisted evidence media type."
        )

    expected_pil: Literal["JPEG", "PNG"] = (
        "JPEG" if detected_mime == EvidenceMediaMimeType.JPEG else "PNG"
    )
    max_dim = settings.AI_IMAGE_MAX_DIMENSION
    max_bytes = settings.AI_IMAGE_MAX_BYTES
    max_pixels = settings.AI_IMAGE_MAX_PIXELS
    orig_size_bytes = len(raw_bytes)

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw_bytes)) as img:
                if img.format != expected_pil:
                    raise InvalidEvidenceImageError(
                        "Decoded image format does not match file signature."
                    )
                raw_w, raw_h = img.size
                if raw_w <= 0 or raw_h <= 0 or (raw_w * raw_h) > max_pixels:
                    raise InvalidEvidenceImageError(
                        "Image exceeds safe pixel bounds for AI preparation."
                    )

                exif_obj = img.getexif()
                orientation = int(exif_obj.get(274, 1)) if exif_obj else 1
                has_metadata = _has_residual_metadata(img)

                img.load()
                transposed = ImageOps.exif_transpose(img)
                orig_w, orig_h = transposed.size
                if orig_w <= 0 or orig_h <= 0 or (orig_w * orig_h) > max_pixels:
                    raise InvalidEvidenceImageError(
                        "Normalized image dimensions exceed safe pixel bounds."
                    )

                needs_resize = orig_w > max_dim or orig_h > max_dim
                needs_reencode = (
                    needs_resize
                    or orig_size_bytes > max_bytes
                    or orientation != 1
                    or has_metadata
                )

                if not needs_reencode:
                    return PreparedEvidenceImage(
                        image_bytes=raw_bytes,
                        content_type=detected_mime,
                        derivative_sha256=source_sha256,
                        source_sha256=source_sha256,
                        original_width=orig_w,
                        original_height=orig_h,
                        derivative_width=orig_w,
                        derivative_height=orig_h,
                        original_size_bytes=orig_size_bytes,
                        derivative_size_bytes=orig_size_bytes,
                        preprocessing_version=settings.AI_PREPROCESSING_VERSION,
                        was_reencoded=False,
                        was_resized=False,
                    )

                working = transposed
                if needs_resize:
                    scale = max_dim / float(max(orig_w, orig_h))
                    target_w = max(1, min(max_dim, round(orig_w * scale)))
                    target_h = max(1, min(max_dim, round(orig_h * scale)))
                    working = transposed.resize((target_w, target_h), Image.Resampling.LANCZOS)

                derivative_bytes, out_mime = _encode_within_budget(
                    working,
                    preferred_mime=detected_mime,
                    max_bytes=max_bytes,
                    initial_jpeg_quality=settings.AI_IMAGE_JPEG_QUALITY,
                )
    except (
        InvalidEvidenceImageError,
        UnsupportedEvidenceMediaTypeError,
        ImageDerivativePreparationError,
    ):
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidEvidenceImageError(
            "Image exceeds safe decompression-bomb pixel limits."
        ) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise InvalidEvidenceImageError(
            "Evidence image bytes are corrupt or cannot be decoded."
        ) from exc

    deriv_w, deriv_h = _verify_output_image(
        derivative_bytes,
        expected_mime=out_mime,
        max_dimension=max_dim,
        max_bytes=max_bytes,
        max_pixels=max_pixels,
    )
    deriv_sha256 = hashlib.sha256(derivative_bytes).hexdigest()
    return PreparedEvidenceImage(
        image_bytes=derivative_bytes,
        content_type=out_mime,
        derivative_sha256=deriv_sha256,
        source_sha256=source_sha256,
        original_width=orig_w,
        original_height=orig_h,
        derivative_width=deriv_w,
        derivative_height=deriv_h,
        original_size_bytes=orig_size_bytes,
        derivative_size_bytes=len(derivative_bytes),
        preprocessing_version=settings.AI_PREPROCESSING_VERSION,
        was_reencoded=True,
        was_resized=needs_resize,
    )
