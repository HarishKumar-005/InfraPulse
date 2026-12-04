"""Private SeaweedFS S3-compatible object storage adapter for InfraPulse evidence."""
from __future__ import annotations

import os
import socket
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse, urlunparse

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError, EndpointConnectionError
from dotenv import dotenv_values

from app.core.config import Settings


class StorageError(Exception):
    """Base error for private object-storage failures."""


class StorageUnavailableError(StorageError):
    """Raised when the SeaweedFS S3 endpoint cannot be reached or times out."""


class StorageBucketMissingError(StorageError):
    """Raised when the configured evidence bucket does not exist."""


class StorageObjectNotFoundError(StorageError):
    """Raised when a requested evidence object key is missing from storage."""


class StorageOperationError(StorageError):
    """Raised when an S3 put, get, head, or delete call fails unexpectedly."""


class EvidenceObjectStorage(Protocol):
    """Abstract storage contract implemented by SeaweedFSStorageClient and test doubles."""

    @property
    def bucket_name(self) -> str: ...

    def ensure_bucket_exists(self) -> None: ...

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None: ...

    def get_object(self, *, object_key: str) -> bytes: ...

    def head_object(self, *, object_key: str) -> int: ...

    def delete_object(self, *, object_key: str) -> None: ...


def resolve_s3_connection_params(settings: Settings) -> tuple[str, str, str]:
    """Resolve S3 endpoint URL and credentials consistently across Compose and host runs."""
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


def _error_code(exc: ClientError) -> str:
    err = exc.response.get("Error", {})
    code = err.get("Code")
    http_status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
    if isinstance(code, str) and code:
        return code
    if http_status == 404:
        return "404"
    return "UNKNOWN"


class SeaweedFSStorageClient:
    """Private S3-compatible client bound to SeaweedFS (`infrapulse-evidence`)."""

    def __init__(self, settings: Settings) -> None:
        endpoint_url, access_key, secret_key = resolve_s3_connection_params(settings)
        self._bucket = settings.S3_BUCKET
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=settings.S3_REGION,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=Config(
                s3={"addressing_style": "path"},
                signature_version="s3v4",
                connect_timeout=5,
                read_timeout=15,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        )

    @property
    def bucket_name(self) -> str:
        return self._bucket

    def ensure_bucket_exists(self) -> None:
        """Verify private evidence bucket exists or create it without public ACLs."""
        try:
            self._client.head_bucket(Bucket=self._bucket)
            return
        except ClientError as exc:
            code = _error_code(exc)
            if code not in ("404", "NoSuchBucket", "NotFound"):
                raise StorageOperationError(
                    f"Unable to inspect private bucket '{self._bucket}' ({code})."
                ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage connection failed.") from exc

        try:
            self._client.create_bucket(Bucket=self._bucket)
        except ClientError as exc:
            code = _error_code(exc)
            if code in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                return
            raise StorageOperationError(
                f"Failed to provision private bucket '{self._bucket}' ({code})."
            ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage provisioning failed.") from exc

    def put_object(self, *, object_key: str, data: bytes, content_type: str) -> None:
        """Persist normalized image bytes in the private bucket."""
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=object_key,
                Body=data,
                ContentType=content_type,
            )
        except ClientError as exc:
            code = _error_code(exc)
            if code in ("NoSuchBucket",):
                raise StorageBucketMissingError(
                    f"Evidence storage bucket '{self._bucket}' is missing."
                ) from exc
            raise StorageOperationError(
                f"Failed to write evidence object to private storage ({code})."
            ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage write failed.") from exc

    def get_object(self, *, object_key: str) -> bytes:
        """Retrieve stored object bytes from the private bucket."""
        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=object_key)
            body = resp["Body"]
            try:
                return body.read()
            finally:
                body.close()
        except ClientError as exc:
            code = _error_code(exc)
            if code in ("NoSuchKey", "404", "NotFound"):
                raise StorageObjectNotFoundError(
                    "Evidence object was not found in private storage."
                ) from exc
            if code == "NoSuchBucket":
                raise StorageBucketMissingError(
                    f"Evidence storage bucket '{self._bucket}' is missing."
                ) from exc
            raise StorageOperationError(
                f"Failed to read evidence object from private storage ({code})."
            ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage read failed.") from exc

    def head_object(self, *, object_key: str) -> int:
        """Verify stored object existence and return stored ContentLength."""
        try:
            resp = self._client.head_object(Bucket=self._bucket, Key=object_key)
            return int(resp.get("ContentLength", 0))
        except ClientError as exc:
            code = _error_code(exc)
            if code in ("NoSuchKey", "404", "NotFound"):
                raise StorageObjectNotFoundError(
                    "Evidence object was not found in private storage."
                ) from exc
            if code == "NoSuchBucket":
                raise StorageBucketMissingError(
                    f"Evidence storage bucket '{self._bucket}' is missing."
                ) from exc
            raise StorageOperationError(
                f"Failed to inspect evidence object metadata ({code})."
            ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage inspection failed.") from exc

    def delete_object(self, *, object_key: str) -> None:
        """Remove a stored object (used strictly for compensating cleanup on DB failure)."""
        try:
            self._client.delete_object(Bucket=self._bucket, Key=object_key)
        except ClientError as exc:
            code = _error_code(exc)
            raise StorageOperationError(
                f"Failed to delete evidence object during cleanup ({code})."
            ) from exc
        except EndpointConnectionError as exc:
            raise StorageUnavailableError("Evidence object storage is unavailable.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailableError("Evidence object storage deletion failed.") from exc
