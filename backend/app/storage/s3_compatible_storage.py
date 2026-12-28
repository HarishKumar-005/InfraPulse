"""Provider-neutral private S3-compatible object storage adapter for InfraPulse evidence.

Supports:
- ``STORAGE_PROVIDER=local_s3``: local SeaweedFS S3 endpoint for dev/test/USB harness.
- ``STORAGE_PROVIDER=neon_s3``: managed Neon Object Storage (private bucket, SigV4, path-style,
  branch-scoped ``AWS_*`` credentials injected strictly server-side).
"""
from __future__ import annotations

import logging
import os
import random
import socket
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse, urlunparse

import boto3
from botocore.config import Config
from botocore.exceptions import (
    BotoCoreError,
    ClientError,
    ConnectTimeoutError,
    EndpointConnectionError,
    ReadTimeoutError,
)
from dotenv import dotenv_values

from app.core.config import Settings

logger = logging.getLogger(__name__)

_MAX_THROTTLE_ATTEMPTS = 3
_BASE_BACKOFF_SECONDS = 0.25
_MAX_BACKOFF_SECONDS = 2.0


class StorageError(Exception):
    """Base error for private object-storage failures."""


class StorageUnavailableError(StorageError):
    """Raised when the S3 endpoint cannot be reached, times out, or is restricted."""


class StorageQuotaExceededError(StorageUnavailableError):
    """Raised when provider quota/compute allowance is exhausted (HTTP 402)."""


class StorageThrottledError(StorageUnavailableError):
    """Raised when provider rate-limits or returns transient 503 SlowDown/429."""


class StorageBucketMissingError(StorageError):
    """Raised when the configured evidence bucket does not exist."""


class StorageObjectNotFoundError(StorageError):
    """Raised when a requested evidence object key is missing from storage."""


class StorageOperationError(StorageError):
    """Raised when an S3 put, get, head, or delete call fails unexpectedly."""


class StorageAuthError(StorageOperationError):
    """Raised on invalid, expired, or unauthorized storage credentials (HTTP 403)."""


class EvidenceObjectStorage(Protocol):
    """Abstract storage contract implemented by S3CompatibleStorageClient and test doubles."""

    @property
    def bucket_name(self) -> str: ...

    def ensure_bucket_exists(self) -> None: ...

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None: ...

    def get_object(self, *, object_key: str) -> bytes: ...

    def head_object(self, *, object_key: str) -> int: ...

    def delete_object(self, *, object_key: str) -> None: ...


def resolve_s3_region(settings: Settings) -> str:
    """Resolve the active S3 signing region for the configured storage provider."""
    if settings.STORAGE_PROVIDER == "neon_s3":
        region = (settings.AWS_REGION or settings.S3_REGION or "").strip()
        if not region:
            raise StorageOperationError(
                "AWS_REGION must be configured when STORAGE_PROVIDER='neon_s3'."
            )
        return region
    return (settings.S3_REGION or "us-east-1").strip()


