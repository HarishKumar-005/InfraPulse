"""Backward-compatible re-export of provider-neutral S3-compatible object storage adapter."""
from __future__ import annotations

from app.storage.s3_compatible_storage import (
    EvidenceObjectStorage,
    S3CompatibleStorageClient,
    SeaweedFSStorageClient,
    StorageAuthError,
    StorageBucketMissingError,
    StorageError,
    StorageObjectNotFoundError,
    StorageOperationError,
    StorageQuotaExceededError,
    StorageThrottledError,
    StorageUnavailableError,
    resolve_s3_connection_params,
    resolve_s3_region,
)

__all__ = [
    "EvidenceObjectStorage",
    "S3CompatibleStorageClient",
    "SeaweedFSStorageClient",
    "StorageAuthError",
    "StorageBucketMissingError",
    "StorageError",
    "StorageObjectNotFoundError",
    "StorageOperationError",
    "StorageQuotaExceededError",
    "StorageThrottledError",
    "StorageUnavailableError",
    "resolve_s3_connection_params",
    "resolve_s3_region",
]
