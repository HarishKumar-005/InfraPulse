"""Pydantic DTOs for task dependencies, DAG checks, and readiness evaluation."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.schemas.work_package import ReservationStatus, WorkPackageStatus


class TaskDependencyCreateRequest(BaseModel):
    """Payload to create a directed prerequisite edge predecessor -> successor."""

    model_config = ConfigDict(extra="forbid")

    predecessor_work_package_id: uuid.UUID
    is_mandatory: bool = True


class DependencyEdgeNodeRead(BaseModel):
    """Linked predecessor or successor work-package summary in dependency responses."""

    dependency_id: uuid.UUID
    predecessor_work_package_id: uuid.UUID
    successor_work_package_id: uuid.UUID
    is_mandatory: bool
    created_by: uuid.UUID
    created_at: datetime
    related_work_package_id: uuid.UUID
    related_work_package_title: str
    related_work_package_status: WorkPackageStatus
    related_contractor_id: uuid.UUID
    related_contractor_name: str


class BlockingPredecessorItem(BaseModel):
    """Mandatory predecessor currently preventing READY_TO_START."""

    work_package_id: uuid.UUID
    title: str
    status: WorkPackageStatus


class WorkPackageReadinessSummary(BaseModel):
    """Backend-computed readiness state for a project work package."""

    work_package_id: uuid.UUID
    status: WorkPackageStatus
    is_ready: bool
    has_confirmed_reservation: bool
    total_predecessors: int
    accepted_predecessors: int
    blocking_predecessors: list[BlockingPredecessorItem]


class WorkPackageDependenciesResponse(BaseModel):
    """Predecessors, successors, and computed readiness for one work package."""

    work_package_id: uuid.UUID
    project_id: uuid.UUID
    readiness: WorkPackageReadinessSummary
    predecessors: list[DependencyEdgeNodeRead]
    successors: list[DependencyEdgeNodeRead]


class TaskDependencyMutationResponse(BaseModel):
    """Response returned after adding a directed task dependency edge."""

    dependency: DependencyEdgeNodeRead
    readiness: WorkPackageReadinessSummary


class TaskDependencyDeleteResponse(BaseModel):
    """Confirmation payload after removing a directed dependency edge."""

    dependency_id: uuid.UUID
    project_id: uuid.UUID
    predecessor_work_package_id: uuid.UUID
    successor_work_package_id: uuid.UUID
    deleted: bool = True
    readiness: WorkPackageReadinessSummary


class WorkPackageReadinessDetailResponse(BaseModel):
    """Dedicated read-only readiness and consistency inspection payload."""

    work_package_id: uuid.UUID
    work_package_status: WorkPackageStatus
    reservation_status: ReservationStatus | None
    is_ready: bool
    has_confirmed_reservation: bool
    predecessor_count: int
    accepted_predecessor_count: int
    blocking_predecessors: list[BlockingPredecessorItem]
    calculated_status: WorkPackageStatus
    is_status_consistent: bool
    inconsistency_reason: str | None = None


class ImpactGraphNodeRead(BaseModel):
    """Work-package vertex in a project-scoped dependency impact graph."""

    work_package_id: uuid.UUID
    title: str
    status: WorkPackageStatus
    relation: Literal["ROOT", "ANCESTOR", "DESCENDANT"]
    contractor_id: uuid.UUID
    contractor_name: str
    assigned_zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC"
    work_zone_id: uuid.UUID
    planned_start_at: datetime
    planned_end_at: datetime


class ImpactGraphEdgeRead(BaseModel):
    """Directed dependency edge predecessor -> successor in an impact graph."""

    predecessor_work_package_id: uuid.UUID
    successor_work_package_id: uuid.UUID
    is_mandatory: bool


class ImpactGraphSummary(BaseModel):
    """Reachable upstream and downstream node counts excluding the root."""

    ancestor_count: int
    descendant_count: int


class WorkPackageImpactGraphResponse(BaseModel):
    """Complete read-only transitive dependency impact graph around root_work_package_id."""

    root_work_package_id: uuid.UUID
    nodes: list[ImpactGraphNodeRead]
    edges: list[ImpactGraphEdgeRead]
    summary: ImpactGraphSummary
