"""Sanitized AI inspection context assembly and end-to-end evidence preparation."""
from __future__ import annotations

import re
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.ai.domain.criteria import (
    DEFAULT_CRITERION_CATALOG,
    CriterionResolutionStatus,
    InspectionCriterionCatalog,
)
from app.ai.domain.policy import DEFAULT_INSPECTION_POLICY_VERSION, evaluate_advisory_policy
from app.ai.infrastructure.errors import UnsupportedInspectionContextError
from app.ai.infrastructure.evidence_retriever import (
    PrivateEvidenceRetriever,
    VerifiedEvidenceBinary,
)
from app.ai.infrastructure.image_derivative import (
    PreparedEvidenceImage,
    prepare_ai_image_derivative,
)
from app.ai.providers.base import InspectionCriterionRequest
from app.core.config import Settings
from app.core.permissions import ProjectAuthContext
from app.repositories.evidence_repository import EvidenceRepository
from app.services.authorization_service import AuthorizationService
from app.storage.seaweedfs_s3 import EvidenceObjectStorage

_CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_]{1,63}$")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def _sanitize_clean_text(value: str | None, *, max_length: int) -> str | None:
    if value is None:
        return None
    cleaned = _CONTROL_CHARS_RE.sub(" ", value).strip()
    if not cleaned:
        return None
    return cleaned[:max_length] if len(cleaned) > max_length else cleaned


class SanitizedInspectionContext(BaseModel):
    """Minimum privacy-safe work-inspection context permitted for external AI evaluation.

    Strictly excludes GPS, user PII, contractor info, project/work-package/work-zone IDs,
    SeaweedFS object keys, presigned URLs, and authentication credentials.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    activity_code: str = Field(min_length=2, max_length=64)
    activity_name: str = Field(min_length=1, max_length=150)
    requirement_code: str = Field(min_length=2, max_length=64)
    requirement_label: str = Field(min_length=1, max_length=200)
    requirement_description: str | None = Field(default=None, max_length=1000)
    photo_guidance: str | None = Field(default=None, max_length=1000)
    visual_criteria: tuple[InspectionCriterionRequest, ...] = Field(min_length=1)
    excluded_non_visual_criterion_ids: tuple[str, ...] = ()
    policy_version: str = Field(
        default=DEFAULT_INSPECTION_POLICY_VERSION,
        min_length=1,
        max_length=64,
    )

    @field_validator("activity_code", "requirement_code")
    @classmethod
    def _validate_code(cls, value: str) -> str:
        normalized = value.strip().upper()
        if not _CODE_RE.match(normalized):
            raise ValueError("Invalid activity_code or requirement_code.")
        return normalized

    @field_validator("activity_name", "requirement_label", "policy_version")
    @classmethod
    def _clean_required_label(cls, value: str) -> str:
        cleaned = _sanitize_clean_text(value, max_length=200)
        if not cleaned:
            raise ValueError("Required sanitized text field must not be blank.")
        return cleaned

    @field_validator("requirement_description", "photo_guidance")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        return _sanitize_clean_text(value, max_length=1000)


class PreparedEvidenceBundle(BaseModel):
    """Combined sanitized inspection context and in-memory derivative image."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    context: SanitizedInspectionContext
    image: PreparedEvidenceImage


def assemble_sanitized_inspection_context(
    *,
    activity_code: str,
    activity_name: str,
    requirement_code: str,
    requirement_label: str,
    requirement_description: str | None = None,
    photo_guidance: str | None = None,
    policy_version: str = DEFAULT_INSPECTION_POLICY_VERSION,
    catalog: InspectionCriterionCatalog = DEFAULT_CRITERION_CATALOG,
) -> SanitizedInspectionContext:
    """Resolve governed VISUAL criteria and build minimum sanitized inspection context.

    Unknown/unsupported requirements and non-visual-only requirements fail closed with
    ``UnsupportedInspectionContextError`` rather than inventing ad-hoc AI prompts.
    """
    try:
        resolution = catalog.resolve(
            activity_code=activity_code,
            requirement_code=requirement_code,
        )
    except ValueError as exc:
        raise UnsupportedInspectionContextError(
            "Invalid activity or requirement code for AI inspection context."
        ) from exc

    if resolution.status == CriterionResolutionStatus.UNSUPPORTED_REQUIREMENT:
        raise UnsupportedInspectionContextError(
            resolution.unsupported_reason
            or "No governed AI inspection criteria exist for this requirement."
        )

    policy_decision = evaluate_advisory_policy(
        resolution.criteria,
        policy_version=policy_version,
    )
    if not policy_decision.submittable_visual_criteria:
        raise UnsupportedInspectionContextError(
            "Requirement has no visually verifiable criteria suitable for AI image inspection."
        )

    visual_requests = tuple(
        InspectionCriterionRequest.from_criterion(c)
        for c in policy_decision.submittable_visual_criteria
    )
    excluded_ids = tuple(c.criterion_id for c in policy_decision.excluded_non_visual_criteria)

    clean_act_name = _sanitize_clean_text(activity_name, max_length=150) or resolution.activity_code
    clean_req_label = (
        _sanitize_clean_text(requirement_label, max_length=200) or resolution.requirement_code
    )

    return SanitizedInspectionContext(
        activity_code=resolution.activity_code,
        activity_name=clean_act_name,
        requirement_code=resolution.requirement_code,
        requirement_label=clean_req_label,
        requirement_description=_sanitize_clean_text(requirement_description, max_length=1000),
        photo_guidance=_sanitize_clean_text(photo_guidance, max_length=1000),
        visual_criteria=visual_requests,
        excluded_non_visual_criterion_ids=excluded_ids,
        policy_version=policy_version,
    )


class EvidenceInspectionPreparer:
    """Coordinates private retrieval, fail-closed context assembly, and derivative prep."""

    def __init__(
        self,
        *,
        storage: EvidenceObjectStorage,
        evidence_repo: EvidenceRepository | None = None,
        authz_service: AuthorizationService | None = None,
        catalog: InspectionCriterionCatalog = DEFAULT_CRITERION_CATALOG,
    ) -> None:
        self._retriever = PrivateEvidenceRetriever(
            storage=storage,
            evidence_repo=evidence_repo,
            authz_service=authz_service,
        )
        self._catalog = catalog

    def prepare_for_inspection(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        settings: Settings,
    ) -> PreparedEvidenceBundle:
        """Retrieve, verify, assemble context, and build in-memory AI derivative."""
        verified: VerifiedEvidenceBinary = self._retriever.retrieve_verified_evidence(
            session,
            auth=auth,
            evidence_id=evidence_id,
        )
        context = assemble_sanitized_inspection_context(
            activity_code=verified.activity_code,
            activity_name=verified.activity_name,
            requirement_code=verified.requirement_code,
            requirement_label=verified.requirement_label,
            requirement_description=verified.requirement_description,
            photo_guidance=verified.photo_guidance,
            policy_version=settings.AI_POLICY_VERSION,
            catalog=self._catalog,
        )
        prepared_image = prepare_ai_image_derivative(
            raw_bytes=verified.raw_bytes,
            expected_content_type=verified.content_type,
            source_sha256=verified.verified_sha256,
            settings=settings,
        )
        return PreparedEvidenceBundle(context=context, image=prepared_image)
