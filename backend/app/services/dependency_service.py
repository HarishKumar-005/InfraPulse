"""Directed acyclic task dependency management and readiness evaluation service."""
from __future__ import annotations

import uuid
from typing import cast

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import PROJECT_WIDE_ROLES, ProjectAuthContext
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_DEPENDENCY, acquire_project_advisory_lock
from app.models.project import Project
from app.models.task_dependency import TaskDependency
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.dependency_repository import DependencyRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.schemas.dependency import (
    BlockingPredecessorItem,
    DependencyEdgeNodeRead,
    ImpactGraphEdgeRead,
    ImpactGraphNodeRead,
    ImpactGraphSummary,
    TaskDependencyCreateRequest,
    TaskDependencyDeleteResponse,
    TaskDependencyMutationResponse,
    WorkPackageDependenciesResponse,
    WorkPackageImpactGraphResponse,
    WorkPackageReadinessDetailResponse,
    WorkPackageReadinessSummary,
)
from app.schemas.work_package import ReservationStatus, WorkPackageStatus
from app.services.authorization_service import AuthorizationService

READINESS_MANAGED_STATUSES: frozenset[str] = frozenset(
    {"RESERVED", "BLOCKED", "READY_TO_START"}
)


class DependencyService:
    """Enforces project DAG acyclicity, predecessor acceptance gates, and audit atomicity."""

    def __init__(
        self,
        *,
        dep_repo: DependencyRepository | None = None,
        work_package_repo: WorkPackageRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._dep_repo = dep_repo or DependencyRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()

    @staticmethod
    def _coerce_wp_status(raw: str) -> WorkPackageStatus:
        return cast(WorkPackageStatus, raw)

    @classmethod
    def to_predecessor_node_dto(cls, edge: TaskDependency) -> DependencyEdgeNodeRead:
        pred = edge.predecessor
        return DependencyEdgeNodeRead(
            dependency_id=edge.id,
            predecessor_work_package_id=edge.predecessor_work_package_id,
            successor_work_package_id=edge.successor_work_package_id,
            is_mandatory=edge.is_mandatory,
            created_by=edge.created_by,
            created_at=edge.created_at,
            related_work_package_id=pred.id,
            related_work_package_title=pred.title,
            related_work_package_status=cls._coerce_wp_status(pred.status),
            related_contractor_id=pred.contractor_id,
            related_contractor_name=pred.contractor.name,
        )

    @classmethod
    def to_successor_node_dto(cls, edge: TaskDependency) -> DependencyEdgeNodeRead:
        succ = edge.successor
        return DependencyEdgeNodeRead(
            dependency_id=edge.id,
            predecessor_work_package_id=edge.predecessor_work_package_id,
            successor_work_package_id=edge.successor_work_package_id,
            is_mandatory=edge.is_mandatory,
            created_by=edge.created_by,
            created_at=edge.created_at,
            related_work_package_id=succ.id,
            related_work_package_title=succ.title,
            related_work_package_status=cls._coerce_wp_status(succ.status),
            related_contractor_id=succ.contractor_id,
            related_contractor_name=succ.contractor.name,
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
                message="Archived projects are read-only; task dependencies cannot change.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_work_package_in_project(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> WorkPackage:
        wp = self._work_package_repo.get_by_id_in_project(
            session,
            work_package_id=work_package_id,
            project_id=project_id,
            for_update=for_update,
        )
        if wp is None:
            raise AppError(
                code="WORK_PACKAGE_NOT_FOUND",
                message="Work package was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return wp

    def compute_readiness_summary(
        self,
        session: Session,
        *,
        work_package: WorkPackage,
        predecessor_edges: list[TaskDependency] | None = None,
    ) -> WorkPackageReadinessSummary:
        """Compute current persisted readiness facts without mutating state."""
        edges = (
            predecessor_edges
            if predecessor_edges is not None
            else self._dep_repo.list_predecessors_for_package(
                session, work_package_id=work_package.id
            )
        )
        has_confirmed_res = self._reservation_repo.has_confirmed_reservation(
            session, work_package_id=work_package.id
        )
        mandatory_preds = [edge.predecessor for edge in edges if edge.is_mandatory]
        accepted_count = sum(1 for pred in mandatory_preds if pred.status == "ACCEPTED")
        blocking = [
            BlockingPredecessorItem(
                work_package_id=pred.id,
                title=pred.title,
                status=self._coerce_wp_status(pred.status),
            )
            for pred in mandatory_preds
            if pred.status != "ACCEPTED"
        ]
        return WorkPackageReadinessSummary(
            work_package_id=work_package.id,
            status=self._coerce_wp_status(work_package.status),
            is_ready=work_package.status == "READY_TO_START" and has_confirmed_res,
            has_confirmed_reservation=has_confirmed_res,
            total_predecessors=len(mandatory_preds),
            accepted_predecessors=accepted_count,
            blocking_predecessors=blocking,
        )

    def evaluate_work_package_readiness(
        self,
        session: Session,
        *,
        work_package: WorkPackage,
        actor_user_id: uuid.UUID | None,
        actor_role_code: str | None,
        request_id: str | None,
        trigger: str,
    ) -> WorkPackageReadinessSummary:
        """Reconcile RESERVED/BLOCKED/READY_TO_START with reservation & ACCEPTED predecessors.

        Leaves pre-reservation (DRAFT/REQUESTED) and execution/post-execution
        (IN_PROGRESS, EVIDENCE_PENDING, UNDER_INSPECTION, REWORK_REQUIRED,
        ACCEPTED, CANCELLED) work packages unchanged. Only emits readiness audit
        events when work_package.status actually changes.
        """
        summary = self.compute_readiness_summary(session, work_package=work_package)
        if (
            work_package.status in READINESS_MANAGED_STATUSES
            and summary.has_confirmed_reservation
        ):
            target_status: WorkPackageStatus = (
                "READY_TO_START" if not summary.blocking_predecessors else "BLOCKED"
            )
            if work_package.status != target_status:
                previous_status = work_package.status
                work_package.status = target_status
                work_package.updated_at = utc_now()
                session.flush()

                action = (
                    "WORK_PACKAGE_READY_TO_START"
                    if target_status == "READY_TO_START"
                    else "WORK_PACKAGE_READINESS_BLOCKED"
                )
                self._audit_repo.create_event(
                    session,
                    project_id=work_package.project_id,
                    actor_user_id=actor_user_id,
                    actor_role_code=actor_role_code,
                    action=action,
                    entity_type="work_package",
                    entity_id=str(work_package.id),
                    request_id=request_id,
                    details={
                        "work_package_id": str(work_package.id),
                        "contractor_id": str(work_package.contractor_id),
                        "previous_status": previous_status,
                        "new_status": target_status,
                        "trigger": trigger,
                        "total_predecessors": summary.total_predecessors,
                        "accepted_predecessors": summary.accepted_predecessors,
                        "blocking_predecessor_ids": [
                            str(item.work_package_id)
                            for item in summary.blocking_predecessors
                        ],
                    },
                )
                return WorkPackageReadinessSummary(
                    work_package_id=summary.work_package_id,
                    status=target_status,
                    is_ready=target_status == "READY_TO_START",
                    has_confirmed_reservation=summary.has_confirmed_reservation,
                    total_predecessors=summary.total_predecessors,
                    accepted_predecessors=summary.accepted_predecessors,
                    blocking_predecessors=summary.blocking_predecessors,
                )
        return summary

    def get_work_package_dependencies(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageDependenciesResponse:
        wp = self._require_work_package_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
        )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        pred_edges = self._dep_repo.list_predecessors_for_package(
            session, work_package_id=wp.id
        )
        succ_edges = self._dep_repo.list_successors_for_package(
            session, work_package_id=wp.id
        )
        readiness = self.compute_readiness_summary(
            session,
            work_package=wp,
            predecessor_edges=pred_edges,
        )
        return WorkPackageDependenciesResponse(
            work_package_id=wp.id,
            project_id=wp.project_id,
            readiness=readiness,
            predecessors=[self.to_predecessor_node_dto(edge) for edge in pred_edges],
            successors=[self.to_successor_node_dto(edge) for edge in succ_edges],
        )

    def get_work_package_readiness(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageReadinessDetailResponse:
        """Read current persisted readiness without mutating work packages or audit state."""
        wp = self._require_work_package_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
        )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        summary = self.compute_readiness_summary(session, work_package=wp)
        latest_res_status = self._reservation_repo.get_latest_status_for_work_package(
            session, work_package_id=wp.id
        )
        reservation_status: ReservationStatus | None = (
            cast(ReservationStatus, latest_res_status) if latest_res_status is not None else None
        )

        calculated_status: WorkPackageStatus = self._coerce_wp_status(wp.status)
        is_consistent = True
        inconsistency_reason: str | None = None

        if wp.status in READINESS_MANAGED_STATUSES:
            if summary.has_confirmed_reservation:
                calculated_status = (
                    "READY_TO_START" if not summary.blocking_predecessors else "BLOCKED"
                )
                if wp.status != calculated_status:
                    is_consistent = False
                    inconsistency_reason = (
                        f"Persisted status '{wp.status}' disagrees with calculated "
                        f"readiness '{calculated_status}'."
                    )
            else:
                calculated_status = "REQUESTED"
                is_consistent = False
                inconsistency_reason = (
                    f"Persisted status '{wp.status}' requires a CONFIRMED reservation, "
                    "but none is active."
                )
        elif wp.status in {"DRAFT", "REQUESTED"} and summary.has_confirmed_reservation:
            calculated_status = (
                "READY_TO_START" if not summary.blocking_predecessors else "BLOCKED"
            )
            is_consistent = False
            inconsistency_reason = (
                f"Persisted status '{wp.status}' conflicts with an active CONFIRMED "
                f"reservation (calculated '{calculated_status}')."
            )
        elif wp.status == "CANCELLED" and summary.has_confirmed_reservation:
            is_consistent = False
            inconsistency_reason = (
                "Cancelled work package still holds an active CONFIRMED reservation."
            )

        return WorkPackageReadinessDetailResponse(
            work_package_id=wp.id,
            work_package_status=self._coerce_wp_status(wp.status),
            reservation_status=reservation_status,
            is_ready=summary.is_ready,
            has_confirmed_reservation=summary.has_confirmed_reservation,
            predecessor_count=summary.total_predecessors,
            accepted_predecessor_count=summary.accepted_predecessors,
            blocking_predecessors=summary.blocking_predecessors,
            calculated_status=calculated_status,
            is_status_consistent=is_consistent,
            inconsistency_reason=inconsistency_reason,
        )

    def get_work_package_impact_graph(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        work_package_id: uuid.UUID,
    ) -> WorkPackageImpactGraphResponse:
        """Return complete project-scoped upstream/downstream impact graph without leaking scope."""
        root_wp = self._require_work_package_in_project(
            session,
            work_package_id=work_package_id,
            project_id=auth.project_id,
        )
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=root_wp.project_id,
            resource_contractor_id=root_wp.contractor_id,
            resource_assigned_engineer_id=root_wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )

        ancestor_ids, descendant_ids, nodes, edges = self._dep_repo.get_impact_graph(
            session,
            project_id=auth.project_id,
            root_work_package_id=root_wp.id,
        )

        if auth.role_code not in PROJECT_WIDE_ROLES:
            for node in nodes:
                self._authz_service.enforce_contractor_scope(
                    auth,
                    resource_project_id=node.project_id,
                    resource_contractor_id=node.contractor_id,
                    resource_assigned_engineer_id=node.assigned_engineer_id,
                    require_engineer_assignment=True,
                )

        node_dtos = [
            ImpactGraphNodeRead(
                work_package_id=node.id,
                title=node.title,
                status=self._coerce_wp_status(node.status),
                relation=(
                    "ROOT"
                    if node.id == root_wp.id
                    else "ANCESTOR"
                    if node.id in ancestor_ids
                    else "DESCENDANT"
                ),
                contractor_id=node.contractor_id,
                contractor_name=node.contractor.name,
                assigned_zone_mode=(
                    "STATIC" if node.assigned_zone_mode == "STATIC" else "DYNAMIC"
                ),
                work_zone_id=node.effective_zone_id,
                planned_start_at=node.planned_start_at,
                planned_end_at=node.planned_end_at,
            )
            for node in nodes
        ]
        edge_dtos = [
            ImpactGraphEdgeRead(
                predecessor_work_package_id=edge.predecessor_work_package_id,
                successor_work_package_id=edge.successor_work_package_id,
                is_mandatory=edge.is_mandatory,
            )
            for edge in edges
        ]
        return WorkPackageImpactGraphResponse(
            root_work_package_id=root_wp.id,
            nodes=node_dtos,
            edges=edge_dtos,
            summary=ImpactGraphSummary(
                ancestor_count=len(ancestor_ids),
                descendant_count=len(descendant_ids),
            ),
        )

    def add_dependency(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        successor_id: uuid.UUID,
        payload: TaskDependencyCreateRequest,
        request_id: str | None = None,
    ) -> TaskDependencyMutationResponse:
        """Atomically validate DAG acyclicity, create edge, re-evaluate readiness, and audit."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        predecessor_id = payload.predecessor_work_package_id
        if predecessor_id == successor_id:
            self._require_work_package_in_project(
                session,
                work_package_id=successor_id,
                project_id=auth.project_id,
            )
            raise AppError(
                code="SELF_DEPENDENCY_NOT_ALLOWED",
                message="A work package cannot depend on itself.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        # Acquire row locks in deterministic UUID order alongside the project advisory lock.
        low_id, high_id = sorted((predecessor_id, successor_id))
        low_wp = self._require_work_package_in_project(
            session,
            work_package_id=low_id,
            project_id=auth.project_id,
            for_update=True,
        )
        high_wp = self._require_work_package_in_project(
            session,
            work_package_id=high_id,
            project_id=auth.project_id,
            for_update=True,
        )
        predecessor = low_wp if low_wp.id == predecessor_id else high_wp
        successor = low_wp if low_wp.id == successor_id else high_wp

        existing = self._dep_repo.get_edge(
            session,
            predecessor_work_package_id=predecessor.id,
            successor_work_package_id=successor.id,
        )
        if existing is not None:
            raise AppError(
                code="DUPLICATE_DEPENDENCY",
                message="This dependency edge already exists for the specified work packages.",
                status_code=status.HTTP_409_CONFLICT,
            )

        if self._dep_repo.path_exists(
            session,
            project_id=auth.project_id,
            start_work_package_id=successor.id,
            target_work_package_id=predecessor.id,
        ):
            raise AppError(
                code="DEPENDENCY_CYCLE_DETECTED",
                message=(
                    "Adding this dependency would introduce a cycle in the project "
                    "dependency graph."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            edge = self._dep_repo.create_edge(
                session,
                predecessor_work_package_id=predecessor.id,
                successor_work_package_id=successor.id,
                is_mandatory=payload.is_mandatory,
                created_by=auth.user_id,
            )
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="DUPLICATE_DEPENDENCY",
                message="Dependency edge violates uniqueness or self-dependency constraint.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="TASK_DEPENDENCY_CREATED",
            entity_type="task_dependency",
            entity_id=str(edge.id),
            request_id=request_id,
            details={
                "predecessor_work_package_id": str(predecessor.id),
                "predecessor_title": predecessor.title,
                "predecessor_status": predecessor.status,
                "successor_work_package_id": str(successor.id),
                "successor_title": successor.title,
                "is_mandatory": payload.is_mandatory,
            },
        )

        readiness = self.evaluate_work_package_readiness(
            session,
            work_package=successor,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            request_id=request_id,
            trigger="TASK_DEPENDENCY_CREATED",
        )
        session.commit()

        loaded_edges = self._dep_repo.list_predecessors_for_package(
            session, work_package_id=successor.id
        )
        created_edge = next((item for item in loaded_edges if item.id == edge.id), None)
        if created_edge is None:
            raise AppError(
                code="INTERNAL_PERSISTENCE_ERROR",
                message="Failed to reload persisted task dependency edge.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return TaskDependencyMutationResponse(
            dependency=self.to_predecessor_node_dto(created_edge),
            readiness=readiness,
        )

    def remove_dependency(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        successor_id: uuid.UUID,
        predecessor_id: uuid.UUID,
        request_id: str | None = None,
    ) -> TaskDependencyDeleteResponse:
        """Delete a directed edge, re-evaluate successor readiness, and audit atomically."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        successor = self._require_work_package_in_project(
            session,
            work_package_id=successor_id,
            project_id=auth.project_id,
            for_update=True,
        )
        predecessor = self._require_work_package_in_project(
            session,
            work_package_id=predecessor_id,
            project_id=auth.project_id,
        )

        edge = self._dep_repo.get_edge(
            session,
            predecessor_work_package_id=predecessor.id,
            successor_work_package_id=successor.id,
        )
        if edge is None:
            raise AppError(
                code="TASK_DEPENDENCY_NOT_FOUND",
                message="Specified dependency edge was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        deleted_id = edge.id
        is_mandatory = edge.is_mandatory
        self._dep_repo.delete_edge(session, edge)
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="TASK_DEPENDENCY_DELETED",
            entity_type="task_dependency",
            entity_id=str(deleted_id),
            request_id=request_id,
            details={
                "predecessor_work_package_id": str(predecessor.id),
                "successor_work_package_id": str(successor.id),
                "is_mandatory": is_mandatory,
            },
        )

        readiness = self.evaluate_work_package_readiness(
            session,
            work_package=successor,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            request_id=request_id,
            trigger="TASK_DEPENDENCY_DELETED",
        )
        session.commit()

        return TaskDependencyDeleteResponse(
            dependency_id=deleted_id,
            project_id=auth.project_id,
            predecessor_work_package_id=predecessor.id,
            successor_work_package_id=successor.id,
            deleted=True,
            readiness=readiness,
        )

    def reevaluate_downstream_readiness(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        predecessor_work_package_id: uuid.UUID,
        actor_user_id: uuid.UUID | None = None,
        actor_role_code: str | None = None,
        request_id: str | None = None,
        trigger: str = "PREDECESSOR_STATUS_CHANGED",
        commit: bool = False,
    ) -> list[WorkPackageReadinessSummary]:
        """Re-evaluate readiness of direct successors after predecessor state changes (ACCEPTED).

        Callers that lock or flush a predecessor ``WorkPackage`` earlier in the same
        transaction must acquire ``LOCK_NAMESPACE_DEPENDENCY`` before acquiring
        ``WorkPackage`` row locks to preserve strict lock hierarchy.
        """
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_DEPENDENCY,
            project_id=project_id,
        )
        session.flush()

        pred_wp = self._require_work_package_in_project(
            session,
            work_package_id=predecessor_work_package_id,
            project_id=project_id,
        )
        session.refresh(pred_wp)
        outgoing_edges = self._dep_repo.list_successors_for_package(
            session, work_package_id=predecessor_work_package_id
        )

        successor_ids = sorted(
            {
                edge.successor_work_package_id
                for edge in outgoing_edges
                if edge.successor.project_id == project_id
            }
        )
        results: list[WorkPackageReadinessSummary] = []
        for successor_id in successor_ids:
            successor = self._require_work_package_in_project(
                session,
                work_package_id=successor_id,
                project_id=project_id,
                for_update=True,
            )
            session.refresh(successor)
            results.append(
                self.evaluate_work_package_readiness(
                    session,
                    work_package=successor,
                    actor_user_id=actor_user_id,
                    actor_role_code=actor_role_code,
                    request_id=request_id,
                    trigger=trigger,
                )
            )

        if commit:
            session.commit()
        return results
