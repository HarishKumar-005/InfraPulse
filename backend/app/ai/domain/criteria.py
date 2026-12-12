"""Infrastructure inspection criterion models and extensible requirement-to-criterion catalog."""
from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Sequence
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.ai.domain.vocabulary import (
    DEFAULT_VISUAL_PERMITTED_OUTCOMES,
    RequiredEvidenceKind,
    VerificationMethod,
    VisualAssessmentOutcome,
)

DEFAULT_CRITERION_POLICY_VERSION = "2026-12-v1"
_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_]{1,63}$")
_CRITERION_ID_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{2,127}$")


class CriterionResolutionStatus(StrEnum):
    """Explicit outcome of looking up criteria for an activity/requirement pair."""

    SUPPORTED = "SUPPORTED"
    UNSUPPORTED_REQUIREMENT = "UNSUPPORTED_REQUIREMENT"


class InspectionCriterion(BaseModel):
    """Normalized, provider-independent inspection criterion for an evidence requirement."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    criterion_id: str = Field(min_length=3, max_length=128)
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=1000)
    activity_code: str = Field(min_length=2, max_length=64)
    requirement_code: str = Field(min_length=2, max_length=64)
    verification_method: VerificationMethod
    required_evidence_type: RequiredEvidenceKind
    permitted_outcomes: tuple[VisualAssessmentOutcome, ...] = Field(min_length=1)
    inspection_guidance: str | None = Field(default=None, max_length=1000)
    policy_version: str = Field(
        default=DEFAULT_CRITERION_POLICY_VERSION,
        min_length=1,
        max_length=64,
    )
    criterion_version: str = Field(default="1.0", min_length=1, max_length=32)

    @field_validator("criterion_id")
    @classmethod
    def _validate_criterion_id(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CRITERION_ID_RE.match(normalized):
            raise ValueError(
                "criterion_id must be 3-128 characters of uppercase letters, "
                "digits, '.', '_', or '-'."
            )
        return normalized

    @field_validator("activity_code", "requirement_code")
    @classmethod
    def _validate_upper_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CODE_RE.match(normalized):
            raise ValueError(
                "Code must be 2-64 characters of uppercase letters, digits, or '_' "
                "starting with an alphanumeric character."
            )
        return normalized

    @field_validator("name", "description", "policy_version", "criterion_version")
    @classmethod
    def _require_non_blank(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        if "\x00" in stripped:
            raise ValueError("Field must not contain null bytes.")
        return stripped

    @field_validator("inspection_guidance")
    @classmethod
    def _clean_optional_guidance(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if "\x00" in stripped:
            raise ValueError("inspection_guidance must not contain null bytes.")
        return stripped if stripped else None

    @field_validator("permitted_outcomes")
    @classmethod
    def _deduplicate_outcomes(
        cls, value: tuple[VisualAssessmentOutcome, ...]
    ) -> tuple[VisualAssessmentOutcome, ...]:
        seen: list[VisualAssessmentOutcome] = []
        for item in value:
            if item not in seen:
                seen.append(item)
        if not seen:
            raise ValueError("permitted_outcomes must contain at least one outcome.")
        return tuple(seen)

    @model_validator(mode="after")
    def _enforce_verification_semantics(self) -> InspectionCriterion:
        if self.verification_method == VerificationMethod.VISUAL:
            if VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE in self.permitted_outcomes:
                raise ValueError(
                    "VISUAL criteria must permit visual assessment outcomes rather than "
                    "NOT_VISUALLY_VERIFIABLE."
                )
            if self.required_evidence_type not in (
                RequiredEvidenceKind.PHOTOGRAPH,
                RequiredEvidenceKind.CALIBRATED_GAUGE_PHOTO,
            ):
                raise ValueError(
                    "VISUAL criteria require PHOTOGRAPH or CALIBRATED_GAUGE_PHOTO evidence."
                )
        else:
            if self.permitted_outcomes != (VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,):
                raise ValueError(
                    "INSTRUMENT_OR_DOCUMENT and DETERMINISTIC criteria must only permit "
                    "NOT_VISUALLY_VERIFIABLE as a visual assessment outcome."
                )
        return self

    @property
    def is_visually_assessable(self) -> bool:
        """Return True only when this criterion may be submitted to an external vision provider."""
        return self.verification_method == VerificationMethod.VISUAL


class CriterionResolutionResult(BaseModel):
    """Explicit resolution outcome for a (activity_code, requirement_code) lookup."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    activity_code: str = Field(min_length=2, max_length=64)
    requirement_code: str = Field(min_length=2, max_length=64)
    status: CriterionResolutionStatus
    criteria: tuple[InspectionCriterion, ...] = ()
    visual_criteria: tuple[InspectionCriterion, ...] = ()
    non_visual_criteria: tuple[InspectionCriterion, ...] = ()
    recommended_fallback_outcome: Literal[
        VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
        VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,
    ] | None = None
    unsupported_reason: str | None = None

    @model_validator(mode="after")
    def _validate_consistency(self) -> CriterionResolutionResult:
        if self.status == CriterionResolutionStatus.SUPPORTED and not self.criteria:
            raise ValueError("SUPPORTED resolution must include at least one criterion.")
        if self.status == CriterionResolutionStatus.UNSUPPORTED_REQUIREMENT and (
            self.criteria or not self.unsupported_reason
        ):
            raise ValueError(
                "UNSUPPORTED_REQUIREMENT resolution must have empty criteria "
                "and an explicit reason."
            )
        return self


