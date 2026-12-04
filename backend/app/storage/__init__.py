"""Private SeaweedFS S3 object storage adapter package."""

from app.storage.seaweedfs_s3 import (
    EvidenceObjectStorage,
    SeaweedFSStorageClient,
    StorageBucketMissingError,
    StorageError,
    StorageObjectNotFoundError,
    StorageOperationError,
    StorageUnavailableError,
)

__all__ = [
    "EvidenceObjectStorage",
    "SeaweedFSStorageClient",
    "StorageBucketMissingError",
    "StorageError",
    "StorageObjectNotFoundError",
    "StorageOperationError",
    "StorageUnavailableError",
]
