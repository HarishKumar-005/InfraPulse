"""Server-side image upload validation, EXIF normalization, stripping, and SHA-256 hashing."""
from __future__ import annotations

import hashlib
import re
import threading
import uuid
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from pathlib import PurePosixPath
from typing import Literal

from fastapi import UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import Settings

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_EXT_TO_MIME: dict[str, Literal["image/jpeg", "image/png"]] = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}
_PILLOW_GLOBAL_CONFIG_LOCK = threading.Lock()


class ImageValidationError(Exception):
    """Explicit validation failure returned to callers without writing storage or DB."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int = status.HTTP_422_UNPROCESSABLE_CONTENT,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class NormalizedImage:
    """Validated, EXIF-normalized, metadata-stripped image bytes and metadata."""

    data: bytes
    content_type: Literal["image/jpeg", "image/png"]
    extension: Literal["jpg", "png"]
    size_bytes: int
    sha256: str
    width: int
    height: int
    sanitized_filename: str


def sanitize_display_filename(
    raw_filename: str | None,
    *,
    fallback_ext: Literal["jpg", "png"],
) -> str:
    """Produce a safe display-only filename; never used as a storage path."""
    cleaned = _CONTROL_CHARS_RE.sub("", (raw_filename or "").replace("\\", "/")).strip()
    basename = PurePosixPath(cleaned).name if cleaned else ""
    basename = basename.strip(" .")
    if not basename or basename in (".", ".."):
        return f"evidence.{fallback_ext}"
    if len(basename) > 255:
        stem, dot, ext = basename.rpartition(".")
        if dot and ext and len(ext) <= 10:
            max_stem = 255 - len(ext) - 1
            basename = f"{stem[:max_stem]}.{ext}"
        else:
            basename = basename[:255]
    return basename


def build_evidence_object_key(
    *,
    project_id: uuid.UUID,
    work_package_id: uuid.UUID,
    submission_id: uuid.UUID,
    evidence_id: uuid.UUID,
    extension: Literal["jpg", "png"],
) -> str:
    """Generate canonical server-owned S3 object key independent of client filenames."""
    return (
        f"projects/{project_id}/work-packages/{work_package_id}/"
        f"submissions/{submission_id}/evidence/{evidence_id}/original.{extension}"
    )


async def read_upload_bounded(
    upload: UploadFile, *, max_bytes: int, on_chunk: Callable[[bytes], None] | None = None
) -> bytes:
    """Stream uploaded file in chunks while enforcing MAX_UPLOAD_BYTES."""
    chunk_size = 64 * 1024
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise ImageValidationError(
                code="UPLOAD_TOO_LARGE",
                message=f"Uploaded file exceeds maximum allowed size of {max_bytes} bytes.",
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            )
        if on_chunk:
            on_chunk(chunk)
        chunks.append(chunk)

    raw_bytes = b"".join(chunks)
    if not raw_bytes:
        raise ImageValidationError(
            code="EMPTY_UPLOAD_FILE",
            message="Uploaded file must not be empty.",
        )
    return raw_bytes


def _detect_magic_mime(raw_bytes: bytes) -> Literal["image/jpeg", "image/png"]:
    if raw_bytes.startswith(_JPEG_MAGIC):
        return "image/jpeg"
    if raw_bytes.startswith(_PNG_MAGIC):
        return "image/png"
    raise ImageValidationError(
        code="UNSUPPORTED_IMAGE_FORMAT",
        message="Unsupported file signature; only valid JPEG and PNG images are accepted.",
    )


def _strip_metadata_from_image(
    normalized: Image.Image,
    *,
    target_mime: Literal["image/jpeg", "image/png"],
) -> bytes:
    """Re-encode decoded pixels cleanly with zero EXIF, ICC, XMP, or text metadata."""
    mode = normalized.mode
    if target_mime == "image/jpeg":
        converted = normalized.convert("RGB") if mode != "RGB" else normalized
        clean = Image.frombytes("RGB", converted.size, converted.tobytes())
        out = BytesIO()
        clean.save(out, format="JPEG", quality=92, optimize=True)
        return out.getvalue()

    # PNG: preserve transparency cleanly while normalizing unsupported palette/1-bit modes.
    if mode in ("RGBA", "LA", "RGB", "L"):
        target_img = normalized
    elif mode == "P":
        has_alpha = "transparency" in normalized.info
        target_img = normalized.convert("RGBA" if has_alpha else "RGB")
    elif mode in ("PA", "RGBa"):
        target_img = normalized.convert("RGBA")
    else:
        target_img = normalized.convert("RGB")

    clean_png = Image.frombytes(target_img.mode, target_img.size, target_img.tobytes())
    out_png = BytesIO()
    clean_png.save(out_png, format="PNG", optimize=True)
    return out_png.getvalue()


def validate_and_normalize_image(
    *,
    raw_bytes: bytes,
    declared_content_type: str | None,
    raw_filename: str | None,
    settings: Settings,
) -> NormalizedImage:
    """Validate untrusted upload bytes, transpose EXIF orientation, strip metadata, and hash."""
    if not raw_bytes:
        raise ImageValidationError(
            code="EMPTY_UPLOAD_FILE",
            message="Uploaded file must not be empty.",
        )
    if len(raw_bytes) > settings.MAX_UPLOAD_BYTES:
        raise ImageValidationError(
            code="UPLOAD_TOO_LARGE",
            message=(
                f"Uploaded file exceeds maximum allowed size of "
                f"{settings.MAX_UPLOAD_BYTES} bytes."
            ),
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    detected_mime = _detect_magic_mime(raw_bytes)
    allowed_types = {m.strip().lower() for m in settings.ALLOWED_IMAGE_TYPES}
    if detected_mime not in allowed_types:
        raise ImageValidationError(
            code="UNSUPPORTED_IMAGE_FORMAT",
            message=f"Image format '{detected_mime}' is not permitted by configuration.",
        )

    # Require an explicit, matching client MIME declaration
    declared_clean = (declared_content_type or "").split(";")[0].strip().lower()
    if not declared_clean or declared_clean not in allowed_types or declared_clean != detected_mime:
        raise ImageValidationError(
            code="MIME_SIGNATURE_MISMATCH",
            message=(
                f"Declared Content-Type '{declared_clean or '<missing>'}' does not match "
                f"detected file signature '{detected_mime}'."
            ),
        )

    # Require an allowlisted file extension matching the signature whenever filename is supplied
    if raw_filename is not None:
        raw_name_only = _CONTROL_CHARS_RE.sub("", raw_filename.replace("\\", "/")).strip()
        suffix = PurePosixPath(raw_name_only).suffix.lower()
        expected_mime = _EXT_TO_MIME.get(suffix)
        if not suffix or expected_mime is None or expected_mime != detected_mime:
            raise ImageValidationError(
                code="INVALID_IMAGE_EXTENSION",
                message=(
                    f"Filename extension '{suffix or '<missing>'}' is invalid or conflicts with "
                    f"detected image format '{detected_mime}'."
                ),
            )

    expected_pil_format = "JPEG" if detected_mime == "image/jpeg" else "PNG"
    expected_ext: Literal["jpg", "png"] = "jpg" if detected_mime == "image/jpeg" else "png"

    try:
        with _PILLOW_GLOBAL_CONFIG_LOCK:
            previous_max_pixels = Image.MAX_IMAGE_PIXELS
            try:
                Image.MAX_IMAGE_PIXELS = settings.MAX_IMAGE_PIXELS
                with warnings.catch_warnings():
                    warnings.simplefilter("error", Image.DecompressionBombWarning)
                    with Image.open(BytesIO(raw_bytes)) as img:
                        if img.format != expected_pil_format:
                            raise ImageValidationError(
                                code="MIME_SIGNATURE_MISMATCH",
                                message="Decoded image format does not match file signature.",
                            )
                        orig_w, orig_h = img.size
                        if (
                            orig_w <= 0
                            or orig_h <= 0
                            or orig_w > settings.MAX_IMAGE_WIDTH
                            or orig_h > settings.MAX_IMAGE_HEIGHT
                            or (orig_w * orig_h) > settings.MAX_IMAGE_PIXELS
                        ):
                            raise ImageValidationError(
                                code="IMAGE_DIMENSIONS_EXCEEDED",
                                message=(
                                    f"Image dimensions {orig_w}x{orig_h} exceed configured limits "
                                    f"({settings.MAX_IMAGE_WIDTH}x{settings.MAX_IMAGE_HEIGHT}, "
                                    f"max {settings.MAX_IMAGE_PIXELS} pixels)."
                                ),
                            )
                        img.load()
                        normalized_img = ImageOps.exif_transpose(img)
                        norm_w, norm_h = normalized_img.size
                        if (
                            norm_w <= 0
                            or norm_h <= 0
                            or norm_w > settings.MAX_IMAGE_WIDTH
                            or norm_h > settings.MAX_IMAGE_HEIGHT
                            or (norm_w * norm_h) > settings.MAX_IMAGE_PIXELS
                        ):
                            raise ImageValidationError(
                                code="IMAGE_DIMENSIONS_EXCEEDED",
                                message=(
                                    f"Normalized dimensions {norm_w}x{norm_h} exceed "
                                    "configured limits."
                                ),
                            )
                        normalized_bytes = _strip_metadata_from_image(
                            normalized_img,
                            target_mime=detected_mime,
                        )
            finally:
                Image.MAX_IMAGE_PIXELS = previous_max_pixels
    except ImageValidationError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ImageValidationError(
            code="IMAGE_DIMENSIONS_EXCEEDED",
            message="Image exceeds safe pixel decompression bounds.",
        ) from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise ImageValidationError(
            code="MALFORMED_IMAGE_FILE",
            message="Uploaded image file is corrupt or cannot be decoded.",
        ) from exc

    if len(normalized_bytes) > settings.MAX_UPLOAD_BYTES:
        raise ImageValidationError(
            code="UPLOAD_TOO_LARGE",
            message="Normalized image exceeds maximum allowed byte size.",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )

    sha256_hex = hashlib.sha256(normalized_bytes).hexdigest()
    safe_filename = sanitize_display_filename(raw_filename, fallback_ext=expected_ext)
    return NormalizedImage(
        data=normalized_bytes,
        content_type=detected_mime,
        extension=expected_ext,
        size_bytes=len(normalized_bytes),
        sha256=sha256_hex,
        width=norm_w,
        height=norm_h,
        sanitized_filename=safe_filename,
    )
