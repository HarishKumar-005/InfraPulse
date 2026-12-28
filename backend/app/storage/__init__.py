"""Private S3-compatible object storage adapter package."""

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
]
