"""Work-request submission, 3D PostGIS reservation conflict engine, and audit service."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from fastapi import status
from geoalchemy2 import WKBElement
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.models.activity_type import ActivityType
from app.models.project import Project
from app.models.reservation import Reservation
from app.models.user import User
from app.models.work_package import WorkPackage
from app.repositories.activity_repository import ActivityRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.dependency_repository import DependencyRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.static_zone_repository import StaticZoneRepository
from app.repositories.user_repository import UserRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.work_package import (
    AssignableEngineerRead,
    AssignableEngineersListResponse,
    ConflictCheckSummary,
    ConflictReasonCode,
    ReservationCancelRequest,
    ReservationCancelResponse,
    ReservationCheckRequest,
    ReservationCheckResponse,
    ReservationConflictDetail,
    ReservationListResponse,
    ReservationRead,
    ReservationStatus,
    WorkPackageAssignEngineerRequest,
    WorkPackageAssignEngineerResponse,
    WorkPackageCreateRequest,
    WorkPackageListResponse,
    WorkPackageRead,
    WorkPackageReserveSlotRequest,
    WorkPackageStatus,
    WorkPackageSubmissionResponse,
    ZoneMode,
)
from app.services.activity_compatibility_service import ActivityCompatibilityService
from app.services.authorization_service import AuthorizationService
from app.services.dependency_service import DependencyService
from app.services.zone_resolver_service import (
    ResolvedZone,
    ZoneResolverService,
    coerce_zone_mode,
)

_NON_CANCELLABLE_PACKAGE_STATUSES: frozenset[str] = frozenset(
    {
        "IN_PROGRESS",
        "EVIDENCE_PENDING",
        "UNDER_INSPECTION",
        "REWORK_REQUIRED",
        "ACCEPTED",
    }
)
_ELIGIBLE_CANCEL_PACKAGE_STATUSES: frozenset[str] = frozenset(
    {
        "DRAFT",
        "REQUESTED",
        "RESERVED",
        "BLOCKED",
        "READY_TO_START",
        "CANCELLED",
    }
)
_TERMINAL_ASSIGNMENT_STATUSES: frozenset[str] = frozenset({"ACCEPTED", "CANCELLED"})
_LOCKED_EXECUTION_ASSIGNMENT_STATUSES: frozenset[str] = frozenset(
    {"IN_PROGRESS", "EVIDENCE_PENDING", "UNDER_INSPECTION"}
)

_VALID_WORK_PACKAGE_STATUSES: frozenset[str] = frozenset(
    {
        "DRAFT",
        "REQUESTED",
        "RESERVED",
        "BLOCKED",
        "READY_TO_START",
        "IN_PROGRESS",
        "EVIDENCE_PENDING",
        "UNDER_INSPECTION",
        "REWORK_REQUIRED",
        "ACCEPTED",
        "CANCELLED",
    }
)


class WorkRequestService:
    """Coordinates contractor work requests, reservation conflict checks, and audits."""

    def __init__(
        self,
        *,
        work_package_repo: WorkPackageRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
        work_zone_repo: WorkZoneRepository | None = None,
        static_zone_repo: StaticZoneRepository | None = None,
        zone_resolver: ZoneResolverService | None = None,
        activity_repo: ActivityRepository | None = None,
        project_repo: ProjectRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        compatibility_service: ActivityCompatibilityService | None = None,
        dependency_service: DependencyService | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()
        self._work_zone_repo = work_zone_repo or WorkZoneRepository()
        self._static_zone_repo = static_zone_repo or StaticZoneRepository()
        self._zone_resolver = zone_resolver or ZoneResolverService(
            work_zone_repo=self._work_zone_repo,
            static_zone_repo=self._static_zone_repo,
        )
        self._activity_repo = activity_repo or ActivityRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._compatibility_service = compatibility_service or ActivityCompatibilityService(
            activity_repo=self._activity_repo,
            project_repo=self._project_repo,
            audit_repo=self._audit_repo,
        )
        self._authz_service = authz_service or AuthorizationService()
        self._dependency_service = dependency_service or DependencyService(
            dep_repo=DependencyRepository(),
            work_package_repo=self._work_package_repo,
            reservation_repo=self._reservation_repo,
            project_repo=self._project_repo,
            audit_repo=self._audit_repo,
            authz_service=self._authz_service,
        )

    @staticmethod
    def _coerce_wp_status(raw: str) -> WorkPackageStatus:
        if raw in _VALID_WORK_PACKAGE_STATUSES:
            return raw  # type: ignore[return-value]
        raise ValueError(f"Unsupported stored work-package status '{raw}'.")

    @staticmethod
    def _coerce_reservation_status(raw: str) -> ReservationStatus:
        if raw == "CONFIRMED":
            return "CONFIRMED"
        if raw == "CANCELLED":
            return "CANCELLED"
        raise ValueError(f"Unsupported stored reservation status '{raw}'.")

    @classmethod
    def to_work_package_dto(cls, wp: WorkPackage) -> WorkPackageRead:
        effective_id = wp.effective_zone_id
        return WorkPackageRead(
            id=wp.id,
            project_id=wp.project_id,
            contractor_id=wp.contractor_id,
            contractor_name=wp.contractor.name,
            assigned_zone_mode=coerce_zone_mode(wp.assigned_zone_mode),
            zone_id=effective_id,
            work_zone_id=effective_id,
            work_zone_name=wp.effective_zone_name,
            zone_code=wp.effective_zone_code,
            activity_type_id=wp.activity_type_id,
            activity_code=wp.activity_type.code,
            activity_name=wp.activity_type.name,
            assigned_engineer_id=wp.assigned_engineer_id,
            assigned_engineer_name=(
                wp.assigned_engineer.display_name if wp.assigned_engineer is not None else None
            ),
            title=wp.title,
            description=wp.description,
            status=cls._coerce_wp_status(wp.status),
            planned_start_at=wp.planned_start_at,
            planned_end_at=wp.planned_end_at,
            created_by=wp.created_by,
            created_at=wp.created_at,
            updated_at=wp.updated_at,
        )

    @classmethod
    def to_reservation_dto(cls, res: Reservation) -> ReservationRead:
        effective_id = res.effective_zone_id
        return ReservationRead(
            id=res.id,
            project_id=res.project_id,
            work_package_id=res.work_package_id,
            assigned_zone_mode=coerce_zone_mode(res.assigned_zone_mode),
            zone_id=effective_id,
            work_zone_id=effective_id,
            work_zone_name=res.effective_zone_name,
            zone_code=res.effective_zone_code,
            activity_type_id=res.activity_type_id,
            activity_code=res.activity_type.code,
            activity_name=res.activity_type.name,
            start_at=res.start_at,
            end_at=res.end_at,
            status=cls._coerce_reservation_status(res.status),
            cancellation_reason=res.cancellation_reason,
            created_by=res.created_by,
            created_at=res.created_at,
            updated_at=res.updated_at,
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
                message="Archived projects are read-only; work requests cannot be submitted.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_active_supervisor_contractor(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
    ) -> uuid.UUID:
        if auth.role_code != RoleCode.CONTRACTOR_SUPERVISOR or auth.contractor_id is None:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Only an active CONTRACTOR_SUPERVISOR may submit work requests.",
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
        return auth.contractor_id

    def _evaluate_reservation_conflicts(
        self,
        session: Session,
        *,
        project: Project,
        zone_id: uuid.UUID,
        requested_zone_mode: ZoneMode | None,
        activity_type_id: uuid.UUID,
        planned_start_at: datetime,
        planned_end_at: datetime,
        for_update_zone: bool,
    ) -> tuple[
        ResolvedZone,
        bytes,
        ActivityType,
        list[ReservationConflictDetail],
        ConflictReasonCode | None,
    ]:
        """Validate active-mode zone/activity and evaluate Day 9 3D conflicts without mutating."""
        resolved_zone = self._zone_resolver.resolve_for_new_allocation(
            session,
            project=project,
            zone_id=zone_id,
            requested_zone_mode=requested_zone_mode,
            for_update=for_update_zone,
        )

        activity = self._activity_repo.get_activity_in_project_scope(
            session,
            activity_id=activity_type_id,
            project_id=project.id,
        )
        if activity is None:
            raise AppError(
                code="ACTIVITY_NOT_FOUND",
                message="Requested activity type was not found for this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not activity.is_active:
            raise AppError(
                code="ACTIVITY_INACTIVE",
                message=f"Activity type '{activity.code}' is inactive and cannot be requested.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        raw_geom_bytes = resolved_zone.geometry_raw_wkb
        query_geom = WKBElement(raw_geom_bytes, srid=4326)
        overlapping = self._reservation_repo.list_overlapping_confirmed_for_geometry(
            session,
            project_id=project.id,
            requested_geometry=query_geom,
            requested_start_at=planned_start_at,
            requested_end_at=planned_end_at,
        )

        conflicts: list[ReservationConflictDetail] = []
        for existing in overlapping:
            resolution = self._compatibility_service.resolve_compatibility(
                session,
                project_id=project.id,
                activity_a_id=activity.id,
                activity_b_id=existing.activity_type_id,
                require_active_existing=False,
            )
            if resolution.status == "COMPATIBLE":
                continue

            compatibility_rule: Literal["INCOMPATIBLE"] | None
            if resolution.status == "INCOMPATIBLE":
                reason_code: ConflictReasonCode = "ACTIVITY_INCOMPATIBILITY"
                compatibility_rule = "INCOMPATIBLE"
                message = (
                    resolution.reason
                    or (
                        f"Activity '{activity.code}' is incompatible with overlapping "
                        f"reservation for '{existing.activity_type.code}'."
                    )
                )
            else:
                reason_code = "ACTIVITY_RULE_UNCONFIGURED"
                compatibility_rule = None
                message = (
                    f"Compatibility rule between '{activity.code}' and "
                    f"'{existing.activity_type.code}' is not configured in this project; "
                    "failing closed."
                )

            existing_zone_id = existing.effective_zone_id
            conflicts.append(
                ReservationConflictDetail(
                    reservation_id=existing.id,
                    work_package_id=existing.work_package_id,
                    work_package_title=existing.work_package.title,
                    assigned_zone_mode=coerce_zone_mode(existing.assigned_zone_mode),
                    zone_id=existing_zone_id,
                    work_zone_id=existing_zone_id,
                    work_zone_name=existing.effective_zone_name,
                    zone_code=existing.effective_zone_code,
                    activity_type_id=existing.activity_type_id,
                    activity_code=existing.activity_type.code,
                    activity_name=existing.activity_type.name,
                    start_at=existing.start_at,
                    end_at=existing.end_at,
                    reason_code=reason_code,
                    compatibility_rule=compatibility_rule,
                    message=message,
                )
            )

        primary_reason: ConflictReasonCode | None = None
        if conflicts:
            primary_reason = (
                "ACTIVITY_INCOMPATIBILITY"
                if any(c.reason_code == "ACTIVITY_INCOMPATIBILITY" for c in conflicts)
                else "ACTIVITY_RULE_UNCONFIGURED"
            )
        return resolved_zone, raw_geom_bytes, activity, conflicts, primary_reason

    def check_reservation_availability(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: ReservationCheckRequest,
    ) -> ReservationCheckResponse:
        """Non-persistent advisory conflict preview sharing the Day 9 predicate.

        Uses project reservation advisory lock for a consistent snapshot, creates zero
        records or audit logs, and rolls back before returning. Subsequent submissions
        always re-run authoritative conflict checks under write locks.
        """
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_RESERVATION,
            project_id=auth.project_id,
        )
        session.expire_all()

        project = self._require_writable_project(session, auth.project_id)
        self._require_active_supervisor_contractor(session, auth=auth)

        _, _, _, conflicts, primary_reason = self._evaluate_reservation_conflicts(
            session,
            project=project,
            zone_id=payload.resolved_zone_id,
            requested_zone_mode=payload.zone_mode,
            activity_type_id=payload.activity_type_id,
            planned_start_at=payload.planned_start_at,
            planned_end_at=payload.planned_end_at,
            for_update_zone=False,
        )
        session.rollback()
        return ReservationCheckResponse(
            outcome="BLOCKED" if conflicts else "CLEAR",
            reason_code=primary_reason,
            conflicts=conflicts,
            is_advisory=True,
        )

    def submit_work_request(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: WorkPackageCreateRequest,
        request_id: str | None = None,
    ) -> WorkPackageSubmissionResponse:
        """Evaluate 3D reservation conflicts under project advisory lock and persist atomically."""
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

        project = self._require_writable_project(session, auth.project_id)
        contractor_id = self._require_active_supervisor_contractor(session, auth=auth)

        resolved_engineer: User | None = None
        if payload.assigned_engineer_id is not None:
            resolved_engineer = self._resolve_eligible_engineer(
                session,
                project_id=auth.project_id,
                contractor_id=contractor_id,
                engineer_user_id=payload.assigned_engineer_id,
            )

        zone, raw_geom_bytes, activity, conflicts, primary_reason = (
            self._evaluate_reservation_conflicts(
                session,
                project=project,
                zone_id=payload.resolved_zone_id,
                requested_zone_mode=payload.zone_mode,
                activity_type_id=payload.activity_type_id,
                planned_start_at=payload.planned_start_at,
                planned_end_at=payload.planned_end_at,
                for_update_zone=True,
            )
        )

        if not conflicts:
            work_package = self._work_package_repo.create(
                session,
                project_id=auth.project_id,
                contractor_id=contractor_id,
                assigned_zone_mode=zone.zone_mode,
                work_zone_id=zone.zone_id if zone.zone_mode == "DYNAMIC" else None,
                static_zone_id=zone.zone_id if zone.zone_mode == "STATIC" else None,
                activity_type_id=activity.id,
                assigned_engineer_id=(
                    resolved_engineer.id if resolved_engineer is not None else None
                ),
                title=payload.title,
                description=payload.description,
                status="RESERVED",
                planned_start_at=payload.planned_start_at,
                planned_end_at=payload.planned_end_at,
                created_by=auth.user_id,
            )
            self._audit_repo.create_event(
                session,
                project_id=auth.project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="WORK_PACKAGE_REQUESTED",
                entity_type="work_package",
                entity_id=str(work_package.id),
                request_id=request_id,
                details={
                    "title": work_package.title,
                    "contractor_id": str(contractor_id),
                    "assigned_zone_mode": zone.zone_mode,
                    "work_zone_id": str(zone.zone_id),
                    "zone_code": zone.zone_code,
                    "activity_type_id": str(activity.id),
                    "activity_code": activity.code,
                    "assigned_engineer_id": (
                        str(resolved_engineer.id) if resolved_engineer is not None else None
                    ),
                    "assigned_engineer_name": (
                        resolved_engineer.display_name if resolved_engineer is not None else None
                    ),
                    "planned_start_at": payload.planned_start_at.isoformat(),
                    "planned_end_at": payload.planned_end_at.isoformat(),
                    "resulting_status": "RESERVED",
                    "reservation_outcome": "CLEAR",
                },
            )
            return self._record_confirmed_reservation_and_readiness(
                session,
                auth=auth,
                contractor_id=contractor_id,
                work_package=work_package,
                zone=zone,
                raw_geom_bytes=raw_geom_bytes,
                activity=activity,
                start_at=payload.planned_start_at,
                end_at=payload.planned_end_at,
                request_id=request_id,
                readiness_trigger="WORK_REQUEST_SUBMISSION",
            )

        assert primary_reason is not None
        work_package = self._work_package_repo.create(
            session,
            project_id=auth.project_id,
            contractor_id=contractor_id,
            assigned_zone_mode=zone.zone_mode,
            work_zone_id=zone.zone_id if zone.zone_mode == "DYNAMIC" else None,
            static_zone_id=zone.zone_id if zone.zone_mode == "STATIC" else None,
            activity_type_id=activity.id,
            assigned_engineer_id=(
                resolved_engineer.id if resolved_engineer is not None else None
            ),
            title=payload.title,
            description=payload.description,
            status="REQUESTED",
            planned_start_at=payload.planned_start_at,
            planned_end_at=payload.planned_end_at,
            created_by=auth.user_id,
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_REQUESTED",
            entity_type="work_package",
            entity_id=str(work_package.id),
            request_id=request_id,
            details={
                "title": work_package.title,
                "contractor_id": str(contractor_id),
                "assigned_zone_mode": zone.zone_mode,
                "work_zone_id": str(zone.zone_id),
                "zone_code": zone.zone_code,
                "activity_type_id": str(activity.id),
                "activity_code": activity.code,
                "assigned_engineer_id": (
                    str(resolved_engineer.id) if resolved_engineer is not None else None
                ),
                "assigned_engineer_name": (
                    resolved_engineer.display_name if resolved_engineer is not None else None
                ),
                "planned_start_at": payload.planned_start_at.isoformat(),
                "planned_end_at": payload.planned_end_at.isoformat(),
                "resulting_status": "REQUESTED",
                "reservation_outcome": "BLOCKED",
                "reason_code": primary_reason,
                "conflict_count": len(conflicts),
            },
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="RESERVATION_BLOCKED",
            entity_type="work_package",
            entity_id=str(work_package.id),
            request_id=request_id,
            details={
                "contractor_id": str(contractor_id),
                "assigned_zone_mode": zone.zone_mode,
                "work_zone_id": str(zone.zone_id),
                "zone_code": zone.zone_code,
                "activity_type_id": str(activity.id),
                "activity_code": activity.code,
                "requested_start_at": payload.planned_start_at.isoformat(),
                "requested_end_at": payload.planned_end_at.isoformat(),
                "reason_code": primary_reason,
                "conflicts": [
                    {
                        "reservation_id": str(c.reservation_id),
                        "work_package_id": str(c.work_package_id),
                        "work_zone_id": str(c.work_zone_id),
                        "activity_code": c.activity_code,
                        "reason_code": c.reason_code,
                        "start_at": c.start_at.isoformat(),
                        "end_at": c.end_at.isoformat(),
                    }
                    for c in conflicts
                ],
            },
        )
        session.commit()
        session.expire_all()

        loaded_wp = self._work_package_repo.get_by_id_in_project(
            session, work_package_id=work_package.id, project_id=auth.project_id
        )
        if loaded_wp is None:
            raise AppError(
                code="INTERNAL_PERSISTENCE_ERROR",
                message="Failed to reload persisted work package.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return WorkPackageSubmissionResponse(
            work_package=self.to_work_package_dto(loaded_wp),
            reservation=None,
            conflict_check=ConflictCheckSummary(
                outcome="BLOCKED",
                reason_code=primary_reason,
                conflicts=conflicts,
            ),
        )

    def _record_confirmed_reservation_and_readiness(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        contractor_id: uuid.UUID,
        work_package: WorkPackage,
        zone: ResolvedZone,
        raw_geom_bytes: bytes,
        activity: ActivityType,
        start_at: datetime,
        end_at: datetime,
        request_id: str | None,
        readiness_trigger: str,
        recovery_mode: bool = False,
    ) -> WorkPackageSubmissionResponse:
        snapshot_geom = WKBElement(raw_geom_bytes, srid=4326)
        reservation = self._reservation_repo.create_confirmed(
            session,
            project_id=auth.project_id,
            work_package_id=work_package.id,
            assigned_zone_mode=zone.zone_mode,
            work_zone_id=zone.zone_id if zone.zone_mode == "DYNAMIC" else None,
            static_zone_id=zone.zone_id if zone.zone_mode == "STATIC" else None,
            activity_type_id=activity.id,
            reserved_geometry=snapshot_geom,
            start_at=start_at,
            end_at=end_at,
            created_by=auth.user_id,
        )
        details: dict[str, object] = {
            "work_package_id": str(work_package.id),
            "contractor_id": str(contractor_id),
            "assigned_zone_mode": zone.zone_mode,
            "work_zone_id": str(zone.zone_id),
            "zone_code": zone.zone_code,
            "activity_type_id": str(activity.id),
            "activity_code": activity.code,
            "start_at": start_at.isoformat(),
            "end_at": end_at.isoformat(),
        }
        if recovery_mode:
            details["existing_work_package_recovery"] = True
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="RESERVATION_CONFIRMED",
            entity_type="reservation",
            entity_id=str(reservation.id),
            request_id=request_id,
            details=details,
        )
        self._dependency_service.evaluate_work_package_readiness(
            session,
            work_package=work_package,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            request_id=request_id,
            trigger=readiness_trigger,
        )
        session.commit()

        loaded_wp = self._work_package_repo.get_by_id_in_project(
            session, work_package_id=work_package.id, project_id=auth.project_id
        )
        loaded_res = self._reservation_repo.get_by_id_in_project(
            session, reservation_id=reservation.id, project_id=auth.project_id
        )
        if loaded_wp is None or loaded_res is None:
            raise AppError(
                code="INTERNAL_PERSISTENCE_ERROR",
                message="Failed to reload persisted work package or reservation.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return WorkPackageSubmissionResponse(
            work_package=self.to_work_package_dto(loaded_wp),
            reservation=self.to_reservation_dto(loaded_res),
            conflict_check=ConflictCheckSummary(
                outcome="CLEAR",
                reason_code=None,
                conflicts=[],
            ),
        )

    def reserve_existing_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        payload: WorkPackageReserveSlotRequest,
        request_id: str | None = None,
    ) -> WorkPackageSubmissionResponse:
        """Reserve an alternative non-conflicting slot for an existing REQUESTED work package."""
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

        project = self._require_writable_project(session, auth.project_id)
        contractor_id = self._require_active_supervisor_contractor(session, auth=auth)

        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
            for_update=True,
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
        )

        if self._reservation_repo.has_confirmed_reservation(session, work_package_id=wp.id):
            raise AppError(
                code="WORK_PACKAGE_ALREADY_RESERVED",
                message="Work package already holds a confirmed reservation.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if wp.status != "REQUESTED":
            raise AppError(
                code="WORK_PACKAGE_NOT_RESERVABLE",
                message=(
                    f"Only work packages in REQUESTED status can reserve a slot "
                    f"(current status: {wp.status})."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        package_zone_mode = coerce_zone_mode(wp.assigned_zone_mode)
        expected_zone_id = (
            wp.static_zone_id if package_zone_mode == "STATIC" else wp.work_zone_id
        )
        if expected_zone_id is None:
            raise AppError(
                code="WORK_PACKAGE_ZONE_MISSING",
                message="Existing work package has no valid assigned zone reference.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if payload.zone_mode is not None and payload.zone_mode != package_zone_mode:
            raise AppError(
                code="WORK_PACKAGE_CONTEXT_MISMATCH",
                message=(
                    "Cannot change the zone mode of an existing work package while reserving."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if payload.resolved_zone_id is not None and payload.resolved_zone_id != expected_zone_id:
            raise AppError(
                code="WORK_PACKAGE_CONTEXT_MISMATCH",
                message=(
                    "Cannot change the zone assigned to an existing work package while reserving."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if payload.activity_type_id is not None and payload.activity_type_id != wp.activity_type_id:
            raise AppError(
                code="WORK_PACKAGE_CONTEXT_MISMATCH",
                message=(
                    "Cannot change the activity assigned to an existing work package "
                    "while reserving."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        zone, raw_geom_bytes, activity, conflicts, primary_reason = (
            self._evaluate_reservation_conflicts(
                session,
                project=project,
                zone_id=expected_zone_id,
                requested_zone_mode=package_zone_mode,
                activity_type_id=wp.activity_type_id,
                planned_start_at=payload.planned_start_at,
                planned_end_at=payload.planned_end_at,
                for_update_zone=True,
            )
        )

        if not conflicts:
            wp.planned_start_at = payload.planned_start_at
            wp.planned_end_at = payload.planned_end_at
            wp.status = "RESERVED"
            session.flush()
            return self._record_confirmed_reservation_and_readiness(
                session,
                auth=auth,
                contractor_id=contractor_id,
                work_package=wp,
                zone=zone,
                raw_geom_bytes=raw_geom_bytes,
                activity=activity,
                start_at=payload.planned_start_at,
                end_at=payload.planned_end_at,
                request_id=request_id,
                readiness_trigger="WORK_PACKAGE_SLOT_RESERVED",
                recovery_mode=True,
            )

        assert primary_reason is not None
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="RESERVATION_BLOCKED",
            entity_type="work_package",
            entity_id=str(wp.id),
            request_id=request_id,
            details={
                "contractor_id": str(contractor_id),
                "assigned_zone_mode": zone.zone_mode,
                "work_zone_id": str(zone.zone_id),
                "zone_code": zone.zone_code,
                "activity_type_id": str(activity.id),
                "activity_code": activity.code,
                "requested_start_at": payload.planned_start_at.isoformat(),
                "requested_end_at": payload.planned_end_at.isoformat(),
                "reason_code": primary_reason,
                "existing_work_package_recovery": True,
                "conflicts": [
                    {
                        "reservation_id": str(c.reservation_id),
                        "work_package_id": str(c.work_package_id),
                        "work_zone_id": str(c.work_zone_id),
                        "activity_code": c.activity_code,
                        "reason_code": c.reason_code,
                        "start_at": c.start_at.isoformat(),
                        "end_at": c.end_at.isoformat(),
                    }
                    for c in conflicts
                ],
            },
        )
        session.commit()
        session.expire_all()

        loaded_wp = self._work_package_repo.get_by_id_in_project(
            session, work_package_id=wp.id, project_id=auth.project_id
        )
        if loaded_wp is None:
            raise AppError(
                code="INTERNAL_PERSISTENCE_ERROR",
                message="Failed to reload persisted work package.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return WorkPackageSubmissionResponse(
            work_package=self.to_work_package_dto(loaded_wp),
            reservation=None,
            conflict_check=ConflictCheckSummary(
                outcome="BLOCKED",
                reason_code=primary_reason,
                conflicts=conflicts,
            ),
        )

    def list_work_packages(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        status_filter: WorkPackageStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> WorkPackageListResponse:
        contractor_filter: uuid.UUID | None = None
        engineer_filter: uuid.UUID | None = None
        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            contractor_filter = auth.contractor_id
        elif auth.role_code == RoleCode.FIELD_ENGINEER:
            contractor_filter = auth.contractor_id
            engineer_filter = auth.user_id

        rows, total = self._work_package_repo.list_for_project(
            session,
            project_id=auth.project_id,
            contractor_id_filter=contractor_filter,
            assigned_engineer_id_filter=engineer_filter,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
        return WorkPackageListResponse(
            items=[self.to_work_package_dto(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def get_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageRead:
        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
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
        return self.to_work_package_dto(wp)

    def list_reservations(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        status_filter: ReservationStatus | None = None,
        work_package_id: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ReservationListResponse:
        rows, total = self._reservation_repo.list_for_project(
            session,
            project_id=auth.project_id,
            status_filter=status_filter,
            work_package_id=work_package_id,
            limit=limit,
            offset=offset,
        )
        return ReservationListResponse(
            items=[self.to_reservation_dto(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def cancel_reservation(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        reservation_id: uuid.UUID,
        payload: ReservationCancelRequest,
        request_id: str | None = None,
    ) -> ReservationCancelResponse:
        """Atomically cancel an eligible CONFIRMED reservation and its WorkPackage."""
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
        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            self._require_active_supervisor_contractor(session, auth=auth)
        elif auth.role_code != RoleCode.PROJECT_ADMINISTRATOR:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message=(
                    "Only PROJECT_ADMINISTRATOR or owning CONTRACTOR_SUPERVISOR "
                    "users may cancel reservations."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        reservation = self._reservation_repo.get_by_id_in_project(
            session,
            reservation_id=reservation_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if reservation is None:
            raise AppError(
                code="RESERVATION_NOT_FOUND",
                message="Reservation was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=reservation.work_package_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Associated work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            self._authz_service.enforce_contractor_scope(
                auth,
                resource_project_id=wp.project_id,
                resource_contractor_id=wp.contractor_id,
            )

        if reservation.status == "CANCELLED":
            return ReservationCancelResponse(
                reservation_id=reservation.id,
                reservation_status="CANCELLED",
                work_package_id=wp.id,
                work_package_status=self._coerce_wp_status(wp.status),
                mutation_status="ALREADY_CANCELLED",
                cancellation_reason=reservation.cancellation_reason,
            )

        if (
            wp.status in _NON_CANCELLABLE_PACKAGE_STATUSES
            or wp.status not in _ELIGIBLE_CANCEL_PACKAGE_STATUSES
        ):
            raise AppError(
                code="RESERVATION_CANCELLATION_NOT_ALLOWED",
                message=(
                    f"Cannot cancel reservation because work package '{wp.title}' "
                    f"is already in '{wp.status}' state."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        previous_wp_status = wp.status
        reservation.status = "CANCELLED"
        reservation.cancellation_reason = payload.reason
        reservation.updated_at = now
        wp.status = "CANCELLED"
        wp.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="RESERVATION_CANCELLED",
            entity_type="reservation",
            entity_id=str(reservation.id),
            request_id=request_id,
            details={
                "reservation_id": str(reservation.id),
                "work_package_id": str(wp.id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": reservation.assigned_zone_mode,
                "work_zone_id": str(reservation.effective_zone_id),
                "previous_work_package_status": previous_wp_status,
                "new_work_package_status": "CANCELLED",
                "reason": payload.reason,
                "cancelled_at": now.isoformat(),
            },
        )
        session.commit()

        return ReservationCancelResponse(
            reservation_id=reservation.id,
            reservation_status="CANCELLED",
            work_package_id=wp.id,
            work_package_status="CANCELLED",
            mutation_status="CANCELLED",
            cancellation_reason=reservation.cancellation_reason,
        )

    def _require_active_contractor_in_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
    ) -> None:
        contractor = self._contractor_repo.get_by_id(session, contractor_id)
        if contractor is None or contractor.status != "ACTIVE":
            raise AppError(
                code="CONTRACTOR_INACTIVE",
                message="Contractor organisation is not active.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        assoc = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=project_id,
            contractor_id=contractor_id,
        )
        if assoc is None or not assoc.is_active:
            raise AppError(
                code="CONTRACTOR_ASSOCIATION_INACTIVE",
                message="Contractor association with this project is not active.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

    def _resolve_eligible_engineer(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        engineer_user_id: uuid.UUID,
    ) -> User:
        user = self._user_repo.get_by_id(session, engineer_user_id)
        if user is None:
            raise AppError(
                code="ENGINEER_NOT_FOUND",
                message="Specified Field Engineer user was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not user.is_active:
            raise AppError(
                code="ENGINEER_USER_INACTIVE",
                message="Specified Field Engineer user account is inactive.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        memberships = self._membership_repo.list_active_for_user_project(
            session,
            user_id=engineer_user_id,
            project_id=project_id,
        )
        if not memberships:
            raise AppError(
                code="ENGINEER_NOT_PROJECT_MEMBER",
                message="Specified user does not hold an active membership in this project.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        membership = memberships[0]
        if membership.role.code != RoleCode.FIELD_ENGINEER.value:
            raise AppError(
                code="INVALID_ASSIGNEE_ROLE",
                message=(
                    "Only active users holding the FIELD_ENGINEER role may be assigned "
                    "to work packages."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        if membership.contractor_id != contractor_id:
            raise AppError(
                code="ENGINEER_CONTRACTOR_MISMATCH",
                message=(
                    "Assigned Field Engineer must belong to the same contractor as the "
                    "work package."
                ),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        return user

    def list_assignable_engineers(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        contractor_id: uuid.UUID | None = None,
    ) -> AssignableEngineersListResponse:
        """List active project Field Engineers within the caller's authorised scope."""
        effective_contractor_id: uuid.UUID | None = contractor_id
        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            sup_contractor_id = self._require_active_supervisor_contractor(session, auth=auth)
            if contractor_id is not None and contractor_id != sup_contractor_id:
                raise AppError(
                    code="CONTRACTOR_SCOPE_DENIED",
                    message=(
                        "You are not authorised to query assignable engineers for another "
                        "contractor."
                    ),
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            effective_contractor_id = sup_contractor_id
        elif auth.role_code != RoleCode.PROJECT_ADMINISTRATOR:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message=(
                    "Only PROJECT_ADMINISTRATOR or CONTRACTOR_SUPERVISOR users may "
                    "query assignable engineers."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        project = self._project_repo.get_by_id(session, auth.project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        items: list[AssignableEngineerRead] = []
        assoc_cache: dict[uuid.UUID, bool] = {}
        offset = 0
        page_size = 200
        while True:
            rows, total = self._membership_repo.list_for_project(
                session,
                project_id=auth.project_id,
                include_inactive=False,
                role_code=RoleCode.FIELD_ENGINEER,
                limit=page_size,
                offset=offset,
            )
            for row in rows:
                if (
                    not row.is_active
                    or row.user is None
                    or not row.user.is_active
                    or row.contractor_id is None
                    or row.contractor is None
                    or row.contractor.status != "ACTIVE"
                ):
                    continue
                if (
                    effective_contractor_id is not None
                    and row.contractor_id != effective_contractor_id
                ):
                    continue
                if row.contractor_id not in assoc_cache:
                    assoc = self._pc_repo.get_by_project_and_contractor(
                        session,
                        project_id=auth.project_id,
                        contractor_id=row.contractor_id,
                    )
                    assoc_cache[row.contractor_id] = bool(assoc is not None and assoc.is_active)
                if not assoc_cache[row.contractor_id]:
                    continue
                items.append(
                    AssignableEngineerRead(
                        user_id=row.user.id,
                        display_name=row.user.display_name,
                        email=row.user.email,
                        contractor_id=row.contractor.id,
                        contractor_name=row.contractor.name,
                    )
                )
            offset += len(rows)
            if not rows or offset >= total:
                break

        items.sort(
            key=lambda item: (
                item.contractor_name.lower(),
                item.display_name.lower(),
                item.email.lower(),
            )
        )
        return AssignableEngineersListResponse(items=items)

    def assign_engineer(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        payload: WorkPackageAssignEngineerRequest,
        request_id: str | None = None,
    ) -> WorkPackageAssignEngineerResponse:
        """Assign, reassign, or clear a Field Engineer under advisory lock and D4 state rules."""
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
        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            self._require_active_supervisor_contractor(session, auth=auth)
        elif auth.role_code != RoleCode.PROJECT_ADMINISTRATOR:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message=(
                    "Only PROJECT_ADMINISTRATOR or CONTRACTOR_SUPERVISOR users may assign "
                    "Field Engineers."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if auth.role_code == RoleCode.CONTRACTOR_SUPERVISOR:
            self._authz_service.enforce_contractor_scope(
                auth,
                resource_project_id=wp.project_id,
                resource_contractor_id=wp.contractor_id,
            )

        if wp.status in _TERMINAL_ASSIGNMENT_STATUSES:
            raise AppError(
                code="ASSIGNMENT_TERMINAL_STATE",
                message=(
                    f"Cannot change Field Engineer assignment for work package '{wp.title}' "
                    f"in terminal state '{wp.status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if wp.status in _LOCKED_EXECUTION_ASSIGNMENT_STATUSES:
            raise AppError(
                code="ASSIGNMENT_LOCKED_DURING_EXECUTION",
                message=(
                    f"Field Engineer assignment is locked while work package '{wp.title}' "
                    f"is in '{wp.status}' state."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        if wp.status == "REWORK_REQUIRED":
            if payload.assigned_engineer_id is None:
                raise AppError(
                    code="UNASSIGNMENT_PROHIBITED_AFTER_START",
                    message=(
                        "Cannot clear assigned Field Engineer after execution has started "
                        "(status 'REWORK_REQUIRED')."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            if not payload.reason:
                raise AppError(
                    code="REWORK_REASSIGNMENT_REASON_REQUIRED",
                    message=(
                        "A non-blank reason is required when reassigning a Field Engineer in "
                        "REWORK_REQUIRED state."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )

        resolved_engineer: User | None = None
        if payload.assigned_engineer_id is not None:
            if auth.role_code == RoleCode.PROJECT_ADMINISTRATOR:
                self._require_active_contractor_in_project(
                    session,
                    project_id=auth.project_id,
                    contractor_id=wp.contractor_id,
                )
            resolved_engineer = self._resolve_eligible_engineer(
                session,
                project_id=auth.project_id,
                contractor_id=wp.contractor_id,
                engineer_user_id=payload.assigned_engineer_id,
            )

        previous_engineer_id = wp.assigned_engineer_id
        previous_engineer_name = (
            wp.assigned_engineer.display_name if wp.assigned_engineer is not None else None
        )
        new_engineer_id = resolved_engineer.id if resolved_engineer is not None else None
        new_engineer_name = (
            resolved_engineer.display_name if resolved_engineer is not None else None
        )

        if previous_engineer_id == new_engineer_id:
            dto = self.to_work_package_dto(wp)
            session.rollback()
            return WorkPackageAssignEngineerResponse(
                work_package=dto,
                previous_assigned_engineer_id=previous_engineer_id,
                assigned_engineer_id=new_engineer_id,
                mutation_status="UNCHANGED",
            )

        now = utc_now()
        wp.assigned_engineer_id = new_engineer_id
        wp.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_ENGINEER_ASSIGNED",
            entity_type="work_package",
            entity_id=str(wp.id),
            request_id=request_id,
            details={
                "work_package_id": str(wp.id),
                "work_package_title": wp.title,
                "contractor_id": str(wp.contractor_id),
                "work_package_status": wp.status,
                "previous_assigned_engineer_id": (
                    str(previous_engineer_id) if previous_engineer_id is not None else None
                ),
                "previous_assigned_engineer_name": previous_engineer_name,
                "new_assigned_engineer_id": (
                    str(new_engineer_id) if new_engineer_id is not None else None
                ),
                "new_assigned_engineer_name": new_engineer_name,
                "reason": payload.reason,
                "assigned_at": now.isoformat(),
            },
        )
        session.commit()
        session.expire_all()

        loaded_wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=wp.id,
            project_id=auth.project_id,
        )
        if loaded_wp is None:
            raise AppError(
                code="INTERNAL_PERSISTENCE_ERROR",
                message="Failed to reload persisted work package.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return WorkPackageAssignEngineerResponse(
            work_package=self.to_work_package_dto(loaded_wp),
            previous_assigned_engineer_id=previous_engineer_id,
            assigned_engineer_id=new_engineer_id,
            mutation_status="UNASSIGNED" if new_engineer_id is None else "ASSIGNED",
        )
