"""Domain service for evidence checklists, private S3 storage, integrity, and inspection gating."""

from __future__ import annotations

import hashlib
import logging
import uuid
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Literal, cast

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.audit_sanitizer import sanitize_audit_details_for_read
from app.core.config import Settings
from app.core.permissions import ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.models.evidence import Evidence
from app.models.evidence_location import EvidenceLocation
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.project import Project
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.geofence_repository import GeofenceRepository, WorkZoneGeometryContext
from app.repositories.human_decision_repository import HumanDecisionRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.capture import Assessment, Envelope, Policy
from app.schemas.evidence import (
    EvidenceCaptureMethod,
    EvidenceChecklistItemRead,
    EvidenceCycleItemRead,
    EvidenceGeofenceCheckRead,
    EvidenceItemRead,
    EvidenceItemStatus,
    EvidenceLocationRead,
    EvidenceMediaType,
    EvidenceSubmissionCycleRead,
    EvidenceSubmissionStatus,
    EvidenceUploadResponse,
    InspectionTimelineEntryRead,
    InspectionTimelineRecordKind,
    LocationProvenance,
    LocationStatus,
    ReopenForReworkRequest,
    WorkPackageEvidenceChecklistResponse,
    WorkPackageInspectionSubmissionResponse,
    WorkPackageInspectionTimelineResponse,
    WorkPackageReopenResponse,
    WorkPackageSubmissionHistoryResponse,
)
from app.schemas.inspection import HumanDecisionOutcome, HumanDecisionRead
from app.schemas.work_package import WorkPackageStatus
from app.services.authorization_service import AuthorizationService
from app.services.capture_checks import assess
from app.services.capture_service import Capture
from app.services.evidence_location_validator import parse_and_validate_location_metadata
from app.services.geofence_service import GeofenceService
from app.services.zone_resolver_service import coerce_zone_mode
from app.storage.image_processor import (
    ImageValidationError,
    build_evidence_object_key,
    validate_and_normalize_image,
)
from app.storage.s3_compatible_storage import (
    EvidenceObjectStorage,
    StorageAuthError,
    StorageBucketMissingError,
    StorageError,
    StorageObjectNotFoundError,
    StorageQuotaExceededError,
    StorageThrottledError,
    StorageUnavailableError,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedChecklistSpec:
    """Normalized requirement entry resolved from live config or locked submission snapshot."""

    requirement_id: uuid.UUID
    code: str
    label: str
    description: str | None
    photo_guidance: str | None
    scope: Literal["GLOBAL", "PROJECT"]
    overrides_global: bool
    is_required: bool
    display_order: int

    def to_snapshot_dict(self) -> dict[str, Any]:
        return {
            "requirement_id": str(self.requirement_id),
            "code": self.code,
            "label": self.label,
            "description": self.description,
            "photo_guidance": self.photo_guidance,
            "scope": self.scope,
            "overrides_global": self.overrides_global,
            "is_required": self.is_required,
            "display_order": self.display_order,
        }


def resolve_submission_checklist_specs(
    session: Session,
    *,
    evidence_repo: EvidenceRepository,
    wp: WorkPackage,
    submission: EvidenceSubmission | None,
) -> tuple[list[ResolvedChecklistSpec], bool]:
    """Return frozen checklist snapshot for submitted cycles or live project config otherwise."""
    if (
        submission is not None
        and submission.status in {"SUBMITTED", "SUPERSEDED"}
        and submission.checklist_snapshot_json is not None
    ):
        specs: list[ResolvedChecklistSpec] = []
        for raw in submission.checklist_snapshot_json:
            specs.append(
                ResolvedChecklistSpec(
                    requirement_id=uuid.UUID(str(raw["requirement_id"])),
                    code=str(raw["code"]),
                    label=str(raw["label"]),
                    description=(
                        str(raw["description"]) if raw.get("description") is not None else None
                    ),
                    photo_guidance=(
                        str(raw["photo_guidance"])
                        if raw.get("photo_guidance") is not None
                        else None
                    ),
                    scope=cast(
                        Literal["GLOBAL", "PROJECT"],
                        "PROJECT" if raw.get("scope") == "PROJECT" else "GLOBAL",
                    ),
                    overrides_global=bool(raw.get("overrides_global", False)),
                    is_required=bool(raw.get("is_required", True)),
                    display_order=int(raw.get("display_order", 1)),
                )
            )
        specs.sort(key=lambda item: (item.display_order, item.code, str(item.requirement_id)))
        return specs, True

    pairs = evidence_repo.resolve_effective_requirements(
        session,
        project_id=wp.project_id,
        activity_type_id=wp.activity_type_id,
    )
    specs = [
        ResolvedChecklistSpec(
            requirement_id=req.id,
            code=req.code,
            label=req.label,
            description=req.description,
            photo_guidance=req.photo_guidance,
            scope="GLOBAL" if req.project_id is None else "PROJECT",
            overrides_global=overrides_global,
            is_required=req.is_required,
            display_order=req.display_order,
        )
        for req, overrides_global in pairs
    ]
    return specs, False


class EvidenceService:
    """Orchestrates checklists, validated S3 storage, SHA-256 checks, and inspection gating."""

    def __init__(
        self,
        *,
        storage: EvidenceObjectStorage,
        evidence_repo: EvidenceRepository | None = None,
        decision_repo: HumanDecisionRepository | None = None,
        work_package_repo: WorkPackageRepository | None = None,
        project_repo: ProjectRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
        geofence_repo: GeofenceRepository | None = None,
        geofence_service: GeofenceService | None = None,
    ) -> None:
        self._storage = storage
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._decision_repo = decision_repo or HumanDecisionRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()
        self._geofence_repo = geofence_repo or GeofenceRepository()
        self._geofence_service = geofence_service or GeofenceService(
            geofence_repo=self._geofence_repo,
            project_repo=self._project_repo,
            audit_repo=self._audit_repo,
            authz_service=self._authz_service,
        )

    @staticmethod
    def _coerce_wp_status(raw: str) -> WorkPackageStatus:
        return cast(WorkPackageStatus, raw)

    @staticmethod
    def _coerce_sub_status(raw: str) -> EvidenceSubmissionStatus:
        return cast(EvidenceSubmissionStatus, raw)

    @staticmethod
    def _coerce_ev_status(raw: str) -> EvidenceItemStatus:
        return cast(EvidenceItemStatus, raw)

    @staticmethod
    def _coerce_media_type(raw: str) -> EvidenceMediaType:
        return cast(EvidenceMediaType, raw)

    @classmethod
    def to_evidence_location_dto(cls, loc: EvidenceLocation | None) -> EvidenceLocationRead | None:
        if loc is None:
            return None
        return EvidenceLocationRead(
            id=loc.id,
            evidence_id=loc.evidence_id,
            latitude=loc.latitude,
            longitude=loc.longitude,
            accuracy_m=loc.accuracy_m,
            location_acquired_at=loc.location_acquired_at,
            photo_captured_at=loc.photo_captured_at,
            capture_method=cast(EvidenceCaptureMethod, loc.capture_method),
            location_provenance=cast(LocationProvenance, loc.location_provenance),
            location_status=cast(LocationStatus, loc.location_status),
            timestamp_delta_ms=loc.timestamp_delta_ms,
            status_detail=loc.status_detail,
            created_at=loc.created_at,
        )

    @classmethod
    def to_geofence_dto(
        cls,
        ev: Evidence,
        *,
        current_zone_context: WorkZoneGeometryContext | None = None,
    ) -> EvidenceGeofenceCheckRead | None:
        checks = getattr(ev, "geofence_checks", None) or []
        if not checks:
            return None
        latest = max(checks, key=lambda c: (c.evaluation_sequence, c.evaluated_at))
        return GeofenceService.to_geofence_dto(latest, current_zone_context=current_zone_context)

    @classmethod
    def to_evidence_dto(
        cls,
        ev: Evidence,
        *,
        current_zone_context: WorkZoneGeometryContext | None = None,
    ) -> EvidenceItemRead:
        return EvidenceItemRead(
            id=ev.id,
            submission_id=ev.submission_id,
            work_package_id=ev.work_package_id,
            requirement_id=ev.requirement_id,
            capture=Assessment.model_validate(ev.capture.assessment) if ev.capture else None,
            object_key=ev.object_key,
            original_filename=ev.original_filename,
            content_type=cls._coerce_media_type(ev.content_type),
            size_bytes=ev.size_bytes,
            sha256=ev.sha256,
            width=ev.width,
            height=ev.height,
            uploaded_by=ev.uploaded_by,
            uploaded_at=ev.uploaded_at,
            status=cls._coerce_ev_status(ev.status),
            location=cls.to_evidence_location_dto(ev.location),
            geofence=cls.to_geofence_dto(ev, current_zone_context=current_zone_context),
        )

    def _require_writable_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id, for_share=True)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; evidence submissions cannot change.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_active_field_engineer(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
    ) -> None:
        if auth.role_code != RoleCode.FIELD_ENGINEER or auth.contractor_id is None:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Only an active assigned FIELD_ENGINEER may upload or submit evidence.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        contractor = self._contractor_repo.get_by_id(session, auth.contractor_id)
        if contractor is None or contractor.status != "ACTIVE":
            raise AppError(
                code="CONTRACTOR_INACTIVE",
                message="Assigned contractor organisation is inactive.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        assoc = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=auth.project_id,
            contractor_id=auth.contractor_id,
        )
        if assoc is None or not assoc.is_active:
            raise AppError(
                code="CONTRACTOR_ASSOCIATION_INACTIVE",
                message="Contractor association with this project is not active.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def _authorize_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        for_update: bool = False,
    ) -> WorkPackage:
        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
            for_update=for_update,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        return wp

    def _resolve_active_submission(
        self,
        session: Session,
        *,
        wp: WorkPackage,
    ) -> EvidenceSubmission | None:
        if wp.status in {"UNDER_INSPECTION", "REWORK_REQUIRED", "ACCEPTED"}:
            return self._evidence_repo.get_latest_submission_for_work_package(
                session,
                work_package_id=wp.id,
                statuses=("SUBMITTED",),
            )
        return self._evidence_repo.get_draft_submission_for_work_package(
            session,
            work_package_id=wp.id,
            for_update=False,
        )

    def _build_checklist_response(
        self,
        session: Session,
        *,
        wp: WorkPackage,
        submission: EvidenceSubmission | None,
        policy: Policy | None = None,
    ) -> WorkPackageEvidenceChecklistResponse:
        specs, is_snapshot = resolve_submission_checklist_specs(
            session,
            evidence_repo=self._evidence_repo,
            wp=wp,
            submission=submission,
        )
        stored_items: list[Evidence] = (
            self._evidence_repo.list_stored_evidence_for_submission(
                session,
                work_package_id=wp.id,
                submission_id=submission.id,
            )
            if submission is not None
            else []
        )

        current_zone_context = self._geofence_repo.get_zone_geometry_context(
            session,
            work_zone_id=wp.effective_zone_id,
            project_id=wp.project_id,
            zone_mode=coerce_zone_mode(wp.assigned_zone_mode),
        )
        grouped: dict[uuid.UUID, list[EvidenceItemRead]] = defaultdict(list)
        for ev in stored_items:
            if ev.work_package_id == wp.id and ev.status == "STORED":
                grouped[ev.requirement_id].append(
                    self.to_evidence_dto(ev, current_zone_context=current_zone_context)
                )

        # Preserve uploaded items even if a pre-snapshot requirement was later deactivated.
        spec_ids = {spec.requirement_id for spec in specs}
        for ev in stored_items:
            if (
                ev.work_package_id == wp.id
                and ev.status == "STORED"
                and ev.requirement_id not in spec_ids
            ):
                ev_req = ev.requirement
                if ev_req is not None:
                    specs.append(
                        ResolvedChecklistSpec(
                            requirement_id=ev_req.id,
                            code=ev_req.code,
                            label=ev_req.label,
                            description=ev_req.description,
                            photo_guidance=ev_req.photo_guidance,
                            scope="GLOBAL" if ev_req.project_id is None else "PROJECT",
                            overrides_global=False,
                            is_required=ev_req.is_required,
                            display_order=ev_req.display_order,
                        )
                    )
                    spec_ids.add(ev_req.id)

        eligible = None
        if (
            policy
            and policy.active(wp.project_id)
            and policy.session_required
            and submission
            and submission.status == "DRAFT"
        ):
            eligible = {
                ev.id
                for ev in stored_items
                if ev.capture and ev.capture.policy == policy.model_dump()
            }
        checklist_items: list[EvidenceChecklistItemRead] = []
        mandatory_total = 0
        mandatory_satisfied = 0
        missing_requirement_ids: list[uuid.UUID] = []

        for spec in specs:
            ev_list = grouped.get(spec.requirement_id, [])
            satisfied = any(eligible is None or item.id in eligible for item in ev_list)
            if spec.is_required:
                mandatory_total += 1
                if satisfied:
                    mandatory_satisfied += 1
                else:
                    missing_requirement_ids.append(spec.requirement_id)
            checklist_items.append(
                EvidenceChecklistItemRead(
                    requirement_id=spec.requirement_id,
                    code=spec.code,
                    label=spec.label,
                    description=spec.description,
                    photo_guidance=spec.photo_guidance,
                    scope=spec.scope,
                    overrides_global=spec.overrides_global,
                    is_required=spec.is_required,
                    display_order=spec.display_order,
                    evidence_count=len(ev_list),
                    is_satisfied=satisfied,
                    evidence_items=ev_list,
                )
            )

        is_configured = mandatory_total > 0
        completeness_percent = (
            int(round((mandatory_satisfied / mandatory_total) * 100)) if mandatory_total > 0 else 0
        )
        is_complete = is_configured and mandatory_satisfied == mandatory_total

        return WorkPackageEvidenceChecklistResponse(
            work_package_id=wp.id,
            project_id=wp.project_id,
            work_package_status=self._coerce_wp_status(wp.status),
            activity_type_id=wp.activity_type_id,
            activity_code=wp.activity_type.code,
            activity_name=wp.activity_type.name,
            active_submission_id=submission.id if submission else None,
            active_submission_number=submission.submission_number if submission else None,
            active_submission_status=(
                self._coerce_sub_status(submission.status) if submission else None
            ),
            supersedes_submission_id=submission.supersedes_submission_id if submission else None,
            is_snapshot=is_snapshot,
            is_checklist_configured=is_configured,
            mandatory_total=mandatory_total,
            mandatory_satisfied=mandatory_satisfied,
            completeness_percent=completeness_percent,
            is_complete=is_complete,
            missing_requirement_ids=missing_requirement_ids,
            items=checklist_items,
        )

    def _require_applicable_requirement(
        self,
        session: Session,
        *,
        requirement_id: uuid.UUID,
        project_id: uuid.UUID,
        activity_type_id: uuid.UUID,
    ) -> EvidenceRequirement:
        req = self._evidence_repo.get_requirement_by_id(
            session,
            requirement_id=requirement_id,
        )
        if (
            req is None
            or not req.is_active
            or req.activity_type_id != activity_type_id
            or (req.project_id is not None and req.project_id != project_id)
        ):
            raise AppError(
                code="EVIDENCE_REQUIREMENT_NOT_APPLICABLE",
                message=(
                    "Specified evidence requirement is missing, inactive, or not applicable "
                    "to this work package activity."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        if req.project_id is None:
            proj_override = self._evidence_repo.get_requirement_by_code_in_scope(
                session,
                project_id=project_id,
                activity_type_id=activity_type_id,
                code=req.code,
            )
            if proj_override is not None:
                raise AppError(
                    code="EVIDENCE_REQUIREMENT_NOT_APPLICABLE",
                    message=(
                        f"Global requirement '{req.code}' has been overridden or deactivated "
                        "by this project's checklist."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
        return req

    def get_checklist(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        policy: Policy | None = None,
    ) -> WorkPackageEvidenceChecklistResponse:
        """Read applicable requirements and persisted completion state without mutating data."""
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
        )
        sub = self._resolve_active_submission(session, wp=wp)
        return self._build_checklist_response(session, wp=wp, submission=sub, policy=policy)

    def check_capture_access(
        self, db: Session, auth: ProjectAuthContext, wp_id: uuid.UUID
    ) -> WorkPackage:
        self._require_active_field_engineer(db, auth=auth)
        return self._authorize_work_package(db, auth=auth, work_package_id=wp_id)

    def capture_scope(
        self, db: Session, auth: ProjectAuthContext, wp_id: uuid.UUID, requirement: uuid.UUID
    ) -> WorkPackage:
        self._require_writable_project(db, auth.project_id)
        wp = self.check_capture_access(db, auth, wp_id)
        if wp.status != "EVIDENCE_PENDING":
            raise AppError(
                code="INVALID_WORK_PACKAGE_STATE",
                message="Evidence must be pending.",
                status_code=409,
            )
        self._require_applicable_requirement(
            db,
            requirement_id=requirement,
            project_id=wp.project_id,
            activity_type_id=wp.activity_type_id,
        )
        return wp

    def upload_evidence(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        requirement_id: uuid.UUID,
        raw_bytes: bytes,
        declared_content_type: str | None,
        raw_filename: str | None,
        settings: Settings,
        raw_location_metadata: str | None = None,
        request_id: str | None = None,
        capture: tuple[Capture, Envelope] | None = None,
    ) -> EvidenceUploadResponse:
        """Validate, normalize, hash, store to private SeaweedFS, and record metadata atomically."""
        # Pre-flight validation before CPU-bound image decoding (no advisory write lock held yet)
        self._require_writable_project(session, auth.project_id)
        self._require_active_field_engineer(session, auth=auth)
        preflight_wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
            for_update=False,
        )
        if preflight_wp.status != "EVIDENCE_PENDING":
            raise AppError(
                code="INVALID_WORK_PACKAGE_STATE",
                message=(
                    f"Cannot upload evidence for '{preflight_wp.title}' while status is "
                    f"'{preflight_wp.status}'; expected 'EVIDENCE_PENDING'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        self._require_applicable_requirement(
            session,
            requirement_id=requirement_id,
            project_id=preflight_wp.project_id,
            activity_type_id=preflight_wp.activity_type_id,
        )
        validated_location = parse_and_validate_location_metadata(
            raw_location_metadata,
            server_now=utc_now(),
        )

        if capture:
            session.rollback()  # End the read-only preflight before image processing.

        # Decode, verify magic bytes/dimensions/MIME, EXIF-transpose, strip metadata, SHA-256 hash
        try:
            normalized = validate_and_normalize_image(
                raw_bytes=raw_bytes,
                declared_content_type=declared_content_type,
                raw_filename=raw_filename,
                settings=settings,
            )
        except ImageValidationError as exc:
            raise AppError(
                code=exc.code,
                message=exc.message,
                status_code=exc.status_code,
            ) from exc

        # Canonical lock acquisition before S3 write and transactional PostgreSQL insert
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_RESERVATION,
            project_id=auth.project_id,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        self._require_active_field_engineer(session, auth=auth)
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
            for_update=True,
        )
        wp_id = wp.id
        wp_title = wp.title
        wp_status = wp.status
        wp_activity_id = wp.activity_type_id
        if wp_status != "EVIDENCE_PENDING":
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_STATE",
                message=(
                    f"Cannot upload evidence for '{wp_title}' while status is "
                    f"'{wp_status}'; expected 'EVIDENCE_PENDING'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        req = self._require_applicable_requirement(
            session,
            requirement_id=requirement_id,
            project_id=wp.project_id,
            activity_type_id=wp_activity_id,
        )
        req_id = req.id
        req_code = req.code
        if capture:
            flow, envelope = capture
            row = flow.recheck(envelope, wp)
            result = assess(session, row, envelope, flow.policy)
            row.assessment = result.model_dump()
            if result.assurance == "REJECTED":
                flow.reject(row, result.reasons[0])

        now = utc_now()
        submission = self._evidence_repo.get_draft_submission_for_work_package(
            session,
            work_package_id=wp_id,
            for_update=True,
        )
        if submission is None:
            submission = self._evidence_repo.create_draft_submission(
                session,
                work_package_id=wp_id,
                actor_user_id=auth.user_id,
                now=now,
            )

        evidence_id = uuid.uuid4()
        object_key = build_evidence_object_key(
            project_id=auth.project_id,
            work_package_id=wp_id,
            submission_id=submission.id,
            evidence_id=evidence_id,
            extension=normalized.extension,
        )

        # Write binary bytes to private SeaweedFS bucket BEFORE committing DB metadata
        try:
            self._storage.put_object(
                object_key=object_key,
                data=normalized.data,
                content_type=normalized.content_type,
            )
        except StorageBucketMissingError as exc:
            session.rollback()
            raise AppError(
                code="EVIDENCE_BUCKET_MISSING",
                message="Private evidence storage bucket is not provisioned.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageQuotaExceededError as exc:
            session.rollback()
            raise AppError(
                code="STORAGE_QUOTA_EXCEEDED",
                message=(
                    "Private evidence storage quota has been exceeded. "
                    "Your local draft is preserved; please retry after quota reset or upgrade."
                ),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageThrottledError as exc:
            session.rollback()
            raise AppError(
                code="STORAGE_THROTTLED",
                message=(
                    "Evidence object storage is temporarily throttled. "
                    "Your local draft is preserved; please retry shortly."
                ),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageAuthError as exc:
            session.rollback()
            raise AppError(
                code="STORAGE_AUTH_FAILED",
                message="Private evidence storage credentials are invalid or expired.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageUnavailableError as exc:
            session.rollback()
            raise AppError(
                code="STORAGE_UNAVAILABLE",
                message="Evidence object storage service is currently unavailable.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageError as exc:
            session.rollback()
            raise AppError(
                code="EVIDENCE_STORAGE_ERROR",
                message="Failed to persist normalized evidence image in private storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        try:
            evidence = self._evidence_repo.create_evidence(
                session,
                evidence_id=evidence_id,
                submission_id=submission.id,
                work_package_id=wp_id,
                requirement_id=req_id,
                object_key=object_key,
                original_filename=normalized.sanitized_filename,
                content_type=normalized.content_type,
                size_bytes=normalized.size_bytes,
                sha256=normalized.sha256,
                width=normalized.width,
                height=normalized.height,
                uploaded_by=auth.user_id,
                uploaded_at=now,
            )
            if capture:
                row.evidence_id = evidence_id
                row.decided_at = utc_now()
                row.status = "REVIEW_REQUIRED" if result.review_required else "VERIFIED"
                flow.audit(row)
            if validated_location is not None:
                self._evidence_repo.create_evidence_location(
                    session,
                    evidence_id=evidence.id,
                    latitude=validated_location.latitude,
                    longitude=validated_location.longitude,
                    accuracy_m=validated_location.accuracy_m,
                    location_acquired_at=validated_location.location_acquired_at,
                    photo_captured_at=validated_location.photo_captured_at,
                    capture_method=validated_location.capture_method,
                    location_provenance=validated_location.location_provenance,
                    location_status=validated_location.location_status,
                    timestamp_delta_ms=validated_location.timestamp_delta_ms,
                    status_detail=validated_location.status_detail,
                )
            audit_details: dict[str, Any] = {
                "evidence_id": str(evidence_id),
                "submission_id": str(submission.id),
                "work_package_id": str(wp_id),
                "requirement_id": str(req_id),
                "requirement_code": req_code,
                "original_filename": normalized.sanitized_filename,
                "content_type": normalized.content_type,
                "size_bytes": normalized.size_bytes,
                "sha256": normalized.sha256,
                "width": normalized.width,
                "height": normalized.height,
                "uploaded_at": now.isoformat(),
                "has_location_metadata": validated_location is not None,
            }
            if validated_location is not None:
                audit_details.update(
                    {
                        "capture_method": validated_location.capture_method,
                        "location_provenance": validated_location.location_provenance,
                        "location_status": validated_location.location_status,
                        "has_coordinates": (
                            validated_location.latitude is not None
                            and validated_location.longitude is not None
                        ),
                    }
                )
            self._audit_repo.create_event(
                session,
                project_id=auth.project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="EVIDENCE_UPLOADED",
                entity_type="evidence",
                entity_id=str(evidence_id),
                request_id=request_id,
                details=audit_details,
            )
            session.commit()
        except Exception as db_exc:
            session.rollback()
            try:
                self._storage.delete_object(object_key=object_key)
            except Exception as cleanup_exc:  # noqa: BLE001
                logger.error(
                    "Orphaned SeaweedFS object cleanup failed after DB failure: "
                    "object_key=%s evidence_id=%s error_type=%s",
                    object_key,
                    evidence_id,
                    type(cleanup_exc).__name__,
                )
            if isinstance(db_exc, AppError):
                raise
            raise AppError(
                code="EVIDENCE_PERSISTENCE_FAILED",
                message=(
                    "Failed to persist evidence metadata; storage object upload was rolled back."
                ),
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            ) from db_exc

        # Run advisory PostGIS geofence evaluation in an isolated transaction so a
        # geofence evaluation failure can never corrupt or roll back the stored evidence.
        reloaded_ev = self._evidence_repo.get_evidence_with_telemetry(
            session,
            evidence_id=evidence_id,
        )
        reloaded_wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=wp_id,
            project_id=auth.project_id,
        )
        if reloaded_ev is not None and reloaded_wp is not None:
            self._geofence_service.evaluate_for_evidence(
                session,
                evidence=reloaded_ev,
                wp=reloaded_wp,
                auth=auth,
                settings=settings,
                trigger_source="UPLOAD",
                request_id=request_id,
            )

        final_ev = self._evidence_repo.get_evidence_with_telemetry(
            session,
            evidence_id=evidence_id,
        )
        final_wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=wp_id,
            project_id=auth.project_id,
        )
        final_sub = self._evidence_repo.get_submission_by_id(
            session,
            submission_id=submission.id,
            work_package_id=wp_id,
        )
        zone_ctx = (
            self._geofence_repo.get_zone_geometry_context(
                session,
                work_zone_id=final_wp.effective_zone_id,
                project_id=final_wp.project_id,
                zone_mode=coerce_zone_mode(final_wp.assigned_zone_mode),
            )
            if final_wp is not None
            else None
        )
        evidence_dto = self.to_evidence_dto(
            final_ev if final_ev is not None else evidence,
            current_zone_context=zone_ctx,
        )
        checklist = self._build_checklist_response(
            session,
            wp=final_wp if final_wp is not None else wp,
            submission=final_sub if final_sub is not None else submission,
            policy=settings.FIELD_CAPTURE,
        )
        return EvidenceUploadResponse(evidence=evidence_dto, checklist=checklist)

    def download_evidence_content(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
    ) -> tuple[bytes, str, str, str]:
        """Authorise project/contractor/engineer scope, fetch from SeaweedFS, verify SHA-256."""
        ev = self._evidence_repo.get_evidence_in_project(
            session,
            evidence_id=evidence_id,
            project_id=auth.project_id,
        )
        if ev is None:
            raise AppError(
                code="EVIDENCE_NOT_FOUND",
                message="Evidence record was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=ev.work_package.project_id,
            resource_contractor_id=ev.work_package.contractor_id,
            resource_assigned_engineer_id=ev.work_package.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        if ev.status == "REJECTED":
            raise AppError(
                code="EVIDENCE_NOT_AVAILABLE",
                message="Rejected evidence object cannot be served.",
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            raw_bytes = self._storage.get_object(object_key=ev.object_key)
        except (StorageObjectNotFoundError, StorageBucketMissingError) as exc:
            raise AppError(
                code="EVIDENCE_OBJECT_MISSING",
                message="Stored evidence binary was not found in private storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc
        except StorageQuotaExceededError as exc:
            raise AppError(
                code="STORAGE_QUOTA_EXCEEDED",
                message="Private evidence storage quota has been exceeded.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageThrottledError as exc:
            raise AppError(
                code="STORAGE_THROTTLED",
                message="Evidence object storage is temporarily throttled; please retry shortly.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageAuthError as exc:
            raise AppError(
                code="STORAGE_AUTH_FAILED",
                message="Private evidence storage credentials are invalid or expired.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageUnavailableError as exc:
            raise AppError(
                code="STORAGE_UNAVAILABLE",
                message="Evidence object storage service is currently unavailable.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            ) from exc
        except StorageError as exc:
            raise AppError(
                code="EVIDENCE_STORAGE_ERROR",
                message="Failed to retrieve evidence binary from private storage.",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc

        actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        if actual_sha256 != ev.sha256 or len(raw_bytes) != ev.size_bytes:
            logger.error(
                "Evidence integrity verification failed: evidence_id=%s object_key=%s",
                ev.id,
                ev.object_key,
            )
            raise AppError(
                code="EVIDENCE_CHECKSUM_MISMATCH",
                message="Stored evidence object failed SHA-256 integrity verification.",
                status_code=status.HTTP_409_CONFLICT,
            )

        return raw_bytes, ev.content_type, ev.original_filename, ev.sha256

    def submit_for_inspection(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        request_id: str | None = None,
        policy: Policy | None = None,
    ) -> WorkPackageInspectionSubmissionResponse:
        """Verify mandatory checklist and S3 integrity, then move to UNDER_INSPECTION."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_RESERVATION,
            project_id=auth.project_id,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        self._require_active_field_engineer(session, auth=auth)
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
            for_update=True,
        )

        wp_id = wp.id
        wp_title = wp.title
        current_status = wp.status
        transitioned_at = wp.updated_at

        if current_status == "UNDER_INSPECTION":
            latest_sub = self._evidence_repo.get_latest_submission_for_work_package(
                session,
                work_package_id=wp_id,
                statuses=("SUBMITTED",),
            )
            checklist = self._build_checklist_response(session, wp=wp, submission=latest_sub)
            sub_id = latest_sub.id if latest_sub else None
            sub_num = latest_sub.submission_number if latest_sub else None
            session.rollback()
            return WorkPackageInspectionSubmissionResponse(
                work_package_id=wp_id,
                previous_status="UNDER_INSPECTION",
                status="UNDER_INSPECTION",
                transitioned_at=transitioned_at,
                mutation_status="UNCHANGED",
                submission_id=sub_id,
                submission_number=sub_num,
                completeness_percent=checklist.completeness_percent,
            )

        if current_status != "EVIDENCE_PENDING":
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot submit work package '{wp_title}' for inspection from "
                    f"'{current_status}' state; expected 'EVIDENCE_PENDING'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        effective_pairs = self._evidence_repo.resolve_effective_requirements(
            session,
            project_id=wp.project_id,
            activity_type_id=wp.activity_type_id,
        )
        reqs = [req for req, _ in effective_pairs]
        mandatory_reqs = [req for req in reqs if req.is_required]
        if not mandatory_reqs:
            activity_code = wp.activity_type.code
            session.rollback()
            raise AppError(
                code="CHECKLIST_NOT_CONFIGURED",
                message=(
                    f"No active mandatory evidence requirements are configured for activity "
                    f"'{activity_code}'; work package cannot enter inspection."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        draft_sub = self._evidence_repo.get_draft_submission_for_work_package(
            session,
            work_package_id=wp_id,
            for_update=True,
        )
        stored_items: list[Evidence] = (
            self._evidence_repo.list_stored_evidence_for_submission(
                session,
                work_package_id=wp_id,
                submission_id=draft_sub.id,
            )
            if draft_sub is not None
            else []
        )

        items_by_req: dict[uuid.UUID, list[Evidence]] = defaultdict(list)
        for ev in stored_items:
            if ev.work_package_id == wp_id and ev.status == "STORED":
                if (
                    policy
                    and policy.active(auth.project_id)
                    and policy.session_required
                    and (not ev.capture or ev.capture.policy != policy.model_dump())
                ):
                    continue
                items_by_req[ev.requirement_id].append(ev)

        missing_reqs = [req for req in mandatory_reqs if not items_by_req.get(req.id)]
        if missing_reqs:
            missing_details = [
                {
                    "code": "MISSING_MANDATORY_EVIDENCE",
                    "message": f"{req.code}: {req.label}",
                    "requirement_id": str(req.id),
                    "requirement_code": req.code,
                    "label": req.label,
                }
                for req in missing_reqs
            ]
            session.rollback()
            raise AppError(
                code="EVIDENCE_CHECKLIST_INCOMPLETE",
                message=(
                    f"Work package '{wp_title}' cannot be submitted for inspection: "
                    f"{len(missing_reqs)} mandatory evidence requirement(s) missing."
                ),
                status_code=status.HTTP_409_CONFLICT,
                details=missing_details,
            )

        assert draft_sub is not None
        req_by_id = {req.id: req for req in reqs}

        # Verify every STORED evidence object in the submission (mandatory + optional)
        # exists in private storage and passes SHA-256 verification.
        mandatory_evidence_ids: list[str] = []
        mandatory_req_ids = {req.id for req in mandatory_reqs}
        for ev in stored_items:
            if ev.work_package_id != wp_id or ev.status != "STORED":
                continue
            req = req_by_id.get(ev.requirement_id)
            req_code = req.code if req is not None else str(ev.requirement_id)
            try:
                stored_bytes = self._storage.get_object(object_key=ev.object_key)
            except (StorageObjectNotFoundError, StorageBucketMissingError) as exc:
                ev_id_str = str(ev.id)
                session.rollback()
                raise AppError(
                    code="EVIDENCE_OBJECT_MISSING",
                    message=(
                        f"Stored evidence binary '{ev.original_filename}' is missing from "
                        "private storage; submission blocked."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                    details=[
                        {
                            "code": "EVIDENCE_OBJECT_MISSING",
                            "message": f"Missing binary for requirement {req_code}",
                            "evidence_id": ev_id_str,
                            "requirement_id": str(ev.requirement_id),
                        }
                    ],
                ) from exc
            except StorageQuotaExceededError as exc:
                session.rollback()
                raise AppError(
                    code="STORAGE_QUOTA_EXCEEDED",
                    message="Private evidence storage quota has been exceeded.",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc
            except StorageThrottledError as exc:
                session.rollback()
                raise AppError(
                    code="STORAGE_THROTTLED",
                    message=(
                        "Evidence object storage is temporarily throttled; please retry shortly."
                    ),
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc
            except StorageAuthError as exc:
                session.rollback()
                raise AppError(
                    code="STORAGE_AUTH_FAILED",
                    message="Private evidence storage credentials are invalid or expired.",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc
            except StorageUnavailableError as exc:
                session.rollback()
                raise AppError(
                    code="STORAGE_UNAVAILABLE",
                    message="Evidence object storage service is currently unavailable.",
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                ) from exc
            except StorageError as exc:
                session.rollback()
                raise AppError(
                    code="EVIDENCE_STORAGE_ERROR",
                    message="Unable to verify stored evidence binaries in private storage.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                ) from exc

            actual_sha256 = hashlib.sha256(stored_bytes).hexdigest()
            if actual_sha256 != ev.sha256 or len(stored_bytes) != ev.size_bytes:
                ev_id_str = str(ev.id)
                session.rollback()
                raise AppError(
                    code="EVIDENCE_CHECKSUM_MISMATCH",
                    message=(
                        f"Stored evidence '{ev.original_filename}' failed SHA-256 "
                        "integrity verification; submission blocked."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                    details=[
                        {
                            "code": "EVIDENCE_CHECKSUM_MISMATCH",
                            "message": f"Checksum mismatch on requirement {req_code}",
                            "evidence_id": ev_id_str,
                            "requirement_id": str(ev.requirement_id),
                        }
                    ],
                )
            if ev.requirement_id in mandatory_req_ids:
                mandatory_evidence_ids.append(str(ev.id))

        now = utc_now()
        sub_id = draft_sub.id
        sub_num = draft_sub.submission_number
        snapshot_entries = [
            ResolvedChecklistSpec(
                requirement_id=req.id,
                code=req.code,
                label=req.label,
                description=req.description,
                photo_guidance=req.photo_guidance,
                scope="GLOBAL" if req.project_id is None else "PROJECT",
                overrides_global=overrides_global,
                is_required=req.is_required,
                display_order=req.display_order,
            ).to_snapshot_dict()
            for req, overrides_global in effective_pairs
        ]
        draft_sub.status = "SUBMITTED"
        draft_sub.submitted_by = auth.user_id
        draft_sub.submitted_at = now
        draft_sub.checklist_snapshot_json = snapshot_entries
        wp.status = "UNDER_INSPECTION"
        wp.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            entity_type="work_package",
            entity_id=str(wp_id),
            request_id=request_id,
            occurred_at=now,
            details={
                "work_package_id": str(wp_id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": wp.assigned_zone_mode,
                "work_zone_id": str(wp.effective_zone_id),
                "submission_id": str(sub_id),
                "submission_number": sub_num,
                "mandatory_requirements": len(mandatory_reqs),
                "evidence_ids": mandatory_evidence_ids,
                "previous_status": "EVIDENCE_PENDING",
                "new_status": "UNDER_INSPECTION",
                "transitioned_at": now.isoformat(),
            },
        )
        session.commit()

        return WorkPackageInspectionSubmissionResponse(
            work_package_id=wp_id,
            previous_status=cast(Literal["EVIDENCE_PENDING"], "EVIDENCE_PENDING"),
            status="UNDER_INSPECTION",
            transitioned_at=now,
            mutation_status="SUBMITTED_FOR_INSPECTION",
            submission_id=sub_id,
            submission_number=sub_num,
            completeness_percent=100,
        )

    def get_submission_history(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageSubmissionHistoryResponse:
        """Return chronological evidence submissions and decisions for an authorized package."""
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
        )
        submissions = self._evidence_repo.list_submissions_for_work_package(
            session,
            work_package_id=wp.id,
        )
        active_sub = self._resolve_active_submission(session, wp=wp)
        current_zone_context = self._geofence_repo.get_zone_geometry_context(
            session,
            work_zone_id=wp.effective_zone_id,
            project_id=wp.project_id,
            zone_mode=coerce_zone_mode(wp.assigned_zone_mode),
        )

        cycles: list[EvidenceSubmissionCycleRead] = []
        for sub in submissions:
            snapshot_by_req_id = {
                str(entry["requirement_id"]): entry
                for entry in (sub.checklist_snapshot_json or [])
                if "requirement_id" in entry
            }
            stored_sorted = sorted(
                (ev for ev in sub.evidence_items if ev.status == "STORED"),
                key=lambda item: (item.uploaded_at, item.id),
            )
            cycle_items = []
            for ev in stored_sorted:
                snap = snapshot_by_req_id.get(str(ev.requirement_id))
                req_code = (
                    str(snap["code"])
                    if snap is not None
                    else (ev.requirement.code if ev.requirement is not None else "UNKNOWN")
                )
                req_label = (
                    str(snap["label"])
                    if snap is not None
                    else (ev.requirement.label if ev.requirement is not None else "Unknown")
                )
                req_required = (
                    bool(snap.get("is_required", True))
                    if snap is not None
                    else (ev.requirement.is_required if ev.requirement is not None else True)
                )
                cycle_items.append(
                    EvidenceCycleItemRead(
                        id=ev.id,
                        submission_id=ev.submission_id,
                        work_package_id=ev.work_package_id,
                        requirement_id=ev.requirement_id,
                        capture=(
                            Assessment.model_validate(ev.capture.assessment) if ev.capture else None
                        ),
                        object_key=ev.object_key,
                        original_filename=ev.original_filename,
                        content_type=self._coerce_media_type(ev.content_type),
                        size_bytes=ev.size_bytes,
                        sha256=ev.sha256,
                        width=ev.width,
                        height=ev.height,
                        uploaded_by=ev.uploaded_by,
                        uploaded_at=ev.uploaded_at,
                        status=self._coerce_ev_status(ev.status),
                        location=self.to_evidence_location_dto(ev.location),
                        geofence=self.to_geofence_dto(
                            ev, current_zone_context=current_zone_context
                        ),
                        requirement_code=req_code,
                        requirement_label=req_label,
                        is_required=req_required,
                    )
                )
            hd = sub.human_decision
            hd_dto: HumanDecisionRead | None = None
            if hd is not None:
                parsed_ev_ids: list[uuid.UUID] = []
                for raw_ev_id in hd.evidence_ids_json or []:
                    try:
                        parsed_ev_ids.append(uuid.UUID(str(raw_ev_id)))
                    except ValueError:
                        continue
                inspector_name = (
                    hd.inspector.display_name
                    if getattr(hd, "inspector", None) is not None
                    else "Quality Inspector"
                )
                hd_dto = HumanDecisionRead(
                    id=hd.id,
                    work_package_id=hd.work_package_id,
                    submission_id=hd.submission_id,
                    inspector_id=hd.inspector_id,
                    inspector_name=inspector_name,
                    decision=cast(HumanDecisionOutcome, hd.decision),
                    comments=hd.comments,
                    rework_reasons=list(hd.rework_reasons_json or []),
                    evidence_ids=parsed_ev_ids,
                    decided_at=hd.decided_at,
                )
            cycles.append(
                EvidenceSubmissionCycleRead(
                    submission_id=sub.id,
                    submission_number=sub.submission_number,
                    status=self._coerce_sub_status(sub.status),
                    supersedes_submission_id=sub.supersedes_submission_id,
                    submitted_by=sub.submitted_by,
                    submitted_at=sub.submitted_at,
                    evidence_items=cycle_items,
                    human_decision=hd_dto,
                )
            )

        return WorkPackageSubmissionHistoryResponse(
            work_package_id=wp.id,
            project_id=wp.project_id,
            work_package_status=self._coerce_wp_status(wp.status),
            active_submission_id=active_sub.id if active_sub is not None else None,
            submissions=cycles,
        )

    def get_inspection_timeline(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageInspectionTimelineResponse:
        """Build a chronological persisted inspection timeline strictly scoped to wp.id."""
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
        )
        submissions = self._evidence_repo.list_submissions_for_work_package(
            session,
            work_package_id=wp.id,
        )
        active_sub = self._resolve_active_submission(session, wp=wp)
        allowed_actions = (
            "WORK_PACKAGE_STARTED",
            "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE",
            "EVIDENCE_UPLOADED",
            "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            "AI_SCREENING_COMPLETED",
            "AI_SCREENING_FAILED",
            "HUMAN_INSPECTION_ACCEPTED",
            "HUMAN_INSPECTION_REWORK_REQUIRED",
            "WORK_PACKAGE_REOPENED_FOR_REWORK",
        )
        audit_events = self._audit_repo.list_work_package_inspection_events(
            session,
            project_id=wp.project_id,
            work_package_id=wp.id,
            allowed_actions=allowed_actions,
        )
        sub_num_by_id: dict[uuid.UUID, int] = {sub.id: sub.submission_number for sub in submissions}
        sortable_entries: list[tuple[tuple[object, int, str], InspectionTimelineEntryRead]] = []

        for sub in submissions:
            stored_count = sum(1 for item in sub.evidence_items if item.status == "STORED")
            submitter_name = (
                sub.submitter.display_name if getattr(sub, "submitter", None) is not None else None
            )
            if sub.supersedes_submission_id is not None:
                prev_num = sub_num_by_id.get(sub.supersedes_submission_id)
                stage_code = "NEW_SUBMISSION_CREATED"
                title = f"Submission #{sub.submission_number} Created ({sub.status})"
                desc = (
                    f"Rework submission cycle #{sub.submission_number} superseding "
                    f"Submission #{prev_num}"
                    if prev_num is not None
                    else f"Rework submission cycle #{sub.submission_number} created"
                )
            else:
                stage_code = "INITIAL_SUBMISSION_CREATED"
                title = f"Initial Submission #{sub.submission_number} ({sub.status})"
                desc = (
                    f"Submission #{sub.submission_number} recorded with {stored_count} "
                    "stored evidence item(s)"
                )
            if sub.supersedes_submission_id is not None and stored_count > 0:
                desc = f"{desc} · {stored_count} stored evidence item(s)"

            sortable_entries.append(
                (
                    (sub.submitted_at, 1, f"sub-{sub.id}"),
                    InspectionTimelineEntryRead(
                        entry_id=f"submission-{sub.id}",
                        record_kind="EVIDENCE_SUBMISSION",
                        stage_code=stage_code,
                        title=title,
                        description=desc,
                        occurred_at=sub.submitted_at,
                        actor_user_id=sub.submitted_by,
                        actor_display_name=submitter_name,
                        actor_role_code=None,
                        submission_id=sub.id,
                        submission_number=sub.submission_number,
                        supersedes_submission_id=sub.supersedes_submission_id,
                        new_status=sub.status,
                    ),
                )
            )

            hd = sub.human_decision
            if hd is not None:
                inspector_name = (
                    hd.inspector.display_name
                    if getattr(hd, "inspector", None) is not None
                    else None
                )
                is_rework = hd.decision == "REWORK_REQUIRED"
                reasons = [str(r).strip() for r in (hd.rework_reasons_json or []) if str(r).strip()]
                if sub.submission_number > 1:
                    hd_stage = "REINSPECTION_REWORK_REQUESTED" if is_rework else "FINAL_ACCEPTANCE"
                    hd_title = (
                        f"Reinspection Decision (Submission #{sub.submission_number}): "
                        f"{hd.decision}"
                    )
                else:
                    hd_stage = "REWORK_REQUESTED" if is_rework else "FINAL_ACCEPTANCE"
                    hd_title = (
                        f"Inspection Decision (Submission #{sub.submission_number}): {hd.decision}"
                    )
                sortable_entries.append(
                    (
                        (hd.decided_at, 3, f"dec-{hd.id}"),
                        InspectionTimelineEntryRead(
                            entry_id=f"decision-{hd.id}",
                            record_kind="HUMAN_DECISION",
                            stage_code=hd_stage,
                            title=hd_title,
                            description=(
                                f"Quality Inspector recorded {hd.decision} for "
                                f"Submission #{sub.submission_number}"
                            ),
                            occurred_at=hd.decided_at,
                            actor_user_id=hd.inspector_id,
                            actor_display_name=inspector_name,
                            actor_role_code=None,
                            submission_id=sub.id,
                            submission_number=sub.submission_number,
                            human_decision_id=hd.id,
                            previous_status="UNDER_INSPECTION",
                            new_status=hd.decision,
                            reason="; ".join(reasons) if reasons else None,
                            comments=hd.comments,
                        ),
                    )
                )

        operation_actions = {
            "WORK_PACKAGE_STARTED",
            "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE",
            "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION",
            "WORK_PACKAGE_REOPENED_FOR_REWORK",
        }
        for ev in audit_events:
            safe_details = sanitize_audit_details_for_read(ev.details_json)
            ev_actor = ev.actor
            actor_name = ev_actor.display_name if ev_actor is not None else None
            raw_sub_id = (
                safe_details.get("submission_id")
                or safe_details.get("new_submission_id")
                or safe_details.get("previous_submission_id")
            )
            sub_uuid: uuid.UUID | None = None
            if raw_sub_id:
                try:
                    sub_uuid = uuid.UUID(str(raw_sub_id))
                except ValueError:
                    sub_uuid = None
            sub_num = (
                safe_details.get("new_submission_number")
                if isinstance(safe_details.get("new_submission_number"), int)
                else safe_details.get("submission_number")
                if isinstance(safe_details.get("submission_number"), int)
                else (sub_num_by_id.get(sub_uuid) if sub_uuid else None)
            )
            hd_uuid: uuid.UUID | None = None
            if safe_details.get("human_decision_id"):
                try:
                    hd_uuid = uuid.UUID(str(safe_details["human_decision_id"]))
                except ValueError:
                    hd_uuid = None
            ev_uuid: uuid.UUID | None = None
            if safe_details.get("evidence_id"):
                try:
                    ev_uuid = uuid.UUID(str(safe_details["evidence_id"]))
                except ValueError:
                    ev_uuid = None

            rec_kind: InspectionTimelineRecordKind = (
                "WORK_PACKAGE_OPERATION" if ev.action in operation_actions else "AUDIT_EVENT"
            )
            rank = 0 if rec_kind == "WORK_PACKAGE_OPERATION" else 2
            req_code = safe_details.get("requirement_code")
            filename = safe_details.get("original_filename")
            prev_st = safe_details.get("previous_status")
            new_st = safe_details.get("new_status")
            title_map = {
                "WORK_PACKAGE_STARTED": "Work Execution Started",
                "WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE": "Execution Completed (Evidence Pending)",
                "EVIDENCE_UPLOADED": (
                    f"Evidence Uploaded ({req_code})" if req_code else "Evidence Uploaded"
                ),
                "WORK_PACKAGE_SUBMITTED_FOR_INSPECTION": (
                    f"Submitted Cycle #{sub_num} for Inspection"
                    if sub_num
                    else "Submitted for Inspection"
                ),
                "AI_SCREENING_COMPLETED": "Advisory AI Screening Completed",
                "AI_SCREENING_FAILED": "Advisory AI Screening Failed",
                "HUMAN_INSPECTION_ACCEPTED": "Audit Log: Inspection Accepted",
                "HUMAN_INSPECTION_REWORK_REQUIRED": "Audit Log: Rework Required",
                "WORK_PACKAGE_REOPENED_FOR_REWORK": "Rework Reopened (Fresh Cycle Created)",
            }
            desc_parts = [f"Action {ev.action}"]
            if ev.action in {"AI_SCREENING_COMPLETED", "AI_SCREENING_FAILED"}:
                provider_lbl = safe_details.get("provider_id")
                model_lbl = safe_details.get("model_name")
                desc_parts = ["AI ADVISORY - NON-BINDING"]
                if provider_lbl or model_lbl:
                    desc_parts.append(f"{provider_lbl or ''} {model_lbl or ''}".strip())
            if filename:
                desc_parts.append(f"file '{filename}'")
            if prev_st and new_st:
                desc_parts.append(f"transition {prev_st} → {new_st}")
            note_val = safe_details.get("engineer_note") or safe_details.get("comments")
            rework_list = safe_details.get("rework_reasons")
            reason_txt = (
                "; ".join(str(r) for r in rework_list if str(r).strip())
                if isinstance(rework_list, list) and rework_list
                else None
            )

            sortable_entries.append(
                (
                    (ev.occurred_at, rank, f"aud-{ev.id}"),
                    InspectionTimelineEntryRead(
                        entry_id=f"audit-{ev.id}",
                        record_kind=rec_kind,
                        stage_code=ev.action,
                        title=title_map.get(ev.action, ev.action),
                        description=" · ".join(desc_parts),
                        occurred_at=ev.occurred_at,
                        actor_user_id=ev.actor_user_id,
                        actor_display_name=actor_name,
                        actor_role_code=ev.actor_role_code,
                        submission_id=sub_uuid,
                        submission_number=sub_num if isinstance(sub_num, int) else None,
                        human_decision_id=hd_uuid,
                        evidence_id=ev_uuid,
                        audit_event_id=ev.id,
                        previous_status=str(prev_st) if prev_st else None,
                        new_status=str(new_st) if new_st else None,
                        reason=reason_txt,
                        comments=str(note_val) if note_val else None,
                    ),
                )
            )

        sortable_entries.sort(key=lambda pair: pair[0])
        return WorkPackageInspectionTimelineResponse(
            work_package_id=wp.id,
            project_id=wp.project_id,
            work_package_status=self._coerce_wp_status(wp.status),
            active_submission_id=active_sub.id if active_sub is not None else None,
            total_cycles=len(submissions),
            timeline=[entry for _, entry in sortable_entries],
        )

    def reopen_for_rework(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        payload: ReopenForReworkRequest | None = None,
        request_id: str | None = None,
    ) -> WorkPackageReopenResponse:
        """Supersede the rejected submission and reopen REWORK_REQUIRED -> EVIDENCE_PENDING."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_RESERVATION,
            project_id=auth.project_id,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        self._require_active_field_engineer(session, auth=auth)
        wp = self._authorize_work_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
            for_update=True,
        )

        wp_id = wp.id
        wp_title = wp.title
        current_status = wp.status
        transitioned_at = wp.updated_at

        # Idempotent retry support exclusively for an already-created rework successor cycle.
        if current_status == "EVIDENCE_PENDING":
            draft_sub = self._evidence_repo.get_draft_submission_for_work_package(
                session,
                work_package_id=wp_id,
                for_update=True,
            )
            if draft_sub is not None and draft_sub.supersedes_submission_id is not None:
                prev_sub = self._evidence_repo.get_submission_by_id(
                    session,
                    submission_id=draft_sub.supersedes_submission_id,
                    work_package_id=wp_id,
                )
                rework_decision = self._decision_repo.get_by_submission_id(
                    session,
                    submission_id=draft_sub.supersedes_submission_id,
                )
                if (
                    prev_sub is not None
                    and rework_decision is not None
                    and rework_decision.decision == "REWORK_REQUIRED"
                ):
                    checklist = self._build_checklist_response(session, wp=wp, submission=draft_sub)
                    prev_id = prev_sub.id
                    prev_num = prev_sub.submission_number
                    prev_status = self._coerce_sub_status(prev_sub.status)
                    new_id = draft_sub.id
                    new_num = draft_sub.submission_number
                    new_status = self._coerce_sub_status(draft_sub.status)
                    decision_id = rework_decision.id
                    session.rollback()
                    return WorkPackageReopenResponse(
                        work_package_id=wp_id,
                        previous_status="EVIDENCE_PENDING",
                        status="EVIDENCE_PENDING",
                        transitioned_at=transitioned_at,
                        mutation_status="UNCHANGED",
                        previous_submission_id=prev_id,
                        previous_submission_number=prev_num,
                        previous_submission_status=prev_status,
                        new_submission_id=new_id,
                        new_submission_number=new_num,
                        new_submission_status=new_status,
                        supersedes_submission_id=prev_id,
                        rework_decision_id=decision_id,
                        checklist=checklist,
                    )

            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Work package '{wp_title}' is in '{current_status}' state from initial "
                    "execution and cannot be reopened for rework."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if current_status != "REWORK_REQUIRED":
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot reopen work package '{wp_title}' for rework from "
                    f"'{current_status}' state; expected 'REWORK_REQUIRED'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        latest_sub = self._evidence_repo.get_latest_submission_for_work_package(
            session,
            work_package_id=wp_id,
            statuses=("SUBMITTED",),
            for_update=True,
        )
        if latest_sub is None:
            session.rollback()
            raise AppError(
                code="EVIDENCE_SUBMISSION_REQUIRED",
                message=(
                    f"Work package '{wp_title}' has no submitted inspection cycle to supersede."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        rework_decision = self._decision_repo.get_by_submission_id(
            session,
            submission_id=latest_sub.id,
        )
        if rework_decision is None or rework_decision.decision != "REWORK_REQUIRED":
            session.rollback()
            raise AppError(
                code="REWORK_DECISION_REQUIRED",
                message=(
                    f"Work package '{wp_title}' cannot be reopened because the latest "
                    "submitted evidence cycle has no REWORK_REQUIRED inspector decision."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_draft = self._evidence_repo.get_draft_submission_for_work_package(
            session,
            work_package_id=wp_id,
            for_update=True,
        )
        if existing_draft is not None:
            session.rollback()
            raise AppError(
                code="ACTIVE_SUBMISSION_CONFLICT",
                message="An active DRAFT evidence submission already exists for this package.",
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        prev_sub_id = latest_sub.id
        prev_sub_num = latest_sub.submission_number
        latest_sub.status = "SUPERSEDED"
        session.flush()

        new_sub = self._evidence_repo.create_draft_submission(
            session,
            work_package_id=wp_id,
            actor_user_id=auth.user_id,
            now=now,
            supersedes_submission_id=prev_sub_id,
        )
        wp.status = "EVIDENCE_PENDING"
        wp.updated_at = now
        session.flush()

        new_sub_id = new_sub.id
        new_sub_num = new_sub.submission_number
        decision_id = rework_decision.id
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_REOPENED_FOR_REWORK",
            entity_type="work_package",
            entity_id=str(wp_id),
            request_id=request_id,
            occurred_at=now,
            details={
                "work_package_id": str(wp_id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": wp.assigned_zone_mode,
                "work_zone_id": str(wp.effective_zone_id),
                "previous_submission_id": str(prev_sub_id),
                "previous_submission_number": prev_sub_num,
                "previous_submission_status": "SUPERSEDED",
                "new_submission_id": str(new_sub_id),
                "new_submission_number": new_sub_num,
                "new_submission_status": "DRAFT",
                "supersedes_submission_id": str(prev_sub_id),
                "rework_decision_id": str(decision_id),
                "rework_reasons": list(rework_decision.rework_reasons_json or []),
                "engineer_note": payload.notes if payload else None,
                "previous_status": "REWORK_REQUIRED",
                "new_status": "EVIDENCE_PENDING",
                "reopened_at": now.isoformat(),
            },
        )
        checklist = self._build_checklist_response(session, wp=wp, submission=new_sub)
        session.commit()

        return WorkPackageReopenResponse(
            work_package_id=wp_id,
            previous_status="REWORK_REQUIRED",
            status="EVIDENCE_PENDING",
            transitioned_at=now,
            mutation_status="REOPENED_FOR_REWORK",
            previous_submission_id=prev_sub_id,
            previous_submission_number=prev_sub_num,
            previous_submission_status="SUPERSEDED",
            new_submission_id=new_sub_id,
            new_submission_number=new_sub_num,
            new_submission_status="DRAFT",
            supersedes_submission_id=prev_sub_id,
            rework_decision_id=decision_id,
            checklist=checklist,
        )
