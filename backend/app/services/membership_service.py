"""Project membership lifecycle, invariant enforcement, and audit service."""
from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import (
    ProjectAuthContext,
    RoleCode,
    parse_role_code,
    role_requires_contractor,
)
from app.core.security import normalize_email
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_MEMBERSHIP, acquire_project_advisory_lock
from app.models.contractor import Contractor
from app.models.project import Project
from app.models.role import Role
from app.models.user import User
from app.models.user_project_role import UserProjectRole
from app.repositories.audit_repository import AuditRepository
from app.repositories.contractor_repository import ContractorRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.project_contractor_repository import ProjectContractorRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.user_repository import UserRepository
from app.schemas.membership import (
    MembershipAssignRequest,
    MembershipListResponse,
    MembershipRead,
    MembershipUpdateRequest,
)


class MembershipService:
    """Coordinates project membership assignment, updates, deactivation, and bootstrap."""

    def __init__(
        self,
        *,
        membership_repo: MembershipRepository | None = None,
        project_repo: ProjectRepository | None = None,
        user_repo: UserRepository | None = None,
        contractor_repo: ContractorRepository | None = None,
        project_contractor_repo: ProjectContractorRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._membership_repo = membership_repo or MembershipRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._user_repo = user_repo or UserRepository()
        self._contractor_repo = contractor_repo or ContractorRepository()
        self._pc_repo = project_contractor_repo or ProjectContractorRepository()
        self._audit_repo = audit_repo or AuditRepository()

    @staticmethod
    def to_read_dto(row: UserProjectRole) -> MembershipRead:
        return MembershipRead(
            id=row.id,
            project_id=row.project_id,
            user_id=row.user_id,
            user_display_name=row.user.display_name,
            user_email=row.user.email,
            user_is_active=row.user.is_active,
            role_code=parse_role_code(row.role.code),
            role_name=row.role.name,
            contractor_id=row.contractor_id,
            contractor_name=row.contractor.name if row.contractor else None,
            contractor_status=row.contractor.status if row.contractor else None,
            is_active=row.is_active,
            created_at=row.created_at,
            updated_at=row.updated_at,
            assigned_by_user_id=row.assigned_by_user_id,
            assigned_by_display_name=(
                row.assigned_by_user.display_name if row.assigned_by_user else None
            ),
            deactivated_at=row.deactivated_at,
            deactivated_by_user_id=row.deactivated_by_user_id,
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

    def _require_role(self, session: Session, role_code: RoleCode) -> Role:
        role = self._membership_repo.get_role_by_code(session, role_code)
        if role is None:
            raise AppError(
                code="ROLE_NOT_FOUND",
                message=f"Official role '{role_code.value}' is not present in database seed data.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
        return role

    def _validate_role_contractor_pairing(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        role_code: RoleCode,
        contractor_id: uuid.UUID | None,
    ) -> Contractor | None:
        if role_requires_contractor(role_code):
            if contractor_id is None:
                raise AppError(
                    code="CONTRACTOR_REQUIRED",
                    message=(
                        f"Role '{role_code.value}' must be linked to an active contractor."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            contractor = self._contractor_repo.get_by_id(session, contractor_id)
            if contractor is None:
                raise AppError(
                    code="CONTRACTOR_NOT_FOUND",
                    message="Specified contractor organisation was not found.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )
            if contractor.status != "ACTIVE":
                raise AppError(
                    code="CONTRACTOR_INACTIVE",
                    message="Inactive contractor organisations cannot be assigned memberships.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            assoc = self._pc_repo.get_by_project_and_contractor(
                session,
                project_id=project_id,
                contractor_id=contractor_id,
            )
            if assoc is None or not assoc.is_active:
                raise AppError(
                    code="CONTRACTOR_NOT_ASSOCIATED_WITH_PROJECT",
                    message=(
                        "Contractor must have an active association with this project "
                        "before contractor-scoped roles can be assigned."
                    ),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            return contractor

        if contractor_id is not None:
            raise AppError(
                code="CONTRACTOR_NOT_APPLICABLE",
                message=f"Role '{role_code.value}' must not be linked to a contractor.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )
        return None

    def _assert_actor_remains_active_admin(
        self,
        session: Session,
        *,
        actor_auth: ProjectAuthContext,
    ) -> None:
        """Re-verify the acting admin's membership after lock acquisition."""
        actor_row = self._membership_repo.get_by_id_in_project(
            session,
            membership_id=actor_auth.membership_id,
            project_id=actor_auth.project_id,
        )
        if (
            actor_row is None
            or not actor_row.is_active
            or actor_row.role.code != RoleCode.PROJECT_ADMINISTRATOR.value
        ):
            raise AppError(
                code="INSUFFICIENT_PROJECT_ROLE",
                message="Your project administrator membership is no longer active.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

    def list_memberships(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        include_inactive: bool = True,
        role_code: RoleCode | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> MembershipListResponse:
        rows, total = self._membership_repo.list_for_project(
            session,
            project_id=project_id,
            include_inactive=include_inactive,
            role_code=role_code,
            limit=limit,
            offset=offset,
        )
        return MembershipListResponse(
            items=[self.to_read_dto(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def list_assignable_users(
        self,
        session: Session,
        *,
        search: str | None = None,
        limit: int = 100,
    ) -> list[User]:
        return self._user_repo.list_active_for_assignment(
            session,
            search=search,
            limit=limit,
        )

    def list_assignable_contractors(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        limit: int = 200,
    ) -> list[Contractor]:
        return self._pc_repo.list_active_contractors_for_project(
            session,
            project_id=project_id,
            limit=limit,
        )

    def assign_membership(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        payload: MembershipAssignRequest,
        actor_auth: ProjectAuthContext | None,
        request_id: str | None = None,
        via_cli: bool = False,
    ) -> tuple[MembershipRead, bool]:
        """Assign or reactivate a project-scoped role membership.

        Returns ``(membership_dto, created_new)`` where ``created_new`` is ``False``
        when an inactive historical membership was reactivated.
        """
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

        if actor_auth is not None:
            self._assert_actor_remains_active_admin(session, actor_auth=actor_auth)

        if payload.role_code == RoleCode.FINANCE_APPROVER:
            raise AppError(
                code="FINANCE_APPROVER_ROLE_RESTRICTED",
                message=(
                    "FINANCE_APPROVER memberships may only be assigned or revoked by a "
                    "Platform Administrator via the platform administration endpoints."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        project = self._require_project(session, project_id)
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; memberships cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )
        role = self._require_role(session, payload.role_code)

        target_user: User | None
        if payload.user_id is not None:
            target_user = self._user_repo.get_by_id(session, payload.user_id)
        else:
            normalized = normalize_email(str(payload.email))
            target_user = self._user_repo.get_by_email(session, normalized)

        if target_user is None:
            raise AppError(
                code="TARGET_USER_NOT_FOUND",
                message="Target user account does not exist.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not target_user.is_active:
            raise AppError(
                code="USER_INACTIVE",
                message="Inactive user accounts cannot be granted project memberships.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        contractor = self._validate_role_contractor_pairing(
            session,
            project_id=project.id,
            role_code=payload.role_code,
            contractor_id=payload.contractor_id,
        )

        actor_user_id = actor_auth.user_id if actor_auth is not None else None
        actor_role_code = (
            actor_auth.role_code.value if actor_auth is not None else "CLI_OPERATOR"
        )

        active_any = self._membership_repo.get_active_for_user_project(
            session,
            user_id=target_user.id,
            project_id=project.id,
            for_update=True,
        )
        if active_any is not None:
            if active_any.role_id == role.id:
                raise AppError(
                    code="DUPLICATE_ACTIVE_MEMBERSHIP",
                    message=(
                        f"User already holds an active '{payload.role_code.value}' "
                        "membership in this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="ACTIVE_MEMBERSHIP_EXISTS",
                message=(
                    f"User already holds active role '{active_any.role.code}' in this project. "
                    "Update or deactivate the existing membership instead."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        existing = self._membership_repo.get_by_user_project_role(
            session,
            user_id=target_user.id,
            project_id=project.id,
            role_id=role.id,
            for_update=True,
        )

        if existing is not None:
            if existing.is_active:
                raise AppError(
                    code="DUPLICATE_ACTIVE_MEMBERSHIP",
                    message=(
                        f"User already holds an active '{payload.role_code.value}' "
                        "membership in this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

            previous_contractor_id = existing.contractor_id
            existing.is_active = True
            existing.contractor_id = contractor.id if contractor else None
            existing.assigned_by_user_id = actor_user_id
            existing.deactivated_at = None
            existing.deactivated_by_user_id = None
            existing.updated_at = utc_now()
            session.flush()

            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=actor_user_id,
                actor_role_code=actor_role_code,
                action="PROJECT_MEMBERSHIP_REACTIVATED",
                entity_type="user_project_role",
                entity_id=str(existing.id),
                request_id=request_id,
                details={
                    "target_user_id": str(target_user.id),
                    "target_email": target_user.email,
                    "role_code": payload.role_code.value,
                    "before": {
                        "is_active": False,
                        "contractor_id": str(previous_contractor_id)
                        if previous_contractor_id
                        else None,
                    },
                    "after": {
                        "is_active": True,
                        "contractor_id": str(existing.contractor_id)
                        if existing.contractor_id
                        else None,
                    },
                    "via_cli": via_cli,
                },
            )
            session.commit()
            reloaded = self._membership_repo.get_by_id_in_project(
                session, membership_id=existing.id, project_id=project.id
            )
            assert reloaded is not None
            return self.to_read_dto(reloaded), False

        membership = self._membership_repo.create(
            session,
            user_id=target_user.id,
            project_id=project.id,
            role_id=role.id,
            contractor_id=contractor.id if contractor else None,
            assigned_by_user_id=actor_user_id,
        )

        action = (
            "PROJECT_ADMIN_BOOTSTRAPPED"
            if via_cli and payload.role_code == RoleCode.PROJECT_ADMINISTRATOR
            else "PROJECT_MEMBERSHIP_ASSIGNED"
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            action=action,
            entity_type="user_project_role",
            entity_id=str(membership.id),
            request_id=request_id,
            details={
                "target_user_id": str(target_user.id),
                "target_email": target_user.email,
                "role_code": payload.role_code.value,
                "contractor_id": str(membership.contractor_id)
                if membership.contractor_id
                else None,
                "via_cli": via_cli,
            },
        )
        session.commit()
        reloaded = self._membership_repo.get_by_id_in_project(
            session, membership_id=membership.id, project_id=project.id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded), True

    def update_membership(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        membership_id: uuid.UUID,
        payload: MembershipUpdateRequest,
        actor_auth: ProjectAuthContext,
        request_id: str | None = None,
    ) -> MembershipRead:
        """Update role, contractor association, or active status under project lock."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

        self._assert_actor_remains_active_admin(session, actor_auth=actor_auth)

        project = self._require_project(session, project_id)
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; memberships cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )

        membership = self._membership_repo.get_by_id_in_project(
            session,
            membership_id=membership_id,
            project_id=project_id,
            for_update=True,
        )
        if membership is None:
            raise AppError(
                code="MEMBERSHIP_NOT_FOUND",
                message="Project membership was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        old_role_code = parse_role_code(membership.role.code)
        old_contractor_id = membership.contractor_id
        old_is_active = membership.is_active

        new_role_code = payload.role_code if payload.role_code is not None else old_role_code

        if (
            old_role_code == RoleCode.FINANCE_APPROVER
            or new_role_code == RoleCode.FINANCE_APPROVER
        ):
            raise AppError(
                code="FINANCE_APPROVER_ROLE_RESTRICTED",
                message=(
                    "FINANCE_APPROVER memberships may only be assigned, modified, or revoked "
                    "by a Platform Administrator via the platform administration endpoints."
                ),
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if "contractor_id" in payload.model_fields_set:
            new_contractor_id = payload.contractor_id
        elif role_requires_contractor(old_role_code) and not role_requires_contractor(
            new_role_code
        ):
            # Switching from a contractor-scoped role to a project-wide role clears contractor_id.
            new_contractor_id = None
        else:
            new_contractor_id = old_contractor_id

        new_is_active = payload.is_active if payload.is_active is not None else old_is_active

        if not old_is_active and new_is_active:
            if not membership.user.is_active:
                raise AppError(
                    code="USER_INACTIVE",
                    message="Cannot reactivate membership for an inactive user account.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            active_any = self._membership_repo.get_active_for_user_project(
                session,
                user_id=membership.user_id,
                project_id=project_id,
                for_update=True,
            )
            if active_any is not None and active_any.id != membership.id:
                raise AppError(
                    code="ACTIVE_MEMBERSHIP_EXISTS",
                    message=(
                        f"User already holds active role '{active_any.role.code}' in this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

        validated_contractor = self._validate_role_contractor_pairing(
            session,
            project_id=project_id,
            role_code=new_role_code,
            contractor_id=new_contractor_id,
        )
        resolved_contractor_id = validated_contractor.id if validated_contractor else None

        # Enforce minimum-one active PROJECT_ADMINISTRATOR invariant after lock acquisition.
        loses_active_admin = (
            old_is_active
            and old_role_code == RoleCode.PROJECT_ADMINISTRATOR
            and (new_role_code != RoleCode.PROJECT_ADMINISTRATOR or not new_is_active)
        )
        if loses_active_admin:
            active_admin_count = self._membership_repo.count_active_admins(
                session, project_id=project_id
            )
            if active_admin_count <= 1:
                raise AppError(
                    code="LAST_PROJECT_ADMIN_REQUIRED",
                    message=(
                        "A project must always retain at least one active "
                        "PROJECT_ADMINISTRATOR."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

        if new_role_code != old_role_code:
            new_role = self._require_role(session, new_role_code)
            existing_same_role = self._membership_repo.get_by_user_project_role(
                session,
                user_id=membership.user_id,
                project_id=project_id,
                role_id=new_role.id,
            )
            if existing_same_role is not None and existing_same_role.id != membership.id:
                raise AppError(
                    code="MEMBERSHIP_ROLE_CONFLICT",
                    message=(
                        f"User already has a '{new_role_code.value}' membership record "
                        "in this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            membership.role_id = new_role.id

        membership.contractor_id = resolved_contractor_id

        now = utc_now()
        if old_is_active and not new_is_active:
            membership.is_active = False
            membership.deactivated_at = now
            membership.deactivated_by_user_id = actor_auth.user_id
        elif not old_is_active and new_is_active:
            membership.is_active = True
            membership.deactivated_at = None
            membership.deactivated_by_user_id = None
            membership.assigned_by_user_id = actor_auth.user_id

        changed = (
            new_role_code != old_role_code
            or resolved_contractor_id != old_contractor_id
            or new_is_active != old_is_active
        )
        if changed:
            membership.updated_at = now
            session.flush()

        base_details = {
            "target_user_id": str(membership.user_id),
            "target_email": membership.user.email,
        }

        if new_role_code != old_role_code:
            self._audit_repo.create_event(
                session,
                project_id=project_id,
                actor_user_id=actor_auth.user_id,
                actor_role_code=actor_auth.role_code.value,
                action="PROJECT_MEMBERSHIP_ROLE_CHANGED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                request_id=request_id,
                details={
                    **base_details,
                    "before": {"role_code": old_role_code.value},
                    "after": {"role_code": new_role_code.value},
                },
            )

        if resolved_contractor_id != old_contractor_id:
            self._audit_repo.create_event(
                session,
                project_id=project_id,
                actor_user_id=actor_auth.user_id,
                actor_role_code=actor_auth.role_code.value,
                action="PROJECT_MEMBERSHIP_CONTRACTOR_CHANGED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                request_id=request_id,
                details={
                    **base_details,
                    "before": {
                        "contractor_id": str(old_contractor_id)
                        if old_contractor_id
                        else None
                    },
                    "after": {
                        "contractor_id": str(resolved_contractor_id)
                        if resolved_contractor_id
                        else None
                    },
                },
            )

        if old_is_active and not new_is_active:
            self._audit_repo.create_event(
                session,
                project_id=project_id,
                actor_user_id=actor_auth.user_id,
                actor_role_code=actor_auth.role_code.value,
                action="PROJECT_MEMBERSHIP_DEACTIVATED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                request_id=request_id,
                details={
                    **base_details,
                    "role_code": new_role_code.value,
                    "before": {"is_active": True},
                    "after": {"is_active": False},
                },
            )
        elif not old_is_active and new_is_active:
            self._audit_repo.create_event(
                session,
                project_id=project_id,
                actor_user_id=actor_auth.user_id,
                actor_role_code=actor_auth.role_code.value,
                action="PROJECT_MEMBERSHIP_REACTIVATED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                request_id=request_id,
                details={
                    **base_details,
                    "role_code": new_role_code.value,
                    "before": {"is_active": False},
                    "after": {"is_active": True},
                },
            )

        session.commit()
        reloaded = self._membership_repo.get_by_id_in_project(
            session, membership_id=membership.id, project_id=project_id
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded)

    def deactivate_membership(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        membership_id: uuid.UUID,
        actor_auth: ProjectAuthContext,
        request_id: str | None = None,
    ) -> MembershipRead:
        """Soft-deactivate a project membership, preserving history and audit events."""
        return self.update_membership(
            session,
            project_id=project_id,
            membership_id=membership_id,
            payload=MembershipUpdateRequest(is_active=False),
            actor_auth=actor_auth,
            request_id=request_id,
        )

    def assign_project_role_cli(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        email: str,
        role_code: RoleCode,
        contractor_id: uuid.UUID | None = None,
    ) -> tuple[MembershipRead, bool]:
        """Controlled operator CLI entry point to assign/bootstrap project membership."""
        payload = MembershipAssignRequest(
            email=email,
            role_code=role_code,
            contractor_id=contractor_id,
        )
        try:
            return self.assign_membership(
                session,
                project_id=project_id,
                payload=payload,
                actor_auth=None,
                via_cli=True,
            )
        except AppError as exc:
            raise ValueError(f"{exc.code}: {exc.message}") from exc
