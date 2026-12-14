"""Server-authoritative field execution state machine service for WorkPackages."""
from __future__ import annotations

import uuid
from typing import cast

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.models.project import Project
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.dependency_repository import DependencyRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.dependency import BlockingPredecessorItem
from app.schemas.work_package import WorkPackageStatus, WorkPackageTransitionResponse
from app.services.authorization_service import AuthorizationService
from app.services.dependency_service import DependencyService


class WorkExecutionService:
    """Enforces field execution transitions with revalidated readiness and atomic audits."""

    def __init__(
        self,
        *,
        work_package_repo: WorkPackageRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
        project_repo: ProjectRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        audit_repo: AuditRepository | None = None,
        dependency_service: DependencyService | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._audit_repo = audit_repo or AuditRepository()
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
        return cast(WorkPackageStatus, raw)

    @staticmethod
    def _blocker_details(
        blockers: list[BlockingPredecessorItem],
    ) -> list[dict[str, str]]:
        return [
            {
                "code": "PREDECESSOR_NOT_ACCEPTED",
                "message": f"{b.title} [{b.status}]",
                "work_package_id": str(b.work_package_id),
                "title": b.title,
                "status": b.status,
            }
            for b in blockers
        ]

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
                message="Archived projects are read-only; execution transitions are disabled.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_active_field_engineer(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
    ) -> uuid.UUID:
        if auth.role_code != RoleCode.FIELD_ENGINEER or auth.contractor_id is None:
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Only an active assigned FIELD_ENGINEER may execute work packages.",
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

    def _lock_and_authorize_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackage:
        """Acquire project lock hierarchy (2001 -> 2002), lock WorkPackage, enforce scope."""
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
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        return wp

    def start_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        request_id: str | None = None,
    ) -> WorkPackageTransitionResponse:
        """Transition READY_TO_START -> IN_PROGRESS after full in-tx revalidation."""
        wp = self._lock_and_authorize_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
        )

        wp_id = wp.id
        wp_title = wp.title
        current_status = wp.status

        if current_status == "IN_PROGRESS":
            transitioned_at = wp.updated_at
            session.rollback()
            return WorkPackageTransitionResponse(
                work_package_id=wp_id,
                previous_status="IN_PROGRESS",
                status="IN_PROGRESS",
                transitioned_at=transitioned_at,
                mutation_status="UNCHANGED",
            )

        if current_status not in {"READY_TO_START", "BLOCKED", "RESERVED"}:
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot start work package '{wp_title}' from '{current_status}' state; "
                    "expected 'READY_TO_START'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if wp.assigned_zone_mode == "STATIC":
            if wp.static_zone is None or not wp.static_zone.is_active:
                zone_name = wp.effective_zone_name
                session.rollback()
                raise AppError(
                    code="STATIC_ZONE_INACTIVE",
                    message=(
                        f"Static zone '{zone_name}' is inactive and must be active "
                        "before starting field execution."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
        elif wp.work_zone is None or wp.work_zone.status != "ACTIVE":
            zone_status = wp.work_zone.status if wp.work_zone is not None else "MISSING"
            zone_name = wp.effective_zone_name
            session.rollback()
            raise AppError(
                code="WORK_ZONE_NOT_ACTIVE",
                message=(
                    f"Work zone '{zone_name}' is '{zone_status}' and must be ACTIVE "
                    "before starting field execution."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        confirmed_res = self._reservation_repo.get_confirmed_for_work_package(
            session,
            work_package_id=wp_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if confirmed_res is None:
            latest_res_status = self._reservation_repo.get_latest_status_for_work_package(
                session,
                work_package_id=wp_id,
            )
            session.rollback()
            if latest_res_status == "CANCELLED":
                raise AppError(
                    code="RESERVATION_CANCELLED",
                    message=(
                        f"Work package '{wp_title}' cannot start because its reservation "
                        "has been cancelled."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="RESERVATION_REQUIRED",
                message=(
                    f"Work package '{wp_title}' requires an active CONFIRMED reservation "
                    "before starting work."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if current_status in {"BLOCKED", "RESERVED"}:
            summary = self._dependency_service.compute_readiness_summary(
                session,
                work_package=wp,
            )
            blocker_details = self._blocker_details(summary.blocking_predecessors)
            blocker_count = len(summary.blocking_predecessors)
            session.rollback()
            if blocker_count > 0:
                raise AppError(
                    code="WORK_PACKAGE_NOT_READY",
                    message=(
                        f"Work package '{wp_title}' is blocked by "
                        f"{blocker_count} unaccepted prerequisite(s)."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                    details=blocker_details,
                )
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot start work package '{wp_title}' from '{current_status}' state; "
                    "expected 'READY_TO_START'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        previous_before_eval = current_status
        readiness = self._dependency_service.evaluate_work_package_readiness(
            session,
            work_package=wp,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            request_id=request_id,
            trigger="START_WORK_VALIDATION",
        )
        if (
            readiness.status != "READY_TO_START"
            or not readiness.is_ready
            or readiness.blocking_predecessors
        ):
            blocker_details = self._blocker_details(readiness.blocking_predecessors)
            blocker_count = len(readiness.blocking_predecessors)
            if wp.status != previous_before_eval:
                session.commit()
            else:
                session.rollback()
            raise AppError(
                code="WORK_PACKAGE_NOT_READY",
                message=(
                    f"Work package '{wp_title}' is not ready to start; "
                    f"{blocker_count} mandatory prerequisite(s) "
                    "are not yet ACCEPTED."
                ),
                status_code=status.HTTP_409_CONFLICT,
                details=blocker_details,
            )

        now = utc_now()
        previous_status = self._coerce_wp_status(wp.status)
        wp.status = "IN_PROGRESS"
        wp.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_STARTED",
            entity_type="work_package",
            entity_id=str(wp.id),
            request_id=request_id,
            details={
                "work_package_id": str(wp.id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": wp.assigned_zone_mode,
                "work_zone_id": str(wp.effective_zone_id),
                "reservation_id": str(confirmed_res.id),
                "previous_status": previous_status,
                "new_status": "IN_PROGRESS",
                "transitioned_at": now.isoformat(),
            },
        )
        session.commit()

        return WorkPackageTransitionResponse(
            work_package_id=wp.id,
            previous_status=previous_status,
            status="IN_PROGRESS",
            transitioned_at=now,
            mutation_status="STARTED",
        )

    def submit_for_evidence(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        request_id: str | None = None,
    ) -> WorkPackageTransitionResponse:
        """Transition IN_PROGRESS -> EVIDENCE_PENDING keeping reservation history intact."""
        wp = self._lock_and_authorize_package(
            session,
            auth=auth,
            work_package_id=work_package_id,
        )

        wp_id = wp.id
        wp_title = wp.title
        current_status = wp.status

        if current_status == "EVIDENCE_PENDING":
            transitioned_at = wp.updated_at
            session.rollback()
            return WorkPackageTransitionResponse(
                work_package_id=wp_id,
                previous_status="EVIDENCE_PENDING",
                status="EVIDENCE_PENDING",
                transitioned_at=transitioned_at,
                mutation_status="UNCHANGED",
            )

        if current_status != "IN_PROGRESS":
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot submit work package '{wp_title}' for evidence from "
                    f"'{current_status}' state; expected 'IN_PROGRESS'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        now = utc_now()
        previous_status = self._coerce_wp_status(wp.status)
        wp.status = "EVIDENCE_PENDING"
        wp.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_PACKAGE_SUBMITTED_FOR_EVIDENCE",
            entity_type="work_package",
            entity_id=str(wp.id),
            request_id=request_id,
            details={
                "work_package_id": str(wp.id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": wp.assigned_zone_mode,
                "work_zone_id": str(wp.effective_zone_id),
                "previous_status": previous_status,
                "new_status": "EVIDENCE_PENDING",
                "transitioned_at": now.isoformat(),
            },
        )
        session.commit()

        return WorkPackageTransitionResponse(
            work_package_id=wp.id,
            previous_status=previous_status,
            status="EVIDENCE_PENDING",
            transitioned_at=now,
            mutation_status="SUBMITTED_FOR_EVIDENCE",
        )
