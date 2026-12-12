"""Trusted backend infrastructure for private evidence retrieval and AI preparation."""
from __future__ import annotations

from app.ai.infrastructure.context_assembler import (
    EvidenceInspectionPreparer,
    PreparedEvidenceBundle,
    SanitizedInspectionContext,
    assemble_sanitized_inspection_context,
)
from app.ai.infrastructure.errors import (
    EvidenceAccessDeniedError,
    EvidenceIntegrityError,
    EvidenceNotFoundError,
    EvidencePreparationError,
    EvidenceStorageUnavailableError,
    ImageDerivativePreparationError,
    InvalidEvidenceImageError,
    UnsupportedEvidenceMediaTypeError,
    UnsupportedInspectionContextError,
)
from app.ai.infrastructure.evidence_retriever import (
    PrivateEvidenceRetriever,
    VerifiedEvidenceBinary,
)
from app.ai.infrastructure.image_derivative import (
    PreparedEvidenceImage,
    prepare_ai_image_derivative,
)

__all__ = [
    "EvidenceAccessDeniedError",
    "EvidenceInspectionPreparer",
    "EvidenceIntegrityError",
    "EvidenceNotFoundError",
    "EvidencePreparationError",
    "EvidenceStorageUnavailableError",
    "ImageDerivativePreparationError",
    "InvalidEvidenceImageError",
    "PreparedEvidenceBundle",
    "PreparedEvidenceImage",
    "PrivateEvidenceRetriever",
    "SanitizedInspectionContext",
    "UnsupportedEvidenceMediaTypeError",
    "UnsupportedInspectionContextError",
    "VerifiedEvidenceBinary",
    "assemble_sanitized_inspection_context",
    "prepare_ai_image_derivative",
]
