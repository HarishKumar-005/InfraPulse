"""Authorized private SeaweedFS evidence retrieval with strict integrity verification."""
from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.ai.domain.vocabulary import EvidenceMediaMimeType
from app.ai.infrastructure.errors import (
    EvidenceAccessDeniedError,
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidenceStorageUnavailableError,
    InvalidEvidenceImageError,
    UnsupportedEvidenceMediaTypeError,
)
from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext
from app.models.evidence import Evidence
from app.repositories.evidence_repository import EvidenceRepository
from app.services.authorization_service import AuthorizationService
from app.storage.seaweedfs_s3 import (
    EvidenceObjectStorage,
    StorageBucketMissingError,
    StorageError,
    StorageObjectNotFoundError,
    StorageUnavailableError,
)

logger = logging.getLogger(__name__)

_JPEG_MAGIC = b"\xff\xd8\xff"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class VerifiedEvidenceBinary:
    """Trusted in-memory retrieval result after RBAC and SHA-256 verification.

    Kept strictly inside the backend trust boundary; ``raw_bytes`` are omitted from
    ``repr()`` and ``str()``.
    """

    evidence_id: uuid.UUID
    activity_code: str
    activity_name: str
    requirement_code: str
    requirement_label: str
    requirement_description: str | None
    photo_guidance: str | None
    content_type: EvidenceMediaMimeType
    raw_bytes: bytes = field(repr=False)
    size_bytes: int
    verified_sha256: str
    width: int
    height: int

    def __str__(self) -> str:
        return (
            f"VerifiedEvidenceBinary(evidence_id={self.evidence_id!r}, "
            f"content_type={self.content_type.value!r}, size_bytes={self.size_bytes}, "
            f"raw_bytes=<{len(self.raw_bytes)} bytes redacted>)"
        )


def _resolve_snapshot_requirement_text(ev: Evidence) -> tuple[str, str, str | None, str | None]:
    """Use frozen submission snapshot requirement text when present, else ORM requirement."""
    req = ev.requirement
    code = req.code
    label = req.label
    description = req.description
    photo_guidance = req.photo_guidance

    sub = getattr(ev, "submission", None)
    snapshot: list[dict[str, Any]] | None = (
        getattr(sub, "checklist_snapshot_json", None) if sub is not None else None
    )
    if snapshot:
        req_id_str = str(ev.requirement_id)
        for entry in snapshot:
            if str(entry.get("requirement_id", "")) == req_id_str:
                code = str(entry.get("code") or code)
                label = str(entry.get("label") or label)
                raw_desc = entry.get("description")
                description = str(raw_desc) if raw_desc is not None else None
                raw_guidance = entry.get("photo_guidance")
                photo_guidance = str(raw_guidance) if raw_guidance is not None else None
                break
    return code, label, description, photo_guidance


class PrivateEvidenceRetriever:
    """Retrieves and integrity-verifies private SeaweedFS evidence for AI preparation."""

    def __init__(
        self,
        *,
        storage: EvidenceObjectStorage,
        evidence_repo: EvidenceRepository | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._storage = storage
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._authz_service = authz_service or AuthorizationService()

    def retrieve_verified_evidence(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
    ) -> VerifiedEvidenceBinary:
        """Authorize caller, fetch original bytes from SeaweedFS, and verify size & SHA-256."""
        if not auth.has_permission(Permission.EVIDENCE_READ):
            raise EvidenceAccessDeniedError(
                "Missing required permission 'evidence:read' to access evidence."
            )

        ev = self._evidence_repo.get_evidence_for_ai_preparation(
            session,
            evidence_id=evidence_id,
            project_id=auth.project_id,
        )
        if ev is None:
            raise EvidenceNotFoundError("Evidence record was not found in this project.")

        try:
            self._authz_service.enforce_contractor_scope(
                auth,
                resource_project_id=ev.work_package.project_id,
                resource_contractor_id=ev.work_package.contractor_id,
                resource_assigned_engineer_id=ev.work_package.assigned_engineer_id,
                require_engineer_assignment=True,
            )
        except AppError as exc:
            if exc.status_code == 404:
                raise EvidenceNotFoundError(
                    "Evidence record was not found in this project."
                ) from exc
            raise EvidenceAccessDeniedError(exc.message) from exc

        if ev.status != "STORED":
            raise EvidenceAccessDeniedError(
                f"Evidence record in '{ev.status}' state is not available for AI preparation."
            )

        try:
            expected_mime = EvidenceMediaMimeType(ev.content_type.strip().lower())
        except ValueError as exc:
            raise UnsupportedEvidenceMediaTypeError(
                "Stored evidence media type is not supported for AI preparation."
            ) from exc

        expected_sha256 = (ev.sha256 or "").strip().lower()
        if ev.size_bytes <= 0 or len(expected_sha256) != 64:
            raise EvidenceIntegrityError(
                "Persisted evidence integrity metadata is incomplete or invalid."
            )

        try:
            raw_bytes = self._storage.get_object(object_key=ev.object_key)
        except (
            StorageObjectNotFoundError,
            StorageBucketMissingError,
            StorageUnavailableError,
            StorageError,
        ) as exc:
            logger.warning(
                "Private evidence storage retrieval failed for evidence_id=%s error_type=%s",
                ev.id,
                type(exc).__name__,
            )
            raise EvidenceStorageUnavailableError(
                "Evidence object could not be retrieved from private storage."
            ) from exc

        if not raw_bytes:
            raise InvalidEvidenceImageError("Retrieved evidence object is empty.")

        if len(raw_bytes) != ev.size_bytes:
            logger.error(
                "Evidence byte size mismatch for evidence_id=%s expected=%d actual=%d",
                ev.id,
                ev.size_bytes,
                len(raw_bytes),
            )
            raise EvidenceIntegrityError(
                "Retrieved evidence object size does not match persisted metadata."
            )

        actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha256 != expected_sha256:
            logger.error("Evidence SHA-256 verification failed for evidence_id=%s", ev.id)
            raise EvidenceIntegrityError(
                "Retrieved evidence object failed SHA-256 integrity verification."
            )

        if expected_mime == EvidenceMediaMimeType.JPEG and not raw_bytes.startswith(_JPEG_MAGIC):
            raise InvalidEvidenceImageError(
                "Retrieved JPEG evidence failed magic-byte signature verification."
            )
        if expected_mime == EvidenceMediaMimeType.PNG and not raw_bytes.startswith(_PNG_MAGIC):
            raise InvalidEvidenceImageError(
                "Retrieved PNG evidence failed magic-byte signature verification."
            )

        req_code, req_label, req_desc, photo_guidance = _resolve_snapshot_requirement_text(ev)
        act = ev.work_package.activity_type
        return VerifiedEvidenceBinary(
            evidence_id=ev.id,
            activity_code=act.code,
            activity_name=act.name,
            requirement_code=req_code,
            requirement_label=req_label,
            requirement_description=req_desc,
            photo_guidance=photo_guidance,
            content_type=expected_mime,
            raw_bytes=raw_bytes,
            size_bytes=ev.size_bytes,
            verified_sha256=expected_sha256,
            width=ev.width,
            height=ev.height,
        )
