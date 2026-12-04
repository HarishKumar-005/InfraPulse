"""Project-scoped membership administration endpoints (/projects/{project_id}/memberships)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.dependencies import (
    get_db_session,
    get_membership_service,
    get_request_id,
    require_project_permission,
)
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.schemas.membership import (
    AssignableContractorSummary,
    AssignableUserSummary,
    MembershipAssignRequest,
    MembershipListResponse,
    MembershipRead,
    MembershipUpdateRequest,
)
from app.services.membership_service import MembershipService

router = APIRouter(
    prefix="/projects/{project_id}/memberships",
    tags=["memberships"],
)


@router.get(
    "",
    response_model=MembershipListResponse,
    status_code=status.HTTP_200_OK,
    summary="List project role memberships (PROJECT_ADMINISTRATOR only)",
)
def list_project_memberships(
    project_id: Annotated[uuid.UUID, Path()],
    _auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_READ)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    include_inactive: Annotated[bool, Query()] = True,
    role_code: Annotated[RoleCode | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MembershipListResponse:
    return service.list_memberships(
        db,
        project_id=project_id,
        include_inactive=include_inactive,
        role_code=role_code,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/assignable-users",
    response_model=list[AssignableUserSummary],
    status_code=status.HTTP_200_OK,
    summary="List active provisioned users selectable for project assignment",
)
def list_assignable_users(
    _auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[AssignableUserSummary]:
    users = service.list_assignable_users(db, search=search, limit=limit)
    return [AssignableUserSummary.model_validate(user) for user in users]


@router.get(
    "/assignable-contractors",
    response_model=list[AssignableContractorSummary],
    status_code=status.HTTP_200_OK,
    summary="List active contractor organisations selectable for contractor-scoped roles",
)
def list_assignable_contractors(
    project_id: Annotated[uuid.UUID, Path()],
    _auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[AssignableContractorSummary]:
    contractors = service.list_assignable_contractors(
        db,
        project_id=project_id,
        limit=limit,
    )
    return [AssignableContractorSummary.model_validate(c) for c in contractors]


@router.post(
    "",
    response_model=MembershipRead,
    status_code=status.HTTP_201_CREATED,
    summary="Assign an existing user to a project role or reactivate a prior membership",
)
def assign_project_membership(
    project_id: Annotated[uuid.UUID, Path()],
    payload: MembershipAssignRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
    response: Response,
) -> MembershipRead:
    membership, created_new = service.assign_membership(
        db,
        project_id=project_id,
        payload=payload,
        actor_auth=auth,
        request_id=request_id,
    )
    response.status_code = (
        status.HTTP_201_CREATED if created_new else status.HTTP_200_OK
    )
    return membership


@router.patch(
    "/{membership_id}",
    response_model=MembershipRead,
    status_code=status.HTTP_200_OK,
    summary="Update role, contractor association, or active status of a project membership",
)
def update_project_membership(
    project_id: Annotated[uuid.UUID, Path()],
    membership_id: Annotated[uuid.UUID, Path()],
    payload: MembershipUpdateRequest,
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> MembershipRead:
    return service.update_membership(
        db,
        project_id=project_id,
        membership_id=membership_id,
        payload=payload,
        actor_auth=auth,
        request_id=request_id,
    )


@router.delete(
    "/{membership_id}",
    response_model=MembershipRead,
    status_code=status.HTTP_200_OK,
    summary="Soft-deactivate a project membership while retaining audit history",
)
def deactivate_project_membership(
    project_id: Annotated[uuid.UUID, Path()],
    membership_id: Annotated[uuid.UUID, Path()],
    auth: Annotated[
        ProjectAuthContext,
        Depends(require_project_permission(Permission.MEMBERSHIP_MANAGE)),
    ],
    db: Annotated[Session, Depends(get_db_session)],
    service: Annotated[MembershipService, Depends(get_membership_service)],
    request_id: Annotated[str | None, Depends(get_request_id)],
) -> MembershipRead:
    return service.deactivate_membership(
        db,
        project_id=project_id,
        membership_id=membership_id,
        actor_auth=auth,
        request_id=request_id,
    )
