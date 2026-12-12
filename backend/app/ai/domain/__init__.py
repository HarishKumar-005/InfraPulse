"""Pure domain vocabulary, criteria catalog, and advisory policies for AI inspection."""
from __future__ import annotations

from app.ai.domain.criteria import (
    DEFAULT_CRITERION_CATALOG,
    CriterionResolutionResult,
    CriterionResolutionStatus,
    InspectionCriterion,
    InspectionCriterionCatalog,
)
from app.ai.domain.policy import (
    DEFAULT_INSPECTION_POLICY_VERSION,
    AdvisoryPolicyDecision,
    AdvisoryPolicyMetadata,
    evaluate_advisory_policy,
    filter_visual_criteria,
    validate_criterion_outcome,
)
from app.ai.domain.vocabulary import (
    DEFAULT_VISUAL_PERMITTED_OUTCOMES,
    AIExecutionStatus,
    EvidenceMediaMimeType,
    RequiredEvidenceKind,
    VerificationMethod,
    VisualAssessmentOutcome,
)

__all__ = [
    "AIExecutionStatus",
    "AdvisoryPolicyDecision",
    "AdvisoryPolicyMetadata",
    "CriterionResolutionResult",
    "CriterionResolutionStatus",
    "DEFAULT_CRITERION_CATALOG",
    "DEFAULT_INSPECTION_POLICY_VERSION",
    "DEFAULT_VISUAL_PERMITTED_OUTCOMES",
    "EvidenceMediaMimeType",
    "InspectionCriterion",
    "InspectionCriterionCatalog",
    "RequiredEvidenceKind",
    "VerificationMethod",
    "VisualAssessmentOutcome",
    "evaluate_advisory_policy",
    "filter_visual_criteria",
    "validate_criterion_outcome",
]
