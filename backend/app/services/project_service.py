"""Project lifecycle, controlled bootstrap, metadata updates, and archiving service."""
from __future__ import annotations

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext, RoleCode, parse_role_code
from app.core.security import normalize_email
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_MEMBERSHIP, acquire_project_advisory_lock
from app.models.project import Project
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.user_repository import UserRepository
from app.schemas.project import (
    ProjectDetailResponse,
    ProjectListResponse,
    ProjectStatus,
    ProjectSummary,
    ProjectUpdateRequest,
)


class ProjectService:
    """Coordinates project queries, updates, archival, and atomic CLI bootstrap."""

    def __init__(
        self,
        *,
        project_repo: ProjectRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._project_repo = project_repo or ProjectRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()

    def list_accessible_projects(
        self,
        session: Session,
        *,
        user: User,
        status_filter: ProjectStatus | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> ProjectListResponse:
        rows, total = self._project_repo.list_for_user(
            session,
            user_id=user.id,
            status_filter=status_filter,
            limit=limit,
            offset=offset,
        )
        items = [
            ProjectSummary(
                id=project.id,
                name=project.name,
                description=project.description,
                status="ARCHIVED" if project.status == "ARCHIVED" else "ACTIVE",
                my_role_code=parse_role_code(role_code),
                active_contractor_count=contractor_count,
                created_at=project.created_at,
                updated_at=project.updated_at,
            )
            for project, role_code, contractor_count in rows
        ]
        return ProjectListResponse(items=items, total=total, limit=limit, offset=offset)

    def get_project_detail(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
    ) -> ProjectDetailResponse:
        project = self._project_repo.get_by_id(session, auth.project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        contractor_count = self._project_repo.count_active_contractors(
            session, project_id=project.id
        )
        member_count = (
            self._project_repo.count_active_members(session, project_id=project.id)
            if auth.has_permission(Permission.MEMBERSHIP_READ)
            else None
        )
        return ProjectDetailResponse(
            id=project.id,
            name=project.name,
            description=project.description,
            status="ARCHIVED" if project.status == "ARCHIVED" else "ACTIVE",
            created_by=project.created_by,
            my_role_code=auth.role_code,
            my_contractor_id=auth.contractor_id,
            my_permissions=sorted(p.value for p in auth.permissions),
            active_contractor_count=contractor_count,
            active_member_count=member_count,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )

    def update_project(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: ProjectUpdateRequest,
        request_id: str | None = None,
    ) -> ProjectDetailResponse:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=auth.project_id,
        )
        session.expire_all()

        project = self._project_repo.get_by_id(session, auth.project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only and cannot be updated.",
                status_code=status.HTTP_409_CONFLICT,
            )

        before_state = {"name": project.name, "description": project.description}

        if "name" in payload.model_fields_set and payload.name is not None:
            conflict = self._project_repo.get_by_name_ci(session, payload.name)
            if conflict is not None and conflict.id != project.id:
                raise AppError(
                    code="PROJECT_NAME_EXISTS",
                    message=f"A project named '{payload.name}' already exists.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            project.name = payload.name

        if "description" in payload.model_fields_set:
            project.description = payload.description

        project.updated_at = utc_now()
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="PROJECT_NAME_EXISTS",
                message="A project with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        after_state = {"name": project.name, "description": project.description}
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="PROJECT_UPDATED",
            entity_type="project",
            entity_id=str(project.id),
            request_id=request_id,
            details={"before": before_state, "after": after_state},
        )
        session.commit()
        return self.get_project_detail(session, auth=auth)

    def archive_project(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        request_id: str | None = None,
    ) -> ProjectDetailResponse:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=auth.project_id,
        )
        session.expire_all()

        project = self._project_repo.get_by_id(session, auth.project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ALREADY_ARCHIVED",
                message="Project is already archived.",
                status_code=status.HTTP_409_CONFLICT,
            )

        active_wp = self._project_repo.count_active_work_packages(
            session, project_id=project.id
        )
        active_res = self._project_repo.count_confirmed_reservations(
            session, project_id=project.id
        )
        if active_wp > 0 or active_res > 0:
            raise AppError(
                code="PROJECT_HAS_ACTIVE_WORK",
                message=(
                    "Cannot archive project while active work packages or confirmed "
                    "reservations remain open."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        project.status = "ARCHIVED"
        project.updated_at = utc_now()
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="PROJECT_ARCHIVED",
            entity_type="project",
            entity_id=str(project.id),
            request_id=request_id,
            details={"before": {"status": "ACTIVE"}, "after": {"status": "ARCHIVED"}},
        )
        session.commit()
        return self.get_project_detail(session, auth=auth)

    def create_project_cli(
        self,
        session: Session,
        *,
        name: str,
        description: str | None,
        admin_email: str,
    ) -> Project:
        """Atomically create a project, initial admin membership, and audit trail."""
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValueError("Project name must not be blank.")
        if len(cleaned_name) > 200:
            raise ValueError("Project name must be at most 200 characters.")

        cleaned_desc = description.strip() if description and description.strip() else None
        normalized_email = normalize_email(admin_email)
        if not normalized_email or "@" not in normalized_email:
            raise ValueError("A valid initial administrator email is required.")

        try:
            admin_user = self._user_repo.get_by_email(session, normalized_email)
            if admin_user is None:
                raise ValueError(
                    f"Initial administrator user '{normalized_email}' does not exist."
                )
            if not admin_user.is_active:
                raise ValueError(
                    f"Initial administrator user '{normalized_email}' is inactive."
                )

            existing = self._project_repo.get_by_name_ci(session, cleaned_name)
            if existing is not None:
                raise ValueError(f"A project named '{cleaned_name}' already exists.")

            admin_role = self._membership_repo.get_role_by_code(
                session, RoleCode.PROJECT_ADMINISTRATOR
            )
            if admin_role is None:
                raise ValueError(
                    "Official role 'PROJECT_ADMINISTRATOR' is missing from database seed data."
                )

            project = self._project_repo.create(
                session,
                name=cleaned_name,
                description=cleaned_desc,
                created_by=admin_user.id,
            )
            membership = self._membership_repo.create(
                session,
                user_id=admin_user.id,
                project_id=project.id,
                role_id=admin_role.id,
                contractor_id=None,
                assigned_by_user_id=None,
            )

            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                action="PROJECT_CREATED",
                entity_type="project",
                entity_id=str(project.id),
                details={
                    "name": project.name,
                    "status": project.status,
                    "initial_admin_user_id": str(admin_user.id),
                    "initial_admin_email": admin_user.email,
                    "via_cli": True,
                },
            )
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=None,
                actor_role_code="CLI_OPERATOR",
                action="PROJECT_ADMIN_BOOTSTRAPPED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                details={
                    "target_user_id": str(admin_user.id),
                    "target_email": admin_user.email,
                    "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                    "via_cli": True,
                },
            )
            session.commit()
            session.refresh(project)
            return project
        except Exception:
            session.rollback()
            raise
