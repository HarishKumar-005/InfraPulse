"""Provider-independent assessment vocabulary for InfraPulse visual QA screening.

Execution lifecycle statuses (``PENDING``, ``COMPLETED``, ``FAILED``) are strictly
separated from domain visual assessment outcomes and never imply Quality Inspector
acceptance, rejection, or payment release.
"""
from __future__ import annotations

from enum import StrEnum


class AIExecutionStatus(StrEnum):
    """Execution lifecycle state for an AI screening run (matches ai_findings.status).

    These states track job execution only and are never inspection verdicts.
    """

    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class VisualAssessmentOutcome(StrEnum):
    """Normalized advisory outcome for a single inspection criterion.

    Advisory only: AI assessments never produce ACCEPTED/REJECTED QA decisions
    and never unlock downstream work packages or payments.
    """

    VISIBLY_SATISFIED = "VISIBLY_SATISFIED"
    VISIBLE_ISSUE = "VISIBLE_ISSUE"
    INCONCLUSIVE = "INCONCLUSIVE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    NOT_VISUALLY_VERIFIABLE = "NOT_VISUALLY_VERIFIABLE"


class VerificationMethod(StrEnum):
    """Distinguishes visual AI-assistable checks from instrument and deterministic checks."""

    VISUAL = "VISUAL"
    INSTRUMENT_OR_DOCUMENT = "INSTRUMENT_OR_DOCUMENT"
    DETERMINISTIC = "DETERMINISTIC"


class RequiredEvidenceKind(StrEnum):
    """Kind of evidence artifact required to evaluate an inspection criterion."""

    PHOTOGRAPH = "PHOTOGRAPH"
    CALIBRATED_GAUGE_PHOTO = "CALIBRATED_GAUGE_PHOTO"
    FIELD_INSTRUMENT_RECORD = "FIELD_INSTRUMENT_RECORD"
    DOCUMENT_CERTIFICATE = "DOCUMENT_CERTIFICATE"
    SYSTEM_TELEMETRY = "SYSTEM_TELEMETRY"


class EvidenceMediaMimeType(StrEnum):
    """Supported photographic MIME types matching InfraPulse Evidence storage rules."""

    JPEG = "image/jpeg"
    PNG = "image/png"


DEFAULT_VISUAL_PERMITTED_OUTCOMES: tuple[VisualAssessmentOutcome, ...] = (
    VisualAssessmentOutcome.VISIBLY_SATISFIED,
    VisualAssessmentOutcome.VISIBLE_ISSUE,
    VisualAssessmentOutcome.INCONCLUSIVE,
    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
)

OUTCOME_SEMANTICS: dict[VisualAssessmentOutcome, str] = {
    VisualAssessmentOutcome.VISIBLY_SATISFIED: (
        "The required visual condition is sufficiently observable in the photograph and appears "
        "visibly satisfied."
    ),
    VisualAssessmentOutcome.VISIBLE_ISSUE: (
        "A specific, identifiable visible condition in the photograph conflicts with the "
        "inspection requirement."
    ),
    VisualAssessmentOutcome.INCONCLUSIVE: (
        "The image contains relevant visual information for the requirement, but ambiguity "
        "prevents reliably determining whether the requirement is satisfied."
    ),
    VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE: (
        "The photograph is missing required detail, obstructed, backfilled/concealed, poorly "
        "framed, blurry, or otherwise unsuitable for evaluating the requested criterion."
    ),
    VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE: (
        "The requested condition cannot be established through ordinary visual inspection of "
        "photographs (for example, compaction density, thickness, strength, depth, or electrical "
        "continuity) and requires instrument measurements, documents, or system checks."
    ),
}


def get_outcome_semantics(outcome: VisualAssessmentOutcome) -> str:
    """Return the canonical domain definition for a normalized assessment outcome."""
    return OUTCOME_SEMANTICS[outcome]
