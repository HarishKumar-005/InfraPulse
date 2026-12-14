"""Advisory-only AI inspection policies and verification-method guardrails."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.ai.domain.criteria import DEFAULT_CRITERION_POLICY_VERSION, InspectionCriterion
from app.ai.domain.vocabulary import (
    OUTCOME_SEMANTICS,
    VerificationMethod,
    VisualAssessmentOutcome,
    get_outcome_semantics,
)

DEFAULT_INSPECTION_POLICY_VERSION = DEFAULT_CRITERION_POLICY_VERSION


def describe_outcome_semantics(outcome: VisualAssessmentOutcome) -> str:
    """Return canonical non-overlapping meaning for a visual assessment outcome."""
    return get_outcome_semantics(outcome)


ALL_OUTCOME_SEMANTICS: dict[VisualAssessmentOutcome, str] = dict(OUTCOME_SEMANTICS)


class AdvisoryPolicyMetadata(BaseModel):
    """Immutable policy assertions guaranteeing AI remains strictly advisory."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy_version: str = Field(
        default=DEFAULT_INSPECTION_POLICY_VERSION,
        min_length=1,
        max_length=64,
    )
    allow_autonomous_approval: Literal[False] = False
    requires_human_inspector_decision: Literal[True] = True
    confidence_is_engineering_quality: Literal[False] = False


class AdvisoryPolicyDecision(BaseModel):
    """Summary of submittable visual criteria vs. non-visual criteria under policy."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy: AdvisoryPolicyMetadata
    submittable_visual_criteria: tuple[InspectionCriterion, ...]
    excluded_non_visual_criteria: tuple[InspectionCriterion, ...]

    @property
    def has_visual_checks(self) -> bool:
        return len(self.submittable_visual_criteria) > 0


def filter_visual_criteria(
    criteria: Sequence[InspectionCriterion],
) -> tuple[InspectionCriterion, ...]:
    """Return strictly VISUAL criteria; excludes INSTRUMENT_OR_DOCUMENT and DETERMINISTIC."""
    return tuple(c for c in criteria if c.verification_method == VerificationMethod.VISUAL)


def validate_criterion_outcome(
    *,
    criterion: InspectionCriterion,
    outcome: VisualAssessmentOutcome,
) -> VisualAssessmentOutcome:
    """Ensure a reported outcome is permitted by the criterion's verification method."""
    if outcome not in criterion.permitted_outcomes:
        permitted = ", ".join(o.value for o in criterion.permitted_outcomes)
        raise ValueError(
            f"Outcome '{outcome.value}' is not permitted for criterion "
            f"'{criterion.criterion_id}' (allowed: {permitted})."
        )
    return outcome


def evaluate_advisory_policy(
    criteria: Sequence[InspectionCriterion],
    *,
    policy_version: str = DEFAULT_INSPECTION_POLICY_VERSION,
) -> AdvisoryPolicyDecision:
    """Partition criteria into submittable visual checks and non-visual checks."""
    visual = filter_visual_criteria(criteria)
    non_visual = tuple(c for c in criteria if c.verification_method != VerificationMethod.VISUAL)
    return AdvisoryPolicyDecision(
        policy=AdvisoryPolicyMetadata(policy_version=policy_version),
        submittable_visual_criteria=visual,
        excluded_non_visual_criteria=non_visual,
    )
