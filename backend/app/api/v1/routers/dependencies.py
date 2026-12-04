"""Project-scoped task-dependency DAG configuration and readiness endpoints."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_dependency_service,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext
from app.schemas.dependency import (
    TaskDependencyCreateRequest,
    TaskDependencyDeleteResponse,
    TaskDependencyMutationResponse,
    WorkPackageDependenciesResponse,
    WorkPackageImpactGraphResponse,
    WorkPackageReadinessDetailResponse,
)
from app.services.dependency_service import DependencyService

router = APIRouter(
    prefix="/projects/{project_id}/work-packages",
    tags=["dependencies"],
)


@router.get(
    "/{work_package_id}/readiness",
    response_model=WorkPackageReadinessDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Read persisted readiness and blocking prerequisites for a work package",
)
def get_work_package_readiness(
    work_package_id: uuid.UUID,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DependencyService, Depends(get_dependency_service)],
) -> WorkPackageReadinessDetailResponse:
    return service.get_work_package_readiness(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.get(
    "/{work_package_id}/impact-graph",
    response_model=WorkPackageImpactGraphResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect complete project-scoped upstream/downstream dependency impact graph",
)
def get_work_package_impact_graph(
    work_package_id: uuid.UUID,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DependencyService, Depends(get_dependency_service)],
) -> WorkPackageImpactGraphResponse:
    return service.get_work_package_impact_graph(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.get(
    "/{work_package_id}/dependencies",
    response_model=WorkPackageDependenciesResponse,
    status_code=status.HTTP_200_OK,
    summary="Inspect predecessor/successor dependency edges and readiness for a work package",
)
def get_work_package_dependencies(
    work_package_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.WORK_PACKAGE_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DependencyService, Depends(get_dependency_service)],
) -> WorkPackageDependenciesResponse:
    return service.get_work_package_dependencies(
        db,
        auth=auth,
        work_package_id=work_package_id,
    )


@router.post(
    "/{successor_id}/dependencies",
    response_model=TaskDependencyMutationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a directed prerequisite dependency edge (PROJECT_ADMINISTRATOR only)",
)
def create_task_dependency(
    successor_id: Annotated[uuid.UUID, Path()],
    payload: TaskDependencyCreateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DependencyService, Depends(get_dependency_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> TaskDependencyMutationResponse:
    return service.add_dependency(
        db,
        auth=auth,
        successor_id=successor_id,
        payload=payload,
        request_id=request_id,
    )


@router.delete(
    "/{successor_id}/dependencies/{predecessor_id}",
    response_model=TaskDependencyDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Remove a directed prerequisite dependency edge and re-evaluate readiness (PA only)",
)
def delete_task_dependency(
    successor_id: Annotated[uuid.UUID, Path()],
    predecessor_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.PROJECT_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[DependencyService, Depends(get_dependency_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> TaskDependencyDeleteResponse:
    return service.remove_dependency(
        db,
        auth=auth,
        successor_id=successor_id,
        predecessor_id=predecessor_id,
        request_id=request_id,
    )
