"""Project-scoped evidence checklist administration service with global baseline protection."""
from __future__ import annotations

import uuid
from typing import Literal, cast

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import Permission, ProjectAuthContext, RoleCode
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_EVIDENCE_REQUIREMENT,
    acquire_project_advisory_lock,
)
from app.models.activity_type import ActivityType
from app.models.evidence_requirement import EvidenceRequirement
from app.models.project import Project
from app.repositories.activity_repository import ActivityRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.evidence_repository import EvidenceRepository
from app.repositories.project_repository import ProjectRepository
from app.schemas.evidence import (
    ActivityEvidenceChecklistConfigResponse,
    EvidenceRequirementAdminRead,
    EvidenceRequirementMutationResponse,
    ProjectEvidenceRequirementCreateRequest,
    ProjectEvidenceRequirementUpdateRequest,
    RequirementScope,
)


class ChecklistAdminService:
    """Manages project-scoped evidence requirements without mutating global baselines."""

    def __init__(
        self,
        *,
        evidence_repo: EvidenceRepository | None = None,
        activity_repo: ActivityRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._evidence_repo = evidence_repo or EvidenceRepository()
        self._activity_repo = activity_repo or ActivityRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()

    @staticmethod
    def _require_admin(auth: ProjectAuthContext) -> None:
        if (
            auth.role_code != RoleCode.PROJECT_ADMINISTRATOR
            or not auth.has_permission(Permission.PROJECT_MANAGE)
        ):
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message=(
                    "Only PROJECT_ADMINISTRATOR users may administer project evidence checklists."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def _require_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return project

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
                message="Archived projects are read-only; checklists cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _require_activity_in_project(
        self,
        session: Session,
        *,
        activity_type_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> ActivityType:
        activity = self._activity_repo.get_activity_in_project_scope(
            session,
            activity_id=activity_type_id,
            project_id=project_id,
        )
        if activity is None:
            raise AppError(
                code="ACTIVITY_TYPE_NOT_FOUND",
                message="Activity type was not found in this project's catalogue.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return activity

    @staticmethod
    def _to_admin_dto(
        req: EvidenceRequirement,
        *,
        overrides_global: bool = False,
        is_overridden_by_project: bool = False,
        project_override_active: bool | None = None,
    ) -> EvidenceRequirementAdminRead:
        scope = cast(RequirementScope, "GLOBAL" if req.project_id is None else "PROJECT")
        return EvidenceRequirementAdminRead(
            id=req.id,
            project_id=req.project_id,
            activity_type_id=req.activity_type_id,
            scope=scope,
            code=req.code,
            label=req.label,
            description=req.description,
            photo_guidance=req.photo_guidance,
            is_required=req.is_required,
            display_order=req.display_order,
            is_active=req.is_active,
            overrides_global=overrides_global,
            is_overridden_by_project=is_overridden_by_project,
            project_override_active=project_override_active,
            created_at=req.created_at,
            updated_at=req.updated_at,
        )

    def _build_activity_config(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        activity: ActivityType,
        include_inactive: bool,
    ) -> ActivityEvidenceChecklistConfigResponse:
        global_rows = self._evidence_repo.list_global_requirements_for_activity(
            session,
            activity_type_id=activity.id,
            include_inactive=False,
        )
        all_project_rows = self._evidence_repo.list_project_requirements_for_activity(
            session,
            project_id=project_id,
            activity_type_id=activity.id,
            include_inactive=True,
        )
        project_by_code = {row.code: row for row in all_project_rows}
        global_codes = {row.code for row in global_rows}

        inherited_global_items = [
            self._to_admin_dto(
                g_row,
                is_overridden_by_project=g_row.code in project_by_code,
                project_override_active=(
                    project_by_code[g_row.code].is_active if g_row.code in project_by_code else None
                ),
            )
            for g_row in global_rows
        ]

        visible_project_rows = (
            all_project_rows
            if include_inactive
            else [row for row in all_project_rows if row.is_active]
        )
        project_items = [
            self._to_admin_dto(
                p_row,
                overrides_global=p_row.code in global_codes,
            )
            for p_row in visible_project_rows
        ]

        effective_pairs = self._evidence_repo.resolve_effective_requirements(
            session,
            project_id=project_id,
            activity_type_id=activity.id,
        )
        effective_items = [
            self._to_admin_dto(req, overrides_global=overrides_global)
            for req, overrides_global in effective_pairs
        ]

        activity_scope = cast(
            RequirementScope, "GLOBAL" if activity.project_id is None else "PROJECT"
        )
        return ActivityEvidenceChecklistConfigResponse(
            project_id=project_id,
            activity_type_id=activity.id,
            activity_code=activity.code,
            activity_name=activity.name,
            activity_scope=activity_scope,
            inherited_global_items=inherited_global_items,
            project_items=project_items,
            effective_items=effective_items,
        )

    def get_activity_checklist_config(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        activity_type_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> ActivityEvidenceChecklistConfigResponse:
        """Read global baseline, project-specific items, and effective checklist for an activity."""
        self._require_project(session, auth.project_id)
        activity = self._require_activity_in_project(
            session,
            activity_type_id=activity_type_id,
            project_id=auth.project_id,
        )
        return self._build_activity_config(
            session,
            project_id=auth.project_id,
            activity=activity,
            include_inactive=include_inactive,
        )

    def create_project_requirement(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        activity_type_id: uuid.UUID,
        payload: ProjectEvidenceRequirementCreateRequest,
        request_id: str | None = None,
    ) -> EvidenceRequirementMutationResponse:
        """Create a project-specific requirement or project-scoped baseline override."""
        self._require_admin(auth)
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_EVIDENCE_REQUIREMENT,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        activity = self._require_activity_in_project(
            session,
            activity_type_id=activity_type_id,
            project_id=auth.project_id,
        )
        if not activity.is_active:
            raise AppError(
                code="ACTIVITY_INACTIVE",
                message=f"Activity '{activity.code}' is inactive and cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_proj = self._evidence_repo.get_requirement_by_code_in_scope(
            session,
            project_id=auth.project_id,
            activity_type_id=activity.id,
            code=payload.code,
        )
        if existing_proj is not None:
            raise AppError(
                code="DUPLICATE_REQUIREMENT_CODE",
                message=(
                    f"Requirement code '{payload.code}' already exists in this project for "
                    f"activity '{activity.code}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        existing_global = self._evidence_repo.get_requirement_by_code_in_scope(
            session,
            project_id=None,
            activity_type_id=activity.id,
            code=payload.code,
        )
        if payload.override_global:
            if existing_global is None or not existing_global.is_active:
                raise AppError(
                    code="GLOBAL_REQUIREMENT_NOT_FOUND",
                    message=(
                        f"No active global baseline requirement with code '{payload.code}' exists "
                        f"for activity '{activity.code}' to override."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
        elif existing_global is not None and existing_global.is_active:
            raise AppError(
                code="DUPLICATE_REQUIREMENT_CODE",
                message=(
                    f"Requirement code '{payload.code}' is already defined in the global baseline "
                    f"for '{activity.code}'. Choose a unique project code or use override mode."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            req = self._evidence_repo.create_requirement(
                session,
                project_id=auth.project_id,
                activity_type_id=activity.id,
                code=payload.code,
                label=payload.label,
                description=payload.description,
                photo_guidance=payload.photo_guidance,
                is_required=payload.is_required,
                display_order=payload.display_order,
                is_active=True,
            )
            now = utc_now()
            self._audit_repo.create_event(
                session,
                project_id=auth.project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="EVIDENCE_REQUIREMENT_CREATED",
                entity_type="evidence_requirement",
                entity_id=str(req.id),
                request_id=request_id,
                occurred_at=now,
                details={
                    "requirement_id": str(req.id),
                    "project_id": str(auth.project_id),
                    "activity_type_id": str(activity.id),
                    "activity_code": activity.code,
                    "requirement_code": req.code,
                    "label": req.label,
                    "is_required": req.is_required,
                    "display_order": req.display_order,
                    "overrides_global": payload.override_global,
                },
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="DUPLICATE_REQUIREMENT_CODE",
                message=(
                    f"Requirement code '{payload.code}' conflicts with an existing project "
                    "requirement."
                ),
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        config = self._build_activity_config(
            session,
            project_id=auth.project_id,
            activity=activity,
            include_inactive=True,
        )
        return EvidenceRequirementMutationResponse(
            requirement=self._to_admin_dto(req, overrides_global=payload.override_global),
            mutation_status="CREATED",
            config=config,
        )

    def update_project_requirement(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        requirement_id: uuid.UUID,
        payload: ProjectEvidenceRequirementUpdateRequest,
        request_id: str | None = None,
    ) -> EvidenceRequirementMutationResponse:
        """Edit, deactivate, or reactivate a project-scoped evidence requirement."""
        self._require_admin(auth)
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_EVIDENCE_REQUIREMENT,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        req = self._evidence_repo.get_requirement_by_id(
            session,
            requirement_id=requirement_id,
        )
        if req is None:
            raise AppError(
                code="EVIDENCE_REQUIREMENT_NOT_FOUND",
                message="Evidence requirement was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if req.project_id is None:
            raise AppError(
                code="GLOBAL_BASELINE_IMMUTABLE",
                message=(
                    "Global baseline evidence requirements cannot be modified from project-level "
                    "APIs. Create a project-specific override instead."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if req.project_id != auth.project_id:
            raise AppError(
                code="EVIDENCE_REQUIREMENT_NOT_FOUND",
                message="Evidence requirement was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        activity = self._require_activity_in_project(
            session,
            activity_type_id=req.activity_type_id,
            project_id=auth.project_id,
        )

        fields = payload.model_fields_set
        before = {
            "label": req.label,
            "description": req.description,
            "photo_guidance": req.photo_guidance,
            "is_required": req.is_required,
            "display_order": req.display_order,
            "is_active": req.is_active,
        }
        old_is_active = req.is_active

        if "label" in fields and payload.label is not None:
            req.label = payload.label
        if "description" in fields:
            req.description = payload.description
        if "photo_guidance" in fields:
            req.photo_guidance = payload.photo_guidance
        if "is_required" in fields and payload.is_required is not None:
            req.is_required = payload.is_required
        if "display_order" in fields and payload.display_order is not None:
            req.display_order = payload.display_order
        if "is_active" in fields and payload.is_active is not None:
            req.is_active = payload.is_active

        after = {
            "label": req.label,
            "description": req.description,
            "photo_guidance": req.photo_guidance,
            "is_required": req.is_required,
            "display_order": req.display_order,
            "is_active": req.is_active,
        }

        overrides_global = (
            self._evidence_repo.get_requirement_by_code_in_scope(
                session,
                project_id=None,
                activity_type_id=req.activity_type_id,
                code=req.code,
            )
            is not None
        )

        if before == after:
            dto = self._to_admin_dto(req, overrides_global=overrides_global)
            session.rollback()
            config = self._build_activity_config(
                session,
                project_id=auth.project_id,
                activity=activity,
                include_inactive=True,
            )
            return EvidenceRequirementMutationResponse(
                requirement=dto,
                mutation_status="UNCHANGED",
                config=config,
            )

        now = utc_now()
        req.updated_at = now
        session.flush()

        mutation_status: Literal["UPDATED", "DEACTIVATED", "REACTIVATED"] = "UPDATED"
        audit_action = "EVIDENCE_REQUIREMENT_UPDATED"
        if old_is_active and not req.is_active:
            mutation_status = "DEACTIVATED"
            audit_action = "EVIDENCE_REQUIREMENT_DEACTIVATED"
        elif not old_is_active and req.is_active:
            mutation_status = "REACTIVATED"
            audit_action = "EVIDENCE_REQUIREMENT_REACTIVATED"

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action=audit_action,
            entity_type="evidence_requirement",
            entity_id=str(req.id),
            request_id=request_id,
            occurred_at=now,
            details={
                "requirement_id": str(req.id),
                "project_id": str(auth.project_id),
                "activity_type_id": str(activity.id),
                "activity_code": activity.code,
                "requirement_code": req.code,
                "overrides_global": overrides_global,
                "before": before,
                "after": after,
            },
        )
        session.commit()

        config = self._build_activity_config(
            session,
            project_id=auth.project_id,
            activity=activity,
            include_inactive=True,
        )
        return EvidenceRequirementMutationResponse(
            requirement=self._to_admin_dto(req, overrides_global=overrides_global),
            mutation_status=mutation_status,
            config=config,
        )

    def deactivate_project_requirement(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        requirement_id: uuid.UUID,
        request_id: str | None = None,
    ) -> EvidenceRequirementMutationResponse:
        """Soft-deactivate a project-specific requirement, preserving historical references."""
        return self.update_project_requirement(
            session,
            auth=auth,
            requirement_id=requirement_id,
            payload=ProjectEvidenceRequirementUpdateRequest(is_active=False),
            request_id=request_id,
        )
