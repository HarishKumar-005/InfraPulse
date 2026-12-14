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

DEFAULT_CRITERION_POLICY_VERSION = "2026-12-v2"
LEGACY_CRITERION_POLICY_VERSIONS: frozenset[str] = frozenset({"2026-12-v1", "2026-12-v2"})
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
    criterion_version: str = Field(default="2.0", min_length=1, max_length=32)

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
            "Painted or chalked trench alignment markings and pre-cut utility clearance "
            "indicators are visibly marked along the planned corridor before cutting."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_MARKOUT",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess only whether cut-boundary alignment markings are visible on the pavement "
            "before excavation. Return INSUFFICIENT_EVIDENCE if the pavement surface is occluded "
            "or cropped."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.BARRIERS_AND_CONES",
        name="Visible Perimeter Barriers & Cones",
        description=(
            "Temporary safety barricades, rigid fencing, or traffic cones visibly separate "
            "adjacent pedestrian walkways and live traffic lanes from the open excavation."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess ONLY visible perimeter barriers, fencing, or cones separating pedestrians and "
            "vehicles from the open cut. Do not assess trench shoring or spoil setback here. "
            "Return INSUFFICIENT_EVIDENCE if tight framing crops out the excavation perimeter."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.TRENCH_SHORING",
        name="Visible Trench Wall Shoring or Benching",
        description=(
            "Trench box shields, shoring panels with cross-struts, or stepped/benched side walls "
            "are visibly installed inside the open excavation."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess ONLY visible support inside the excavation walls (trench box, shoring "
            "panels, struts, or benching). Do not infer engineered load adequacy or certify "
            "safety compliance. Return INSUFFICIENT_EVIDENCE if trench walls are out of frame."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.SPOIL_SETBACK",
        name="Visible Excavated Spoil Edge Placement",
        description=(
            "Excavated soil or rubble spoil piles are visibly kept away from the immediate "
            "unsupported rim of the open trench."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Flag VISIBLE_ISSUE only when loose spoil visibly sits directly on or overhangs the "
            "trench lip. Do not estimate exact setback distance in meters without scale; return "
            "INSUFFICIENT_EVIDENCE if the trench rim is cropped out."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY.WARNING_SIGNAGE",
        name="Visible Excavation Hazard Signage or Caution Tape",
        description=(
            "High-visibility excavation warning signs, caution tape, or hazard boards are "
            "visibly displayed along the active work zone."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="ACTIVE_EXCAVATION_SAFETY",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess only whether hazard signs or caution tape are visible in the wider work-zone "
            "view. Return INSUFFICIENT_EVIDENCE on close-up frames that crop out work-zone edges."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_CUTTING.TRENCH_COMPLETION.SIDEWALLS_AND_SUBGRADE",
        name="Visible Trench Sidewalls & Cleared Subgrade",
        description=(
            "Excavated trench shows stable visible sidewalls without sloughing and a cleared "
            "subgrade floor free of loose rubble or pooled water."
        ),
        activity_code="ROAD_CUTTING",
        requirement_code="TRENCH_COMPLETION",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Inspect open trench walls and floor only. Return INSUFFICIENT_EVIDENCE if the trench "
            "bottom is hidden or backfilled."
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
        name="Visible Sand & Fine Bedding Layer",
        description=(
            "A continuous, uniform sand or fine granular bedding layer is visibly spread across "
            "the open trench floor without protruding rocks or pooled water."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="TRENCH_BEDDING",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Check that the open trench bottom displays an even fine bedding layer prior to "
            "conduit lay. If the trench is already backfilled or occluded, return "
            "INSUFFICIENT_EVIDENCE rather than VISIBLE_ISSUE."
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
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_ARRANGEMENT",
        name="Visible Conduit Alignment, Spacers & Couplers",
        description=(
            "Utility conduits, separation spacers, and joint couplers are visibly aligned and "
            "seated along the open trench span prior to cover backfill."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="CONDUIT_PLACEMENT",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess ONLY visible conduit alignment, spacing, and coupler seating inside an open "
            "trench. If conduits are concealed by backfill, return INSUFFICIENT_EVIDENCE."
        ),
    ),
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT.CONDUIT_PHYSICAL_CONDITION",
        name="Visible Conduit Structural Condition",
        description=(
            "Exposed conduits appear free of visible kinks, crushing, cracks, or wall breaches "
            "prior to backfilling."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="CONDUIT_PLACEMENT",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Inspect exposed pipe/conduit walls for obvious kinks, splits, or crushed sections. "
            "If conduits are concealed by backfill or out of frame, return INSUFFICIENT_EVIDENCE."
        ),
    ),
    InspectionCriterion(
        criterion_id="UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER.TAPE_VISIBILITY_AND_CONTINUITY",
        name="Visible Buried Warning Tape Layer",
        description=(
            "Continuous high-visibility underground utility warning tape is visibly positioned "
            "above or along the conduit alignment in an unobstructed open trench."
        ),
        activity_code="UNDERGROUND_CABLE_INSTALLATION",
        requirement_code="WARNING_TAPE_LAYER",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Distinguish three conditions strictly: (1) warning tape visibly laid along open "
            "conduits -> VISIBLY_SATISFIED; (2) open, unobstructed trench showing uncovered "
            "conduits with no warning tape -> VISIBLE_ISSUE; (3) trench already backfilled/closed "
            "so buried components are hidden -> INSUFFICIENT_EVIDENCE (never VISIBLE_ISSUE)."
        ),
    ),
    # --- ROAD_RESTORATION (seeded in d0cbec7f6c49 & enriched in f9273ecd87a9) ---
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.BEFORE_RESTORATION.PREPARED_BOUNDARY",
        name="Visible Pre-Restoration Saw-Cut & Tie-In Edges",
        description=(
            "Prepared work-area perimeter shows clean cut-back edges or curb tie-ins ready "
            "to receive wearing-course paving or concrete restoration."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="BEFORE_RESTORATION",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess visible boundary preparation only. If the perimeter is occluded or out of "
            "frame, return INSUFFICIENT_EVIDENCE."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.BEFORE_RESTORATION.CLEAN_BASE_SURFACE",
        name="Visible Pre-Restoration Base Readiness",
        description=(
            "Exposed restoration base or tack-coat area appears swept clear of loose mud, "
            "standing water, and construction debris prior to paving."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="BEFORE_RESTORATION",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Inspect visible base cleanliness and tack/aggregate readiness only; never infer "
            "compaction percentage or moisture content from a photograph."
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
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.SURFACE_COMPLETION",
        name="Visible Completed Surface Coverage",
        description=(
            "The full restored carriageway width or trench patch shows a continuous laid "
            "wearing course without unfinished lanes or exposed aggregate sub-base."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Check ONLY whether paving/restoration coverage appears finished across the "
            "work area (flag partial/half-paved lanes or exposed sub-base as VISIBLE_ISSUE). "
            "Return INSUFFICIENT_EVIDENCE if equipment, trees, or framing block the roadway."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.PAVEMENT_INTEGRITY",
        name="Visible Surface Absence of Potholes & Cracks",
        description=(
            "Restored asphalt or concrete wearing surface appears intact without visible "
            "potholes, missing pavement, alligator cracking, or severe raveling."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess ONLY visible surface defects (potholes, voids, cracking, raveling). "
            "Do not claim asphalt thickness, mix grade, or structural performance. Return "
            "INSUFFICIENT_EVIDENCE if the carriageway surface is occluded or distant."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.COMPLETED_SURFACE.JOINTS_AND_FLUSHNESS",
        name="Visible Edge Flushness & Joint Sealing",
        description=(
            "Visible restoration tie-in edges appear flush with surrounding pavement and free "
            "of unsealed gaps or abrupt drop-offs."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="COMPLETED_SURFACE",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess tie-in edges and joints only when clearly visible in frame. If joints are "
            "outside the close-up view or obstructed, return INSUFFICIENT_EVIDENCE."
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
        criterion_id="ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_SURFACE_CONTINUITY",
        name="Visible Wide-View Roadway Continuity & Markings",
        description=(
            "Wide-angle corridor view shows restored surface continuity and lane or edge "
            "markings where applicable."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="FINAL_WIDE_VIEW",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Assess wide-angle roadway continuity only; return INSUFFICIENT_EVIDENCE if "
            "foreground obstacles hide the corridor."
        ),
    ),
    InspectionCriterion(
        criterion_id="ROAD_RESTORATION.FINAL_WIDE_VIEW.CORRIDOR_EQUIPMENT_CLEARANCE",
        name="Visible Work-Zone Equipment & Debris Clearance",
        description=(
            "Restored corridor appears cleared of active paving machinery, spoil heaps, "
            "rubble, and temporary traffic barricades."
        ),
        activity_code="ROAD_RESTORATION",
        requirement_code="FINAL_WIDE_VIEW",
        verification_method=VerificationMethod.VISUAL,
        required_evidence_type=RequiredEvidenceKind.PHOTOGRAPH,
        permitted_outcomes=DEFAULT_VISUAL_PERMITTED_OUTCOMES,
        inspection_guidance=(
            "Flag VISIBLE_ISSUE when paving machinery, tools, or loose spoils still occupy "
            "the completed lane."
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