def resolve_s3_connection_params(settings: Settings) -> tuple[str, str, str]:
    """Resolve S3 endpoint URL and credentials consistently across providers and Compose/host.

    Returns ``(endpoint_url, access_key_id, secret_access_key)``.
    In ``neon_s3`` mode, never reads local SeaweedFS defaults or falls back to localhost.
    """
    if settings.STORAGE_PROVIDER == "neon_s3":
        endpoint_url = (settings.AWS_ENDPOINT_URL_S3 or "").strip()
        if not endpoint_url and settings.S3_ENDPOINT_URL.strip().startswith("https://"):
            endpoint_url = settings.S3_ENDPOINT_URL.strip()
        parsed = urlparse(endpoint_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise StorageOperationError(
                "AWS_ENDPOINT_URL_S3 must be an HTTPS endpoint when STORAGE_PROVIDER='neon_s3'."
            )
        if parsed.hostname.lower() in ("localhost", "127.0.0.1", "seaweedfs"):
            raise StorageOperationError(
                "Refusing local storage hostname when STORAGE_PROVIDER='neon_s3'."
            )
        access_key = (
            settings.AWS_ACCESS_KEY_ID.get_secret_value().strip()
            if settings.AWS_ACCESS_KEY_ID is not None
            else ""
        )
        secret_key = (
            settings.AWS_SECRET_ACCESS_KEY.get_secret_value().strip()
            if settings.AWS_SECRET_ACCESS_KEY is not None
            else ""
        )
        if not access_key or not secret_key:
            raise StorageAuthError(
                "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set for neon_s3."
            )
        return endpoint_url.rstrip("/"), access_key, secret_key

    raw_url = settings.S3_ENDPOINT_URL
    parsed = urlparse(raw_url)
    access_key = settings.S3_ACCESS_KEY_ID
    secret_key = settings.S3_SECRET_ACCESS_KEY

    if parsed.hostname in ("seaweedfs", "localhost", "127.0.0.1"):
        use_host_fallback = parsed.hostname == "seaweedfs"
        if use_host_fallback:
            try:
                socket.getaddrinfo("seaweedfs", None)
                use_host_fallback = False
            except OSError:
                use_host_fallback = True

        needs_default_creds = (
            access_key == "infrapulse-local-key"
            or secret_key == "infrapulse-local-secret"
        )
        if use_host_fallback or needs_default_creds:
            dotenv_path = Path(__file__).resolve().parents[3] / ".env"
            dotenv_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
            env_map = {**dotenv_vals, **os.environ}
            resolved_url = raw_url
            if use_host_fallback:
                netloc = f"localhost:{parsed.port}" if parsed.port is not None else "localhost"
                resolved_url = urlunparse(parsed._replace(netloc=netloc))
            if access_key == "infrapulse-local-key" or use_host_fallback:
                access_key = env_map.get("S3_ACCESS_KEY_ID") or access_key
            if secret_key == "infrapulse-local-secret" or use_host_fallback:
                secret_key = env_map.get("S3_SECRET_ACCESS_KEY") or secret_key
            return resolved_url, access_key, secret_key

    return raw_url, access_key, secret_key


def _error_code_and_status(exc: ClientError) -> tuple[str, int | None]:
    err = exc.response.get("Error", {})
    code = err.get("Code")
    raw_status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    http_status = int(raw_status) if isinstance(raw_status, int) else None
    if isinstance(code, str) and code:
        return code, http_status
    if http_status == 404:
        return "404", http_status
    if http_status is not None:
        return f"HTTP_{http_status}", http_status
    return "UNKNOWN", None


def _classify_client_error(
    exc: ClientError,
    *,
    bucket: str,
    operation: str,
) -> StorageError:
    """Map S3 ClientError responses into safe, retry-aware typed storage exceptions."""
    code, http_status = _error_code_and_status(exc)
    if http_status == 402 or code in ("PaymentRequired", "QuotaExceeded"):
        return StorageQuotaExceededError(
            "Private evidence storage quota or allowance has been exceeded."
        )
    if http_status == 403 or code in (
        "AccessDenied",
        "InvalidAccessKeyId",
        "SignatureDoesNotMatch",
        "ExpiredToken",
        "InvalidToken",
        "UnauthorizedOperation",
    ):
        return StorageAuthError(
            f"Private evidence storage authorization failed during {operation} ({code})."
        )
    if http_status in (429, 503) or code in (
        "SlowDown",
        "Throttling",
        "ThrottlingException",
        "RequestLimitExceeded",
        "ServiceUnavailable",
    ):
        return StorageThrottledError(
            f"Private evidence storage is temporarily throttled or unavailable ({code})."
        )
    if code == "NoSuchBucket":
        return StorageBucketMissingError(
            f"Evidence storage bucket '{bucket}' is missing."
        )
    if code in ("NoSuchKey", "404", "NotFound") or http_status == 404:
        return StorageObjectNotFoundError(
            "Evidence object was not found in private storage."
        )
    if http_status is not None and http_status >= 500:
        return StorageUnavailableError(
            f"Evidence object storage returned a server error during {operation} ({code})."
        )
    return StorageOperationError(
        f"Failed to {operation} evidence object in private storage ({code})."
    )


def _backoff_delay(attempt: int) -> float:
    base = min(_MAX_BACKOFF_SECONDS, _BASE_BACKOFF_SECONDS * (2 ** (attempt - 1)))
    return base * (0.5 + random.random() * 0.5)  # noqa: S311 - non-crypto retry jitter


def _run_with_bounded_retry[T](
    fn: Callable[[], T],
    *,
    bucket: str,
    operation: str,
) -> T:
    """Retry ONLY transient 429 / 503 SlowDown throttling; never retry 402/403/404."""
    last_exc: StorageError | None = None
    for attempt in range(1, _MAX_THROTTLE_ATTEMPTS + 1):
        try:
            return fn()
        except ClientError as exc:
            classified = _classify_client_error(exc, bucket=bucket, operation=operation)
            if isinstance(classified, StorageThrottledError) and attempt < _MAX_THROTTLE_ATTEMPTS:
                last_exc = classified
                delay = _backoff_delay(attempt)
                logger.warning(
                    "Storage %s throttled (attempt %d/%d); retrying in %.2fs",
                    operation,
                    attempt,
                    _MAX_THROTTLE_ATTEMPTS,
                    delay,
                )
                time.sleep(delay)
                continue
            raise classified from exc
        except (ConnectTimeoutError, ReadTimeoutError, EndpointConnectionError) as exc:
            raise StorageUnavailableError(
                "Evidence object storage is unavailable or timed out."
            ) from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError(
                f"Evidence object storage {operation} connection failed."
            ) from exc
    assert last_exc is not None
    raise last_exc


class S3CompatibleStorageClient:
    """Private S3-compatible client for SeaweedFS (local_s3) and Neon Object Storage (neon_s3)."""

    def __init__(self, settings: Settings) -> None:
        self._provider = settings.STORAGE_PROVIDER
        endpoint_url, access_key, secret_key = resolve_s3_connection_params(settings)
        region_name = resolve_s3_region(settings)
        self._bucket = settings.S3_BUCKET.strip()
        if not self._bucket:
            raise StorageOperationError("S3_BUCKET must not be blank.")

        s3_config = Config(
            s3={"addressing_style": "path"},
            signature_version="s3v4",
            connect_timeout=5,
            read_timeout=30,
            # Bounded retry is handled explicitly so 402/403 are never retried blindly.
            retries={"max_attempts": 1, "mode": "standard"},
            request_checksum_calculation=settings.S3_REQUEST_CHECKSUM_CALCULATION,
            response_checksum_validation=settings.S3_RESPONSE_CHECKSUM_VALIDATION,
        )

        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region_name,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=s3_config,
        )

    @property
    def bucket_name(self) -> str:
        return self._bucket

    @property
    def provider(self) -> str:
        return self._provider

    def ensure_bucket_exists(self, *, allow_create: bool | None = None) -> None:
        """Verify private evidence bucket exists; create only when explicitly permitted."""
        should_create = (self._provider != "neon_s3") if allow_create is None else allow_create
        try:
            _run_with_bounded_retry(
                lambda: self._client.head_bucket(Bucket=self._bucket),
                bucket=self._bucket,
                operation="inspect bucket",
            )
            return
        except StorageObjectNotFoundError as exc:
            if not should_create:
                raise StorageBucketMissingError(
                    f"Evidence storage bucket '{self._bucket}' does not exist."
                ) from exc
        except StorageBucketMissingError:
            if not should_create:
                raise

        try:
            self._client.create_bucket(Bucket=self._bucket)
        except ClientError as exc:
            code, _ = _error_code_and_status(exc)
            if code in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                return
            raise _classify_client_error(
                exc, bucket=self._bucket, operation="create bucket"
            ) from exc
        except (ConnectTimeoutError, ReadTimeoutError, EndpointConnectionError) as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError(
                "Evidence object storage provisioning failed."
            ) from exc

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        """Persist normalized image bytes in the private bucket."""
        _run_with_bounded_retry(
            lambda: self._client.put_object(
                Bucket=self._bucket,
                Key=object_key,
                Body=data,
                ContentType=content_type,
            ),
            bucket=self._bucket,
            operation="write",
        )

    def get_object(self, *, object_key: str) -> bytes:
        """Retrieve stored object bytes from the private bucket."""

        def _fetch() -> bytes:
            resp = self._client.get_object(Bucket=self._bucket, Key=object_key)
            body = resp["Body"]
            try:
                return bytes(body.read())
            finally:
                body.close()

        return _run_with_bounded_retry(
            _fetch,
            bucket=self._bucket,
            operation="read",
        )

    def head_object(self, *, object_key: str) -> int:
        """Verify stored object existence and return stored ContentLength."""
        resp = _run_with_bounded_retry(
            lambda: self._client.head_object(Bucket=self._bucket, Key=object_key),
            bucket=self._bucket,
            operation="inspect",
        )
        return int(resp.get("ContentLength", 0))

    def delete_object(self, *, object_key: str) -> None:
        """Remove a stored object (used strictly for compensating cleanup on DB failure)."""
        _run_with_bounded_retry(
            lambda: self._client.delete_object(Bucket=self._bucket, Key=object_key),
            bucket=self._bucket,
            operation="delete",
        )


# Compatibility alias retained for existing imports/tests.
SeaweedFSStorageClient = S3CompatibleStorageClient
