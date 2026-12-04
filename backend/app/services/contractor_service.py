"""Global contractor identity vs project-specific association service."""
from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import CONTRACTOR_SCOPED_ROLES, ProjectAuthContext
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_CONTRACTOR, acquire_project_advisory_lock
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.contractor import (
    ContractorProfileUpdateRequest,
    CreateAndAttachContractorRequest,
    ProjectContractorListResponse,
    ProjectContractorRead,
)


class ContractorService:
    """Coordinates project-scoped contractor rosters and global contractor creation."""

    def __init__(
        self,
        *,
        contractor_repo: ContractorRepository | None = None,
        pc_repo: ProjectContractorRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = pc_repo or ProjectContractorRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()

    @staticmethod
    def to_read_dto(assoc: ProjectContractor) -> ProjectContractorRead:
        return ProjectContractorRead(
            association_id=assoc.id,
            project_id=assoc.project_id,
            contractor_id=assoc.contractor_id,
            contractor_name=assoc.contractor.name,
            contractor_status=(
                "INACTIVE" if assoc.contractor.status == "INACTIVE" else "ACTIVE"
            ),
            is_active=assoc.is_active,
            contact_name=assoc.contractor.contact_name,
            contact_email=assoc.contractor.contact_email,
            contact_phone=assoc.contractor.contact_phone,
            added_by_user_id=assoc.added_by_user_id,
            added_by_display_name=(
                assoc.added_by_user.display_name if assoc.added_by_user else None
            ),
            created_at=assoc.created_at,
            updated_at=assoc.updated_at,
            deactivated_at=assoc.deactivated_at,
            deactivated_by_user_id=assoc.deactivated_by_user_id,
        )

    def _require_writable_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; contractor roster cannot change.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def list_project_contractors(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        include_inactive: bool = True,
        limit: int = 50,
        offset: int = 0,
    ) -> ProjectContractorListResponse:
        # Contractor-scoped roles see only their bound active contractor;
        # PA and QI see project roster (QI restricted to active associations by default).
        contractor_filter: uuid.UUID | None = None
        effective_include_inactive = include_inactive
        if auth.role_code in CONTRACTOR_SCOPED_ROLES:
            contractor_filter = auth.contractor_id
            effective_include_inactive = False
        elif auth.role_code.value != "PROJECT_ADMINISTRATOR":
            effective_include_inactive = False

        rows, total = self._pc_repo.list_for_project(
            session,
            project_id=auth.project_id,
            include_inactive=effective_include_inactive,
            contractor_id_filter=contractor_filter,
            limit=limit,
            offset=offset,
        )
        return ProjectContractorListResponse(
            items=[self.to_read_dto(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_available_contractors(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        limit: int = 200,
    ) -> list[Contractor]:
        return self._contractor_repo.list_available_for_project(
            session,
            project_id=project_id,
            limit=limit,
        )

    def attach_existing_contractor(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        contractor_id: uuid.UUID,
        request_id: str | None = None,
    ) -> tuple[ProjectContractorRead, bool]:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_CONTRACTOR,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        contractor = self._contractor_repo.get_by_id(session, contractor_id)
        if contractor is None:
            raise AppError(
                code="CONTRACTOR_NOT_FOUND",
                message="Contractor organisation was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if contractor.status != "ACTIVE":
            raise AppError(
                code="CONTRACTOR_INACTIVE",
                message="Globally inactive contractor cannot be associated with a project.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        existing = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=auth.project_id,
            contractor_id=contractor.id,
            for_update=True,
        )

        if existing is not None:
            if existing.is_active:
                raise AppError(
                    code="DUPLICATE_PROJECT_CONTRACTOR",
                    message="Contractor is already actively associated with this project.",
                    status_code=status.HTTP_409_CONFLICT,
                )

            existing.is_active = True
            existing.added_by_user_id = auth.user_id
            existing.deactivated_at = None
            existing.deactivated_by_user_id = None
            existing.updated_at = utc_now()
            session.flush()

            self._audit_repo.create_event(
                session,
                project_id=auth.project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="PROJECT_CONTRACTOR_REACTIVATED",
                entity_type="project_contractor",
                entity_id=str(existing.id),
                request_id=request_id,
                details={
                    "contractor_id": str(contractor.id),
                    "contractor_name": contractor.name,
                    "before": {"is_active": False},
                    "after": {"is_active": True},
                },
            )
            session.commit()
            reloaded = self._pc_repo.get_by_project_and_contractor(
                session, project_id=auth.project_id, contractor_id=contractor.id
            )
            assert reloaded is not None
            return self.to_read_dto(reloaded), False

        assoc = self._pc_repo.create(
            session,
            project_id=auth.project_id,
            contractor_id=contractor.id,
            added_by_user_id=auth.user_id,
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="PROJECT_CONTRACTOR_ADDED",
            entity_type="project_contractor",
            entity_id=str(assoc.id),
            request_id=request_id,
            details={
                "contractor_id": str(contractor.id),
                "contractor_name": contractor.name,
                "is_active": True,
            },
        )
        session.commit()
        reloaded = self._pc_repo.get_by_project_and_contractor(
            session, project_id=auth.project_id, contractor_id=contractor.id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded), True

    def create_and_associate_contractor(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: CreateAndAttachContractorRequest,
        request_id: str | None = None,
    ) -> ProjectContractorRead:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_CONTRACTOR,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        existing = self._contractor_repo.get_by_name_ci(session, payload.name)
        if existing is not None:
            raise AppError(
                code="CONTRACTOR_NAME_CONFLICT",
                message=(
                    f"Contractor '{existing.name}' already exists globally. "
                    "Attach the existing contractor organisation instead of creating a duplicate."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            contractor = self._contractor_repo.create(
                session,
                name=payload.name,
                contact_name=payload.contact_name,
                contact_email=str(payload.contact_email) if payload.contact_email else None,
                contact_phone=payload.contact_phone,
            )
            assoc = self._pc_repo.create(
                session,
                project_id=auth.project_id,
                contractor_id=contractor.id,
                added_by_user_id=auth.user_id,
            )
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="CONTRACTOR_NAME_CONFLICT",
                message=(
                    "A contractor with this name already exists globally. "
                    "Attach the existing contractor instead."
                ),
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="CONTRACTOR_CREATED",
            entity_type="contractor",
            entity_id=str(contractor.id),
            request_id=request_id,
            details={"name": contractor.name, "status": contractor.status},
        )
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="PROJECT_CONTRACTOR_ADDED",
            entity_type="project_contractor",
            entity_id=str(assoc.id),
            request_id=request_id,
            details={
                "contractor_id": str(contractor.id),
                "contractor_name": contractor.name,
                "is_active": True,
            },
        )
        session.commit()
        reloaded = self._pc_repo.get_by_project_and_contractor(
            session, project_id=auth.project_id, contractor_id=contractor.id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded)

    def set_association_active(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        contractor_id: uuid.UUID,
        is_active: bool,
        request_id: str | None = None,
    ) -> ProjectContractorRead:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_CONTRACTOR,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        assoc = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=auth.project_id,
            contractor_id=contractor_id,
            for_update=True,
        )
        if assoc is None:
            raise AppError(
                code="PROJECT_CONTRACTOR_NOT_FOUND",
                message="Contractor is not associated with this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if is_active == assoc.is_active:
            return self.to_read_dto(assoc)

        now = utc_now()
        if not is_active:
            active_wp = self._pc_repo.count_active_work_packages(
                session,
                project_id=auth.project_id,
                contractor_id=contractor_id,
            )
            if active_wp > 0:
                raise AppError(
                    code="CONTRACTOR_HAS_ACTIVE_WORK",
                    message=(
                        "Cannot deactivate contractor participation while non-terminal "
                        "work packages remain open in this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            assoc.is_active = False
            assoc.deactivated_at = now
            assoc.deactivated_by_user_id = auth.user_id
            assoc.updated_at = now
            action = "PROJECT_CONTRACTOR_DEACTIVATED"
            details = {
                "contractor_id": str(contractor_id),
                "contractor_name": assoc.contractor.name,
                "before": {"is_active": True},
                "after": {"is_active": False},
            }
        else:
            if assoc.contractor.status != "ACTIVE":
                raise AppError(
                    code="CONTRACTOR_INACTIVE",
                    message="Cannot reactivate project link for a globally inactive contractor.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            assoc.is_active = True
            assoc.deactivated_at = None
            assoc.deactivated_by_user_id = None
            assoc.added_by_user_id = auth.user_id
            assoc.updated_at = now
            action = "PROJECT_CONTRACTOR_REACTIVATED"
            details = {
                "contractor_id": str(contractor_id),
                "contractor_name": assoc.contractor.name,
                "before": {"is_active": False},
                "after": {"is_active": True},
            }

        session.flush()
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action=action,
            entity_type="project_contractor",
            entity_id=str(assoc.id),
            request_id=request_id,
            details=details,
        )
        session.commit()
        reloaded = self._pc_repo.get_by_project_and_contractor(
            session, project_id=auth.project_id, contractor_id=contractor_id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded)

    def update_exclusive_contractor_profile(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        contractor_id: uuid.UUID,
        payload: ContractorProfileUpdateRequest,
        request_id: str | None = None,
    ) -> ProjectContractorRead:
        """Update global contractor metadata strictly when exclusively linked to auth.project_id."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_CONTRACTOR,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        assoc = self._pc_repo.get_by_project_and_contractor(
            session,
            project_id=auth.project_id,
            contractor_id=contractor_id,
            for_update=True,
        )
        if assoc is None:
            raise AppError(
                code="PROJECT_CONTRACTOR_NOT_FOUND",
                message="Contractor is not associated with this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if self._pc_repo.has_other_project_references(
            session,
            contractor_id=contractor_id,
            exclude_project_id=auth.project_id,
        ):
            raise AppError(
                code="SHARED_CONTRACTOR_PROFILE_LOCKED",
                message=(
                    "Shared contractor profiles participating across multiple projects "
                    "cannot be modified from a single project."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        contractor = assoc.contractor
        before_state = {
            "name": contractor.name,
            "contact_name": contractor.contact_name,
            "contact_email": contractor.contact_email,
            "contact_phone": contractor.contact_phone,
        }

        if "name" in payload.model_fields_set and payload.name is not None:
            conflict = self._contractor_repo.get_by_name_ci(session, payload.name)
            if conflict is not None and conflict.id != contractor.id:
                raise AppError(
                    code="CONTRACTOR_NAME_CONFLICT",
                    message=f"Contractor '{conflict.name}' already exists.",
                    status_code=status.HTTP_409_CONFLICT,
                )
            contractor.name = payload.name
        if "contact_name" in payload.model_fields_set:
            contractor.contact_name = payload.contact_name
        if "contact_email" in payload.model_fields_set:
            contractor.contact_email = (
                str(payload.contact_email) if payload.contact_email else None
            )
        if "contact_phone" in payload.model_fields_set:
            contractor.contact_phone = payload.contact_phone

        contractor.updated_at = utc_now()
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="CONTRACTOR_NAME_CONFLICT",
                message="A contractor with this name already exists.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        after_state = {
            "name": contractor.name,
            "contact_name": contractor.contact_name,
            "contact_email": contractor.contact_email,
            "contact_phone": contractor.contact_phone,
        }
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="CONTRACTOR_PROFILE_UPDATED",
            entity_type="contractor",
            entity_id=str(contractor.id),
            request_id=request_id,
            details={"before": before_state, "after": after_state},
        )
        session.commit()
        reloaded = self._pc_repo.get_by_project_and_contractor(
            session, project_id=auth.project_id, contractor_id=contractor_id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded)
