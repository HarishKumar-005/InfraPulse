"""Project lifecycle, controlled bootstrap, metadata updates, and archiving service."""
from __future__ import annotations

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext, RoleCode, parse_role_code
from app.core.security import normalize_email
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_DEPENDENCY,
    LOCK_NAMESPACE_MEMBERSHIP,
    LOCK_NAMESPACE_RESERVATION,
    LOCK_NAMESPACE_WORK_ZONE,
    acquire_project_advisory_lock,
)
from app.models.project import Project
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.static_zone_repository import StaticZoneRepository
from app.repositories.user_repository import UserRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.project import (
    CrossModeAllocationSummary,
    ProjectDetailResponse,
    ProjectListResponse,
    ProjectStatus,
    ProjectSummary,
    ProjectUpdateRequest,
    ProjectZoneMode,
    ZoneModeSwitchRequest,
    ZoneModeSwitchResponse,
    ZoneModeSwitchValidationResponse,
)


class ProjectService:
    """Coordinates project queries, updates, archival, zone-mode switching, and CLI bootstrap."""

    def __init__(
        self,
        *,
        project_repo: ProjectRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        work_zone_repo: WorkZoneRepository | None = None,
        static_zone_repo: StaticZoneRepository | None = None,
        work_package_repo: WorkPackageRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
    ) -> None:
        self._project_repo = project_repo or ProjectRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._work_zone_repo = work_zone_repo or WorkZoneRepository()
        self._static_zone_repo = static_zone_repo or StaticZoneRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()

    @staticmethod
    def _coerce_zone_mode(raw: str) -> ProjectZoneMode:
        return "STATIC" if raw == "STATIC" else "DYNAMIC"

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
                zone_mode=self._coerce_zone_mode(project.zone_mode),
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
            zone_mode=self._coerce_zone_mode(project.zone_mode),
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

    def _build_zone_mode_validation(
        self,
        session: Session,
        *,
        project: Project,
        target_mode: ProjectZoneMode,
    ) -> ZoneModeSwitchValidationResponse:
        current_mode = self._coerce_zone_mode(project.zone_mode)
        blocking_reasons: list[str] = []
        warnings: list[str] = []

        if project.status == "ARCHIVED":
            blocking_reasons.append("Archived projects are read-only; zone mode cannot be changed.")

        if target_mode == "STATIC":
            target_zone_count = self._static_zone_repo.count_active_for_project(
                session,
                project_id=project.id,
            )
            if target_zone_count == 0:
                blocking_reasons.append(
                    "Project has no active predefined Static Zones. Register or activate at "
                    "least one Static Zone before switching to STATIC mode."
                )
        else:
            dyn_rows = self._work_zone_repo.list_for_project(session, project_id=project.id)
            target_zone_count = len(dyn_rows)

        cross_mode_packages = self._work_package_repo.list_open_cross_mode_for_project(
            session,
            project_id=project.id,
            target_mode=target_mode,
        )
        confirmed_wp_ids = self._reservation_repo.list_confirmed_work_package_ids_for_project(
            session,
            project_id=project.id,
        )

        cross_mode_summaries: list[CrossModeAllocationSummary] = []
        confirmed_cross_mode_count = 0
        for wp in cross_mode_packages:
            has_conf = wp.id in confirmed_wp_ids
            if has_conf:
                confirmed_cross_mode_count += 1
            cross_mode_summaries.append(
                CrossModeAllocationSummary(
                    work_package_id=wp.id,
                    title=wp.title,
                    status=wp.status,
                    assigned_zone_mode=self._coerce_zone_mode(wp.assigned_zone_mode),
                    zone_id=wp.effective_zone_id,
                    zone_name=wp.effective_zone_name,
                    has_confirmed_reservation=has_conf,
                )
            )

        if target_mode != current_mode and cross_mode_summaries:
            warnings.append(
                f"{len(cross_mode_summaries)} open work package(s) "
                f"({confirmed_cross_mode_count} with CONFIRMED reservations) were assigned in "
                "another mode. They will remain traceable and operable on their originally "
                f"assigned zones; only new allocations will target {target_mode} mode."
            )

        return ZoneModeSwitchValidationResponse(
            project_id=project.id,
            current_mode=current_mode,
            target_mode=target_mode,
            can_switch=(len(blocking_reasons) == 0),
            requires_confirmation=(
                len(blocking_reasons) == 0
                and target_mode != current_mode
                and len(cross_mode_summaries) > 0
            ),
            target_zone_count=target_zone_count,
            active_cross_mode_packages=len(cross_mode_summaries),
            confirmed_cross_mode_reservations=confirmed_cross_mode_count,
            blocking_reasons=blocking_reasons,
            warnings=warnings,
            cross_mode_allocations=cross_mode_summaries,
        )

    def validate_zone_mode_switch(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        target_mode: ProjectZoneMode,
    ) -> ZoneModeSwitchValidationResponse:
        """Preflight validation for switching a project's zone-management mode."""
        project = self._project_repo.get_by_id(session, auth.project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return self._build_zone_mode_validation(
            session,
            project=project,
            target_mode=target_mode,
        )

    def switch_zone_mode(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: ZoneModeSwitchRequest,
        request_id: str | None = None,
    ) -> ZoneModeSwitchResponse:
        """Atomically revalidate and switch project zone mode under canonical advisory locks."""
        # Canonical ascending lock order: 1001 -> 1003 -> 2001 -> 2002
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=auth.project_id,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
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

        project = self._project_repo.get_by_id(session, auth.project_id, for_share=False)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; zone mode cannot be changed.",
                status_code=status.HTTP_409_CONFLICT,
            )

        current_mode = self._coerce_zone_mode(project.zone_mode)
        target_mode = payload.zone_mode
        if current_mode == target_mode:
            session.rollback()
            return ZoneModeSwitchResponse(
                project=self.get_project_detail(session, auth=auth),
                previous_mode=current_mode,
                current_mode=current_mode,
                mutation_status="UNCHANGED",
                preserved_cross_mode_packages=0,
                preserved_confirmed_reservations=0,
            )

        validation = self._build_zone_mode_validation(
            session,
            project=project,
            target_mode=target_mode,
        )
        if not validation.can_switch:
            code = (
                "STATIC_ZONES_NOT_CONFIGURED"
                if target_mode == "STATIC" and validation.target_zone_count == 0
                else "ZONE_MODE_SWITCH_BLOCKED"
            )
            session.rollback()
            raise AppError(
                code=code,
                message=validation.blocking_reasons[0],
                status_code=status.HTTP_409_CONFLICT,
                details=[
                    {
                        "code": code,
                        "message": reason,
                        "target_mode": target_mode,
                        "target_zone_count": validation.target_zone_count,
                    }
                    for reason in validation.blocking_reasons
                ],
            )

        if validation.requires_confirmation and not payload.confirm_active_allocations:
            session.rollback()
            raise AppError(
                code="ZONE_MODE_SWITCH_CONFLICT",
                message=(
                    f"{validation.active_cross_mode_packages} open work package(s) "
                    f"({validation.confirmed_cross_mode_reservations} confirmed reservation(s)) "
                    f"remain assigned in '{current_mode}' mode. Review them and confirm mode "
                    "switch to preserve those allocations on their original zones."
                ),
                status_code=status.HTTP_409_CONFLICT,
                details=[
                    {
                        "code": "CROSS_MODE_ALLOCATION_PRESERVATION_REQUIRED",
                        "work_package_id": str(item.work_package_id),
                        "title": item.title,
                        "status": item.status,
                        "assigned_zone_mode": item.assigned_zone_mode,
                        "zone_id": str(item.zone_id),
                        "zone_name": item.zone_name,
                        "has_confirmed_reservation": item.has_confirmed_reservation,
                    }
                    for item in validation.cross_mode_allocations
                ],
            )

        project.zone_mode = target_mode
        project.updated_at = utc_now()
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="PROJECT_ZONE_MODE_CHANGED",
            entity_type="project",
            entity_id=str(project.id),
            request_id=request_id,
            details={
                "before_mode": current_mode,
                "after_mode": target_mode,
                "target_zone_count": validation.target_zone_count,
                "preserved_cross_mode_packages": validation.active_cross_mode_packages,
                "preserved_confirmed_reservations": validation.confirmed_cross_mode_reservations,
                "confirm_active_allocations": payload.confirm_active_allocations,
            },
        )
        session.commit()
        return ZoneModeSwitchResponse(
            project=self.get_project_detail(session, auth=auth),
            previous_mode=current_mode,
            current_mode=target_mode,
            mutation_status="SWITCHED",
            preserved_cross_mode_packages=validation.active_cross_mode_packages,
            preserved_confirmed_reservations=validation.confirmed_cross_mode_reservations,
        )