_BASELINE_CRITERIA: tuple[InspectionCriterion, ...] = (
    # --- ROAD_CUTTING (seeded in migration f9273ecd87a9) ---
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.TRENCH_MARKOUT.CORRIDOR_MARKINGS_VISIBLE",
        name="Visible Pre-Cut Corridor Markout",
        description=(
            "Painted or chalked trench alignment markings, utility clearance indicators, "
            "and baseline pavement edges are visible prior to cutting."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_MARKOUT",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Check for clear painted/chalked cut boundaries and intact baseline pavement edges "
            "along the corridor view."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_SHORING",
        name="Visible Excavation Barriers & Shoring Safety",
        description=(
            "Active pedestrian/traffic perimeter barriers, visible trench wall shoring or "
            "benching, and spoil-pile setback away from the trench edge are observable."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess whether safety barricades/fencing surround the excavation, trench walls "
            "show shoring or benching where needed, and excavated spoil is visibly set back."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.TRENCH_COMPLETION.SIDEWALLS_AND_SUBGRADE",
        name="Visible Trench Sidewalls & Cleared Subgrade",
        description=(
            "Excavated trench shows clean vertical sidewalls and a cleared subgrade floor "
            "ready for bedding placement."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_COMPLETION",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Inspect trench walls for visible collapse/sloughing and verify the trench floor "
            "appears cleared of loose rubble or standing water."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.TRENCH_COMPLETION.EXACT_DEPTH_MEASUREMENT",
        name="Exact Subsurface Trench Depth Compliance",
        description=(
            "Quantitative verification that excavated trench depth meets engineering "
            "design specifications."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_COMPLETION",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.FIELD_INSTRUMENT_RECORD,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        inspection_guidance=(
            "Exact numeric depth cannot be reliably attested by uncalibrated AI vision alone; "
            "requires physical depth gauge or survey verification by the Quality Inspector."
        ),
    ),
    # --- UNDERGROUND_CABLE_INSTALLATION (seeded in migration f9273ecd87a9) ---
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.BEDDING_COVERAGE",
        name="Visible Sand & Bedding Layer",
        description=(
            "Uniform sand or fine aggregate bedding layer is visibly placed across the "
            "trench floor without obvious sharp rocks or standing water."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="TRENCH_BEDDING",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Check that the open trench bottom has an even sand/aggregate bedding layer "
            "and no protruding sharp stones or pooled water."
        ),
    ),
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING.COMPACTION_DENSITY",
        name="Bedding Compaction Density Verification",
        description=(
            "Quantitative soil/bedding compaction density compliance prior to conduit lay."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="TRENCH_BEDDING",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.FIELD_INSTRUMENT_RECORD,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        inspection_guidance=(
            "Compaction percentage requires field density testing or inspector verification, "
            "not visual-only AI estimation."
        ),
    ),
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.ALIGNMENT_AND_COUPLERS",
        name="Visible Conduit Alignment & Couplers",
        description=(
            "Utility conduits, spacers, joint couplers, and seated cables are visibly "
            "aligned along the trench span prior to cover backfill."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="CONDUIT_PLACEMENT",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Inspect visible conduit runs for alignment, connected couplers, spacers, and "
            "absence of obvious kinks or crushed sections."
        ),
    ),
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_CONTINUITY",
        name="Visible Buried Warning Tape Layer",
        description=(
            "Continuous high-visibility underground utility warning tape is visibly "
            "installed above the protected conduit alignment."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="WARNING_TAPE_LAYER",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Confirm continuous high-visibility warning tape is visible over the backfill "
            "cover layer along the trench corridor."
        ),
    ),
    # --- ROAD_RESTORATION (seeded in d0cbec7f6c49 & enriched in f9273ecd87a9) ---
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY",
        name="Visible Pre-Restoration Surface & Boundary Prep",
        description=(
            "Prepared work-area boundary and curb/pavement tie-in edges are visibly clean "
            "and ready prior to paving or concrete restoration."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="BEFORE_RESTORATION",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Verify clean saw-cut tie-in edges and prepared base boundary before asphalt or "
            "concrete placement."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.BEFORE_RESTORATION.SUBBASE_COMPACTION",
        name="Pre-Restoration Subbase Compaction Verification",
        description=(
            "Quantitative backfill and subbase compaction specification compliance before paving."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="BEFORE_RESTORATION",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.FIELD_INSTRUMENT_RECORD,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        inspection_guidance=(
            "Subbase compaction density requires field instrument or test documentation."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_FINISH_AND_JOINTS",
        name="Visible Restored Surface Finish & Joint Sealing",
        description=(
            "Restored asphalt or concrete surface patch appears flush with adjacent roadway, "
            "with sealed perimeter joints and no obvious cracking, raveling, or voids."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess surface uniformity, flushness with surrounding pavement, sealed perimeter "
            "joints, and absence of visible surface defects."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_THICKNESS_CORE",
        name="Restored Pavement Thickness & Strength Compliance",
        description=(
            "Asphalt thickness or concrete compressive strength compliance "
            "across the restored span."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        verification_method=VerificationMethod.INSTRUMENT_OR_DOCUMENT,
        required_evidence_type=RequiredEvidenceKind.DOCUMENT_CERTIFICATE,
        permitted_outcomes=(VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,),
        inspection_guidance=(
            "Layer thickness and compressive strength require laboratory/core or mix tickets."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_REINSTATEMENT",
        name="Visible Corridor Reinstatement & Site Clearance",
        description=(
            "Full work-zone corridor appears swept clean of debris and temporary spoils, "
            "with restored roadway continuity and lane markings where applicable."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="FINAL_WIDE_VIEW",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Check wide-angle scene for cleared construction debris, reinstated roadway "
            "continuity, and restored surface markings."
        ),
    ),
)


class InspectionCriterionCatalog:
    """Data-driven registry mapping (activity_code, requirement_code) to criteria.

    Unknown or project-custom requirement codes are never silently converted into generic
    free-text AI prompts; they resolve explicitly as ``UNSUPPORTED_REQUIREMENT``.
    """

    def __init__(self, criteria: Iterable[InspectionCriterion] = _BASELINE_CRITERIA) -> None:
        grouped: dict[tuple[str, str], list[InspectionCriterion]] = defaultdict(list)
        seen_ids: set[str] = set()
        for criterion in criteria:
            if criterion.criterion_id in seen_ids:
                raise ValueError(f"Duplicate criterion_id in catalog: '{criterion.criterion_id}'.")
            seen_ids.add(criterion.criterion_id)
            grouped[(criterion.activity_code, criterion.requirement_code)].append(criterion)
        self._by_pair: dict[tuple[str, str], tuple[InspectionCriterion, ...]] = {
            pair: tuple(items) for pair, items in grouped.items()
        }

    def with_criteria(
        self, extra_criteria: Sequence[InspectionCriterion]
    ) -> InspectionCriterionCatalog:
        """Return a new extended catalog combining existing and project-specific criteria."""
        existing = [item for items in self._by_pair.values() for item in items]
        return InspectionCriterionCatalog([*existing, *extra_criteria])

    def list_all(self) -> tuple[InspectionCriterion, ...]:
        """Return all registered inspection criteria in deterministic insertion order."""
        return tuple(item for items in self._by_pair.values() for item in items)

    def resolve(
        self,
        *,
        activity_code: str,
        requirement_code: str,
    ) -> CriterionResolutionResult:
        """Resolve governed visual and non-visual criteria for an activity/requirement pair."""
        norm_act = activity_code.strip().upper()
        norm_req = requirement_code.strip().upper()
        if not _CODE_RE.match(norm_act) or not _CODE_RE.match(norm_req):
            raise ValueError(
                "activity_code and requirement_code must be valid uppercase alphanumeric codes."
            )

        criteria = self._by_pair.get((norm_act, norm_req), ())
        if not criteria:
            return CriterionResolutionResult(
                activity_code=norm_act,
                requirement_code=norm_req,
                status=CriterionResolutionStatus.UNSUPPORTED_REQUIREMENT,
                recommended_fallback_outcome=VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
                unsupported_reason=(
                    f"No governed AI inspection criteria are configured for activity "
                    f"'{norm_act}' and requirement '{norm_req}'."
                ),
            )

        visual = tuple(
            c for c in criteria if c.verification_method == VerificationMethod.VISUAL
        )
        non_visual = tuple(
            c for c in criteria if c.verification_method != VerificationMethod.VISUAL
        )
        fallback: Literal[
            VisualAssessmentOutcome.INSUFFICIENT_EVIDENCE,
            VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE,
        ] | None = (
            VisualAssessmentOutcome.NOT_VISUALLY_VERIFIABLE
            if not visual and non_visual
            else None
        )
        return CriterionResolutionResult(
            activity_code=norm_act,
            requirement_code=norm_req,
            status=CriterionResolutionStatus.SUPPORTED,
            criteria=criteria,
            visual_criteria=visual,
            non_visual_criteria=non_visual,
            recommended_fallback_outcome=fallback,
        )


DEFAULT_CRITERION_CATALOG = InspectionCriterionCatalog()
