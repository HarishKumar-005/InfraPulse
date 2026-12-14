"""Domain service for Quality Inspector human decisions and atomic state transitions."""
from __future__ import annotations

import uuid
from typing import cast

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_RESERVATION,
    acquire_project_advisory_lock,
)
from app.models.human_decision import HumanDecision
from app.repositories.audit_repository import AuditRepository
from app.repositories.dependency_repository import DependencyRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.human_decision_repository import HumanDecisionRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.dependency import WorkPackageReadinessSummary
from app.schemas.inspection import (
    HumanDecisionOutcome,
    HumanDecisionRead,
    HumanDecisionRequest,
    WorkPackageInspectionDecisionHistoryResponse,
    WorkPackageInspectionDecisionResponse,
)
from app.schemas.work_package import WorkPackageStatus
from app.services.authorization_service import AuthorizationService
from app.services.dependency_service import DependencyService
from app.services.evidence_service import resolve_submission_checklist_specs


class HumanInspectionService:
    """Enforces QUALITY_INSPECTOR-only decisions, atomic persistence, and readiness updates."""

    def __init__(
        self,
        *,
        work_package_repo: WorkPackageRepository | None = None,
        project_repo: ProjectRepository | None = None,
        evidence_repo: EvidenceRepository | None = None,
        decision_repo: HumanDecisionRepository | None = None,
        audit_repo: AuditRepository | None = None,
        dependency_service: DependencyService | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._decision_repo = decision_repo or HumanDecisionRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()
        self._dependency_service = dependency_service or DependencyService(
            dep_repo=DependencyRepository(),
            work_package_repo=self._work_package_repo,
            reservation_repo=ReservationRepository(),
            project_repo=self._project_repo,
            audit_repo=self._audit_repo,
            authz_service=self._authz_service,
        )

    @staticmethod
    def _coerce_wp_status(raw: str) -> WorkPackageStatus:
        return cast(WorkPackageStatus, raw)

    @staticmethod
    def _coerce_outcome(raw: str) -> HumanDecisionOutcome:
        return cast(HumanDecisionOutcome, raw)

    def _to_decision_dto(
        self,
        row: HumanDecision,
        *,
        fallback_inspector_name: str = "Quality Inspector",
    ) -> HumanDecisionRead:
        inspector_name = (
            row.inspector.display_name
            if getattr(row, "inspector", None) is not None
            else fallback_inspector_name
        )
        raw_evidence_ids = row.evidence_ids_json or []
        parsed_evidence_ids: list[uuid.UUID] = []
        for raw_id in raw_evidence_ids:
            try:
                parsed_evidence_ids.append(uuid.UUID(str(raw_id)))
            except ValueError:
                continue
        return HumanDecisionRead(
            id=row.id,
            work_package_id=row.work_package_id,
            submission_id=row.submission_id,
            inspector_id=row.inspector_id,
            inspector_name=inspector_name,
            decision=self._coerce_outcome(row.decision),
            comments=row.comments,
            rework_reasons=list(row.rework_reasons_json or []),
            evidence_ids=parsed_evidence_ids,
            decided_at=row.decided_at,
        )

    def list_decisions_for_work_package(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageInspectionDecisionHistoryResponse:
        """Return persisted human inspection decisions for an authorized project work package."""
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

        rows = self._decision_repo.list_for_work_package(session, work_package_id=wp.id)
        dtos = [self._to_decision_dto(row) for row in rows]
        return WorkPackageInspectionDecisionHistoryResponse(
            work_package_id=wp.id,
            project_id=wp.project_id,
            work_package_status=self._coerce_wp_status(wp.status),
            latest_decision=dtos[0] if dtos else None,
            decisions=dtos,
        )

    def record_decision(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
        payload: HumanDecisionRequest,
        request_id: str | None = None,
    ) -> WorkPackageInspectionDecisionResponse:
        """Record QUALITY_INSPECTOR decision, transition package, audit, and update readiness."""
        if (
            auth.role_code != RoleCode.QUALITY_INSPECTOR
            or not auth.has_permission(Permission.INSPECTION_DECIDE)
        ):
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Only an active QUALITY_INSPECTOR may record inspection decisions.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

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

        project = self._project_repo.get_by_id(session, auth.project_id, for_share=True)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; inspection decisions are disabled.",
                status_code=status.HTTP_409_CONFLICT,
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

        wp_id = wp.id
        wp_title = wp.title
        current_status = wp.status

        latest_sub = self._evidence_repo.get_latest_submission_for_work_package(
            session,
            work_package_id=wp_id,
            statuses=("SUBMITTED",),
            for_update=True,
        )

        # Idempotent retry handling only when the same inspector repeats the exact same
        # decision for the already-transitioned current submission cycle.
        if current_status in {"ACCEPTED", "REWORK_REQUIRED"}:
            existing = (
                self._decision_repo.get_by_submission_id(session, submission_id=latest_sub.id)
                if latest_sub is not None
                else self._decision_repo.get_latest_for_work_package(
                    session, work_package_id=wp_id
                )
            )
            requested_reasons = payload.rework_reasons or []
            if (
                existing is not None
                and current_status == payload.decision
                and existing.decision == payload.decision
                and existing.inspector_id == auth.user_id
                and existing.comments == payload.comments
                and list(existing.rework_reasons_json or []) == requested_reasons
            ):
                dto = self._to_decision_dto(
                    existing, fallback_inspector_name=auth.user_display_name
                )
                transitioned_at = wp.updated_at
                session.rollback()
                return WorkPackageInspectionDecisionResponse(
                    work_package_id=wp_id,
                    previous_status=self._coerce_wp_status(current_status),
                    status=self._coerce_wp_status(current_status),
                    transitioned_at=transitioned_at,
                    mutation_status="UNCHANGED",
                    human_decision=dto,
                    downstream_readiness_updated=[],
                )

            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Work package '{wp_title}' is already '{current_status}' and cannot "
                    f"accept a new '{payload.decision}' inspection decision."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if current_status != "UNDER_INSPECTION":
            session.rollback()
            raise AppError(
                code="INVALID_WORK_PACKAGE_TRANSITION",
                message=(
                    f"Cannot record inspection decision for work package '{wp_title}' from "
                    f"'{current_status}' state; expected 'UNDER_INSPECTION'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if latest_sub is None:
            session.rollback()
            raise AppError(
                code="EVIDENCE_SUBMISSION_REQUIRED",
                message=(
                    f"Work package '{wp_title}' has no submitted evidence package to inspect."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        # Verify submitted evidence references against the frozen submission checklist snapshot
        # (falling back to live project config only on pre-snapshot rows).
        # AI findings are never a prerequisite or blocker for human inspection.
        specs, _ = resolve_submission_checklist_specs(
            session,
            evidence_repo=self._evidence_repo,
            wp=wp,
            submission=latest_sub,
        )
        mandatory_specs = [spec for spec in specs if spec.is_required]
        if not mandatory_specs:
            session.rollback()
            raise AppError(
                code="CHECKLIST_NOT_CONFIGURED",
                message=(
                    "No active mandatory evidence requirements are configured for this activity."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        stored_items = self._evidence_repo.list_stored_evidence_for_submission(
            session,
            work_package_id=wp_id,
            submission_id=latest_sub.id,
        )
        satisfied_req_ids = {ev.requirement_id for ev in stored_items if ev.status == "STORED"}
        missing_reqs = [
            spec for spec in mandatory_specs if spec.requirement_id not in satisfied_req_ids
        ]
        if not stored_items or missing_reqs:
            session.rollback()
            raise AppError(
                code="EVIDENCE_CHECKLIST_INCOMPLETE",
                message=(
                    f"Work package '{wp_title}' lacks required stored evidence for inspection."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_for_sub = self._decision_repo.get_by_submission_id(
            session, submission_id=latest_sub.id
        )
        if existing_for_sub is not None:
            session.rollback()
            raise AppError(
                code="INSPECTION_DECISION_CONFLICT",
                message="An inspection decision has already been recorded for this submission.",
                status_code=status.HTTP_409_CONFLICT,
            )

        evidence_ids = [str(ev.id) for ev in stored_items]
        rework_reasons = list(payload.rework_reasons or [])
        now = utc_now()

        try:
            decision_row = self._decision_repo.create_decision(
                session,
                work_package_id=wp_id,
                submission_id=latest_sub.id,
                inspector_id=auth.user_id,
                decision=payload.decision,
                comments=payload.comments,
                rework_reasons=rework_reasons if rework_reasons else None,
                evidence_ids=evidence_ids,
                decided_at=now,
            )
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="INSPECTION_DECISION_CONFLICT",
                message="Inspection decision conflict detected for this submission.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        wp.status = payload.decision
        wp.updated_at = now
        session.flush()

        audit_action = (
            "HUMAN_INSPECTION_ACCEPTED"
            if payload.decision == "ACCEPTED"
            else "HUMAN_INSPECTION_REWORK_REQUIRED"
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action=audit_action,
            entity_type="work_package",
            entity_id=str(wp_id),
            request_id=request_id,
            occurred_at=now,
            details={
                "work_package_id": str(wp_id),
                "contractor_id": str(wp.contractor_id),
                "assigned_zone_mode": wp.assigned_zone_mode,
                "work_zone_id": str(wp.effective_zone_id),
                "human_decision_id": str(decision_row.id),
                "submission_id": str(latest_sub.id),
                "submission_number": latest_sub.submission_number,
                "decision": payload.decision,
                "comments": payload.comments,
                "rework_reasons": rework_reasons,
                "evidence_ids": evidence_ids,
                "previous_status": "UNDER_INSPECTION",
                "new_status": payload.decision,
                "decided_at": now.isoformat(),
            },
        )

        downstream_updated: list[WorkPackageReadinessSummary] = []
        if payload.decision == "ACCEPTED":
            downstream_updated = self._dependency_service.reevaluate_downstream_readiness(
                session,
                project_id=auth.project_id,
                predecessor_work_package_id=wp_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                request_id=request_id,
                trigger="HUMAN_INSPECTION_ACCEPTED",
                commit=False,
            )

        session.commit()

        return WorkPackageInspectionDecisionResponse(
            work_package_id=wp_id,
            previous_status="UNDER_INSPECTION",
            status=self._coerce_wp_status(payload.decision),
            transitioned_at=now,
            mutation_status="DECISION_RECORDED",
            human_decision=self._to_decision_dto(
                decision_row, fallback_inspector_name=auth.user_display_name
            ),
            downstream_readiness_updated=downstream_updated,
        )
