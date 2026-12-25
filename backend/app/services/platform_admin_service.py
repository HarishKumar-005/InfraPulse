"""System-level Platform Administration service (bootstrap, admin roster, project lifecycle)."""
from __future__ import annotations

import uuid

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.config import Settings, get_settings
from app.core.permissions import (
    PlatformAuthContext,
    PlatformPermission,
    PlatformRoleCode,
    RoleCode,
)
from app.core.security import hash_password, normalize_email, validate_password_policy
from app.db.base import utc_now
from app.db.locks import (
    LOCK_NAMESPACE_MEMBERSHIP,
    LOCK_NAMESPACE_PLATFORM_ADMIN,
    PLATFORM_GLOBAL_LOCK_ID,
    acquire_project_advisory_lock,
)
from app.models.project import Project
from app.models.project_invitation import ProjectInvitation
from app.models.user import User
from app.models.user_platform_role import UserPlatformRole
from app.models.user_project_role import UserProjectRole
from app.repositories.audit_repository import AuditRepository
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.platform_role_repository import PlatformRoleRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.user_repository import UserRepository
from app.schemas.platform_admin import (
    FinanceApproverAssignRequest,
    FinanceApproverListResponse,
    FinanceApproverMutationResponse,
    FinanceApproverMutationStatus,
    FinanceApproverRead,
    FinanceApproverRevokeRequest,
    InvitationStatus,
    PlatformAdminAssignmentRead,
    PlatformAdminAssignRequest,
    PlatformAdminListResponse,
    PlatformAdminMutationResponse,
    PlatformAdminUserListResponse,
    PlatformAdminUserSummary,
    PlatformProjectAdminMemberRead,
    PlatformProjectAssignAdminRequest,
    PlatformProjectCreateRequest,
    PlatformProjectCreateResponse,
    PlatformProjectDetailResponse,
    PlatformProjectInvitationSummaryRead,
    PlatformProjectListResponse,
    PlatformProjectSummary,
)
from app.schemas.project import ProjectStatus
from app.services.email_service import EmailService
from app.services.invitation_service import InvitationService


class PlatformAdminService:
    """Authoritative server-side Platform Administration operations."""

    def __init__(
        self,
        *,
        platform_role_repo: PlatformRoleRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        project_repo: ProjectRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        invitation_repo: InvitationRepository | None = None,
        email_service: EmailService | None = None,
        invitation_service: InvitationService | None = None,
    ) -> None:
        self._platform_role_repo = platform_role_repo or PlatformRoleRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._invitation_repo = invitation_repo or InvitationRepository()
        self._email_service = email_service or EmailService()
        self._invitation_service = invitation_service or InvitationService(
            invitation_repo=self._invitation_repo,
            project_repo=self._project_repo,
            membership_repo=self._membership_repo,
            user_repo=self._user_repo,
            audit_repo=self._audit_repo,
            email_service=self._email_service,
        )

    @staticmethod
    def _to_assignment_dto(row: UserPlatformRole) -> PlatformAdminAssignmentRead:
        return PlatformAdminAssignmentRead(
            id=row.id,
            user_id=row.user_id,
            user_email=row.user.email,
            user_display_name=row.user.display_name,
            user_is_active=row.user.is_active,
            role_code=PlatformRoleCode(row.platform_role.code),
            is_active=row.is_active,
            assigned_by_user_id=row.assigned_by_user_id,
            assigned_at=row.assigned_at,
            deactivated_at=row.deactivated_at,
        )

    def bootstrap_platform_admin_cli(
        self,
        session: Session,
        *,
        email: str,
        display_name: str | None = None,
        password: str | None = None,
        settings: Settings,
    ) -> tuple[User, bool]:
        """Provision first PLATFORM_ADMINISTRATOR strictly when zero active admins exist."""
        normalized_email = normalize_email(email)
        if not normalized_email or "@" not in normalized_email:
            raise ValueError("A valid email address is required.")

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        session.expire_all()

        active_count = self._platform_role_repo.count_active_by_code(
            session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        if active_count > 0:
            raise ValueError(
                "Initial Platform Administrator bootstrap is locked because at least one active "
                "PLATFORM_ADMINISTRATOR already exists. Provision additional administrators via "
                "the Platform Administration APIs."
            )

        platform_role = self._platform_role_repo.get_role_by_code(
            session, PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        if platform_role is None:
            raise ValueError(
                "Platform role 'PLATFORM_ADMINISTRATOR' is missing from database seed data."
            )

        user = self._user_repo.get_by_email(session, normalized_email)
        created_user = False
        if user is None:
            if password is None or display_name is None:
                raise ValueError(
                    f"User '{normalized_email}' does not exist. Re-run with --create-if-missing "
                    "to interactively provision their account securely."
                )
            cleaned_name = display_name.strip()
            if not cleaned_name:
                raise ValueError("Display name must not be blank.")
            validate_password_policy(password)
            pw_hash = hash_password(password, settings)
            user = self._user_repo.create(
                session,
                email=normalized_email,
                password_hash=pw_hash,
                display_name=cleaned_name,
                is_active=True,
            )
            created_user = True
            self._audit_repo.create_event(
                session,
                action="USER_CREATED_CLI",
                entity_type="user",
                entity_id=str(user.id),
                actor_user_id=user.id,
                actor_role_code="CLI_OPERATOR",
                details={"email": user.email, "is_active": True, "bootstrap_admin": True},
            )
        elif not user.is_active:
            raise ValueError(
                f"Cannot grant PLATFORM_ADMINISTRATOR to inactive user '{normalized_email}'."
            )

        assignment = self._platform_role_repo.create_assignment(
            session,
            user_id=user.id,
            platform_role_id=platform_role.id,
            assigned_by_user_id=None,
        )
        self._audit_repo.create_event(
            session,
            action="PLATFORM_ADMIN_BOOTSTRAPPED",
            entity_type="user_platform_role",
            entity_id=str(assignment.id),
            actor_user_id=user.id,
            actor_role_code="CLI_OPERATOR",
            details={
                "target_user_id": str(user.id),
                "target_email": user.email,
                "role_code": PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                "via_cli": True,
            },
        )
        session.commit()
        session.refresh(user)
        return user, created_user

    def list_installation_users(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        search: str | None = None,
        limit: int = 100,
    ) -> PlatformAdminUserListResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_LIST):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to list installation users.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        users = self._user_repo.list_active_for_assignment(session, search=search, limit=limit)
        active_admins = {
            row.user_id
            for row in self._platform_role_repo.list_assignments(session, include_inactive=False)
        }
        active_finance_approvers = self._membership_repo.list_active_user_ids_by_role(
            session, role_code=RoleCode.FINANCE_APPROVER
        )
        items = [
            PlatformAdminUserSummary(
                id=u.id,
                email=u.email,
                display_name=u.display_name,
                is_active=u.is_active,
                is_platform_admin=u.id in active_admins,
                is_finance_approver=u.id in active_finance_approvers,
                created_at=u.created_at,
            )
            for u in users
        ]
        return PlatformAdminUserListResponse(items=items, total=len(items))

    def list_platform_admins(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        include_inactive: bool = False,
    ) -> PlatformAdminListResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to view Platform Administrators.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        rows = self._platform_role_repo.list_assignments(
            session, include_inactive=include_inactive
        )
        active_count = self._platform_role_repo.count_active_by_code(
            session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        items = [self._to_assignment_dto(r) for r in rows]
        return PlatformAdminListResponse(
            items=items,
            active_count=active_count,
            total=len(items),
        )

    def grant_platform_admin(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        payload: PlatformAdminAssignRequest,
        request_id: str | None = None,
    ) -> PlatformAdminMutationResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to assign Platform Administrators.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if payload.user_id is None and payload.email is None:
            raise AppError(
                code="TARGET_USER_REQUIRED",
                message="Provide either user_id or email for Platform Administrator assignment.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        session.expire_all()

        target_user: User | None = None
        if payload.user_id is not None:
            target_user = self._user_repo.get_by_id(session, payload.user_id)
        elif payload.email is not None:
            target_user = self._user_repo.get_by_email(session, normalize_email(str(payload.email)))

        if target_user is None:
            raise AppError(
                code="USER_NOT_FOUND",
                message="Target user account was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not target_user.is_active:
            raise AppError(
                code="USER_INACTIVE",
                message=(
                    "Inactive user accounts cannot be granted Platform Administrator privileges."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        # Bidirectional separation: active FINANCE_APPROVER users cannot become PLATFORM_ADMIN.
        if self._membership_repo.has_active_role_for_user(
            session,
            user_id=target_user.id,
            role_code=RoleCode.FINANCE_APPROVER,
        ):
            raise AppError(
                code="FINANCE_APPROVER_INELIGIBLE_FOR_PLATFORM_ADMIN",
                message=(
                    "Users holding an active FINANCE_APPROVER membership on any project "
                    "cannot be granted Platform Administrator privileges."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        platform_role = self._platform_role_repo.get_role_by_code(
            session, PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        assert platform_role is not None

        existing = self._platform_role_repo.get_active_assignment(
            session,
            user_id=target_user.id,
            platform_role_id=platform_role.id,
            for_update=True,
        )
        if existing is not None:
            active_count = self._platform_role_repo.count_active_by_code(
                session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
            )
            return PlatformAdminMutationResponse(
                assignment=self._to_assignment_dto(existing),
                mutation_status="UNCHANGED",
                active_platform_admin_count=active_count,
            )

        created = self._platform_role_repo.create_assignment(
            session,
            user_id=target_user.id,
            platform_role_id=platform_role.id,
            assigned_by_user_id=auth.user_id,
        )
        self._audit_repo.create_event(
            session,
            action="PLATFORM_ROLE_ASSIGNED",
            entity_type="user_platform_role",
            entity_id=str(created.id),
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            request_id=request_id,
            details={
                "target_user_id": str(target_user.id),
                "target_email": target_user.email,
                "role_code": PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            },
        )
        session.commit()
        reloaded = self._platform_role_repo.get_active_assignment(
            session,
            user_id=target_user.id,
            platform_role_id=platform_role.id,
        )
        assert reloaded is not None
        active_count = self._platform_role_repo.count_active_by_code(
            session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        return PlatformAdminMutationResponse(
            assignment=self._to_assignment_dto(reloaded),
            mutation_status="ASSIGNED",
            active_platform_admin_count=active_count,
        )

    def revoke_platform_admin(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        target_user_id: uuid.UUID,
        request_id: str | None = None,
    ) -> PlatformAdminMutationResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to revoke Platform Administrators.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        session.expire_all()

        platform_role = self._platform_role_repo.get_role_by_code(
            session, PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        assert platform_role is not None

        existing = self._platform_role_repo.get_active_assignment(
            session,
            user_id=target_user_id,
            platform_role_id=platform_role.id,
            for_update=True,
        )
        if existing is None:
            raise AppError(
                code="PLATFORM_ADMIN_NOT_FOUND",
                message="Active Platform Administrator assignment was not found for this user.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        active_count = self._platform_role_repo.count_active_by_code(
            session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        if active_count <= 1:
            raise AppError(
                code="LAST_PLATFORM_ADMIN_REQUIRED",
                message=(
                    "Cannot revoke the last active Platform Administrator. Assign another "
                    "Platform Administrator before revoking this account."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        target_email = existing.user.email
        self._platform_role_repo.deactivate_assignment(
            session,
            existing,
            deactivated_by_user_id=auth.user_id,
        )
        self._user_repo.increment_token_version(session, target_user_id)
        self._audit_repo.create_event(
            session,
            action="PLATFORM_ROLE_DEACTIVATED",
            entity_type="user_platform_role",
            entity_id=str(existing.id),
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            request_id=request_id,
            details={
                "target_user_id": str(target_user_id),
                "target_email": target_email,
                "role_code": PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            },
        )
        session.commit()
        session.refresh(existing)
        new_active_count = self._platform_role_repo.count_active_by_code(
            session, role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR
        )
        return PlatformAdminMutationResponse(
            assignment=self._to_assignment_dto(existing),
            mutation_status="DEACTIVATED",
            active_platform_admin_count=new_active_count,
        )

    @staticmethod
    def _effective_invitation_status(inv: ProjectInvitation) -> InvitationStatus:
        if inv.status == "PENDING" and inv.expires_at <= utc_now():
            return "EXPIRED"
        if inv.status == "ACCEPTED":
            return "ACCEPTED"
        if inv.status == "REVOKED":
            return "REVOKED"
        if inv.status == "EXPIRED":
            return "EXPIRED"
        return "PENDING"

    @classmethod
    def _to_invitation_summary_dto(
        cls, inv: ProjectInvitation
    ) -> PlatformProjectInvitationSummaryRead:
        return PlatformProjectInvitationSummaryRead(
            id=inv.id,
            invited_email=inv.invited_email,
            role_code=RoleCode(inv.role.code),
            status=cls._effective_invitation_status(inv),
            expires_at=inv.expires_at,
            created_at=inv.created_at,
            accepted_at=inv.accepted_at,
            revoked_at=inv.revoked_at,
        )

    def _build_project_detail(
        self, session: Session, *, project: Project
    ) -> PlatformProjectDetailResponse:
        admin_rows, _ = self._membership_repo.list_for_project(
            session,
            project_id=project.id,
            include_inactive=False,
            role_code=RoleCode.PROJECT_ADMINISTRATOR,
            limit=200,
            offset=0,
        )
        inv_rows = self._invitation_repo.list_for_project(session, project_id=project.id)
        pending_inv_count = sum(
            1 for inv in inv_rows if self._effective_invitation_status(inv) == "PENDING"
        )
        contractor_count = self._project_repo.count_active_contractors(
            session, project_id=project.id
        )
        member_count = self._project_repo.count_active_members(
            session, project_id=project.id
        )
        active_wp_count = self._project_repo.count_active_work_packages(
            session, project_id=project.id
        )
        confirmed_res_count = self._project_repo.count_confirmed_reservations(
            session, project_id=project.id
        )
        status_val: ProjectStatus = "ARCHIVED" if project.status == "ARCHIVED" else "ACTIVE"
        summary = PlatformProjectSummary(
            id=project.id,
            name=project.name,
            description=project.description,
            status=status_val,
            created_by=project.created_by,
            active_admin_count=len(admin_rows),
            active_contractor_count=contractor_count,
            active_member_count=member_count,
            pending_invitation_count=pending_inv_count,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
        admins = [
            PlatformProjectAdminMemberRead(
                membership_id=row.id,
                user_id=row.user_id,
                user_email=row.user.email,
                user_display_name=row.user.display_name,
                is_active=row.is_active,
                assigned_at=row.created_at,
            )
            for row in admin_rows
        ]
        invites = [self._to_invitation_summary_dto(inv) for inv in inv_rows]
        return PlatformProjectDetailResponse(
            project=summary,
            project_admins=admins,
            invitations=invites,
            active_work_package_count=active_wp_count,
            confirmed_reservation_count=confirmed_res_count,
        )

    def _resolve_active_user(
        self,
        session: Session,
        *,
        user_id: uuid.UUID | None,
        email: str | None,
    ) -> User:
        target: User | None = None
        if user_id is not None:
            target = self._user_repo.get_by_id(session, user_id)
        elif email is not None:
            target = self._user_repo.get_by_email(session, normalize_email(email))
        if target is None:
            raise AppError(
                code="USER_NOT_FOUND",
                message="Target user account was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not target.is_active:
            raise AppError(
                code="USER_INACTIVE",
                message="Target user account is inactive and cannot be assigned.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return target

    def list_projects(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        status_filter: ProjectStatus | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> PlatformProjectListResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_LIST):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to list installation projects.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        rows, total = self._project_repo.list_all_for_platform(
            session,
            status_filter=status_filter,
            search=search,
            limit=limit,
            offset=offset,
        )
        items = [
            PlatformProjectSummary(
                id=proj.id,
                name=proj.name,
                description=proj.description,
                status="ARCHIVED" if proj.status == "ARCHIVED" else "ACTIVE",
                created_by=proj.created_by,
                active_admin_count=admin_count,
                active_contractor_count=contractor_count,
                active_member_count=member_count,
                pending_invitation_count=pending_inv_count,
                created_at=proj.created_at,
                updated_at=proj.updated_at,
            )
            for proj, admin_count, contractor_count, member_count, pending_inv_count in rows
        ]
        return PlatformProjectListResponse(items=items, total=total, limit=limit, offset=offset)

    def get_project_detail(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
    ) -> PlatformProjectDetailResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_LIST):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to inspect installation projects.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return self._build_project_detail(session, project=project)

    def create_project(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        payload: PlatformProjectCreateRequest,
        settings: Settings | None = None,
        request_id: str | None = None,
    ) -> PlatformProjectCreateResponse:
        """Atomically create a project and assign or invite its initial PROJECT_ADMINISTRATOR."""
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_CREATE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to create projects.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        resolved_settings = settings or get_settings()

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        session.expire_all()

        existing_proj = self._project_repo.get_by_name_ci(session, payload.name)
        if existing_proj is not None:
            raise AppError(
                code="PROJECT_NAME_EXISTS",
                message=f"A project named '{payload.name}' already exists.",
                status_code=status.HTTP_409_CONFLICT,
            )

        raw_invitation_token: str | None = None
        created_invitation: ProjectInvitation | None = None

        if payload.send_invitation:
            assert payload.initial_admin_email is not None
            invited_email = str(payload.initial_admin_email)
            try:
                project = self._project_repo.create(
                    session,
                    name=payload.name,
                    description=payload.description,
                    created_by=auth.user_id,
                )
                acquire_project_advisory_lock(
                    session,
                    namespace=LOCK_NAMESPACE_MEMBERSHIP,
                    project_id=project.id,
                )
                created_invitation, raw_invitation_token = (
                    self._invitation_service.create_invitation_in_tx(
                        session,
                        project=project,
                        invited_email=invited_email,
                        actor_user_id=auth.user_id,
                        actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                        settings=resolved_settings,
                        request_id=request_id,
                    )
                )
                self._audit_repo.create_event(
                    session,
                    project_id=project.id,
                    actor_user_id=auth.user_id,
                    actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                    action="PROJECT_CREATED",
                    entity_type="project",
                    entity_id=str(project.id),
                    request_id=request_id,
                    details={
                        "name": project.name,
                        "status": project.status,
                        "assignment_mode": "INVITATION_ISSUED",
                        "initial_admin_email": invited_email,
                        "invitation_id": str(created_invitation.id),
                    },
                )
                session.commit()
            except AppError:
                session.rollback()
                raise
            except IntegrityError as exc:
                session.rollback()
                raise AppError(
                    code="PROJECT_CREATION_CONFLICT",
                    message="Could not create project due to a uniqueness conflict.",
                    status_code=status.HTTP_409_CONFLICT,
                ) from exc
            except Exception:
                session.rollback()
                raise

            reloaded_project = self._project_repo.get_by_id(session, project.id)
            assert reloaded_project is not None
            assert created_invitation is not None
            assert raw_invitation_token is not None

            delivery, fallback_url = self._invitation_service.deliver_invitation_after_commit(
                settings=resolved_settings,
                recipient_email=invited_email,
                project_name=reloaded_project.name,
                raw_token=raw_invitation_token,
                expires_at=created_invitation.expires_at,
                inviter_email=auth.user_email,
            )
            detail = self._build_project_detail(session, project=reloaded_project)
            return PlatformProjectCreateResponse(
                project=detail,
                assignment_mode="INVITATION_ISSUED",
                invitation_delivery_status=delivery.status,
                invitation_delivery_error=delivery.error,
                one_time_invitation_url=fallback_url,
            )

        target_admin = (
            self._resolve_active_user(
                session,
                user_id=auth.user_id,
                email=None,
            )
            if payload.assign_creator_as_project_admin
            else self._resolve_active_user(
                session,
                user_id=payload.initial_admin_user_id,
                email=str(payload.initial_admin_email) if payload.initial_admin_email else None,
            )
        )
        pa_role = self._membership_repo.get_role_by_code(
            session, RoleCode.PROJECT_ADMINISTRATOR
        )
        assert pa_role is not None

        try:
            project = self._project_repo.create(
                session,
                name=payload.name,
                description=payload.description,
                created_by=auth.user_id,
            )
            acquire_project_advisory_lock(
                session,
                namespace=LOCK_NAMESPACE_MEMBERSHIP,
                project_id=project.id,
            )
            membership = self._membership_repo.create(
                session,
                user_id=target_admin.id,
                project_id=project.id,
                role_id=pa_role.id,
                contractor_id=None,
                assigned_by_user_id=auth.user_id,
            )
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=auth.user_id,
                actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                action="PROJECT_CREATED",
                entity_type="project",
                entity_id=str(project.id),
                request_id=request_id,
                details={
                    "name": project.name,
                    "status": project.status,
                    "assignment_mode": "DIRECT_MEMBERSHIP",
                    "self_assigned": payload.assign_creator_as_project_admin,
                    "initial_admin_user_id": str(target_admin.id),
                    "initial_admin_email": target_admin.email,
                },
            )
            self._audit_repo.create_event(
                session,
                project_id=project.id,
                actor_user_id=auth.user_id,
                actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
                action="PROJECT_ADMIN_BOOTSTRAPPED",
                entity_type="user_project_role",
                entity_id=str(membership.id),
                request_id=request_id,
                details={
                    "target_user_id": str(target_admin.id),
                    "target_email": target_admin.email,
                    "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                    "self_assigned": payload.assign_creator_as_project_admin,
                },
            )
            session.commit()
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="PROJECT_CREATION_CONFLICT",
                message="Could not create project due to a uniqueness conflict.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except Exception:
            session.rollback()
            raise

        reloaded_project = self._project_repo.get_by_id(session, project.id)
        assert reloaded_project is not None
        detail = self._build_project_detail(session, project=reloaded_project)
        return PlatformProjectCreateResponse(
            project=detail,
            assignment_mode="DIRECT_MEMBERSHIP",
            creator_assigned_as_project_admin=payload.assign_creator_as_project_admin,
        )

    def assign_project_admin(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        payload: PlatformProjectAssignAdminRequest,
        request_id: str | None = None,
    ) -> PlatformProjectDetailResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to assign Project Administrators.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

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
                message="Archived projects are read-only; Project Administrators cannot be added.",
                status_code=status.HTTP_409_CONFLICT,
            )

        target_user = self._resolve_active_user(
            session,
            user_id=payload.user_id,
            email=str(payload.email) if payload.email else None,
        )
        pa_role = self._membership_repo.get_role_by_code(
            session, RoleCode.PROJECT_ADMINISTRATOR
        )
        assert pa_role is not None

        existing_active = self._membership_repo.get_active_for_user_project(
            session,
            user_id=target_user.id,
            project_id=project.id,
            for_update=True,
        )
        if existing_active is not None:
            if existing_active.role_id == pa_role.id:
                return self._build_project_detail(session, project=project)
            raise AppError(
                code="EXISTING_PROJECT_ROLE_CONFLICT",
                message=(
                    f"User '{target_user.email}' already holds active role "
                    f"'{existing_active.role.code}' on this project."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        prior_pa = self._membership_repo.get_by_user_project_role(
            session,
            user_id=target_user.id,
            project_id=project.id,
            role_id=pa_role.id,
            for_update=True,
        )
        if prior_pa is not None:
            prior_pa.is_active = True
            prior_pa.contractor_id = None
            prior_pa.assigned_by_user_id = auth.user_id
            prior_pa.deactivated_at = None
            prior_pa.deactivated_by_user_id = None
            session.flush()
            membership = prior_pa
        else:
            membership = self._membership_repo.create(
                session,
                user_id=target_user.id,
                project_id=project.id,
                role_id=pa_role.id,
                contractor_id=None,
                assigned_by_user_id=auth.user_id,
            )

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            action="PROJECT_MEMBERSHIP_ASSIGNED",
            entity_type="user_project_role",
            entity_id=str(membership.id),
            request_id=request_id,
            details={
                "target_user_id": str(target_user.id),
                "target_email": target_user.email,
                "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                "via_platform_admin": True,
            },
        )
        session.commit()
        reloaded = self._project_repo.get_by_id(session, project.id)
        assert reloaded is not None
        return self._build_project_detail(session, project=reloaded)

    def archive_project(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        request_id: str | None = None,
    ) -> PlatformProjectDetailResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to archive projects.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

        project = self._project_repo.get_by_id(session, project_id)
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
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            action="PLATFORM_PROJECT_ARCHIVED",
            entity_type="project",
            entity_id=str(project.id),
            request_id=request_id,
            details={"before": {"status": "ACTIVE"}, "after": {"status": "ARCHIVED"}},
        )
        session.commit()
        reloaded = self._project_repo.get_by_id(session, project.id)
        assert reloaded is not None
        return self._build_project_detail(session, project=reloaded)

    @staticmethod
    def _to_finance_approver_dto(row: UserProjectRole) -> FinanceApproverRead:
        return FinanceApproverRead(
            membership_id=row.id,
            project_id=row.project_id,
            user_id=row.user_id,
            user_email=row.user.email,
            user_display_name=row.user.display_name,
            user_is_active=row.user.is_active,
            role_code=RoleCode(row.role.code),
            is_active=row.is_active,
            assigned_by_user_id=row.assigned_by_user_id,
            assigned_at=row.created_at,
            deactivated_at=row.deactivated_at,
            deactivated_by_user_id=row.deactivated_by_user_id,
        )

    def list_finance_approvers(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        include_inactive: bool = True,
    ) -> FinanceApproverListResponse:
        """List active (and optionally historical) FINANCE_APPROVER memberships on a project."""
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_LIST):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to list project Finance Approvers.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        rows, total = self._membership_repo.list_for_project(
            session,
            project_id=project_id,
            include_inactive=include_inactive,
            role_code=RoleCode.FINANCE_APPROVER,
            limit=200,
            offset=0,
        )
        active_count = sum(1 for row in rows if row.is_active)
        return FinanceApproverListResponse(
            items=[self._to_finance_approver_dto(r) for r in rows],
            active_count=active_count,
            total=total,
        )

    def assign_finance_approver(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        payload: FinanceApproverAssignRequest,
        request_id: str | None = None,
    ) -> FinanceApproverMutationResponse:
        """Assign or reactivate a project-scoped FINANCE_APPROVER under locks 1000 -> 1001."""
        if not auth.has_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to assign Finance Approvers.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if payload.user_id == auth.user_id:
            raise AppError(
                code="SELF_FINANCE_ROLE_MUTATION_DENIED",
                message="Platform Administrators cannot assign FINANCE_APPROVER to themselves.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Canonical lock order: LOCK_NAMESPACE_PLATFORM_ADMIN (1000) -> MEMBERSHIP (1001).
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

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
                message="Archived projects are read-only; Finance Approvers cannot be assigned.",
                status_code=status.HTTP_409_CONFLICT,
            )

        target_user = self._user_repo.get_by_id(session, payload.user_id)
        if target_user is None:
            raise AppError(
                code="USER_NOT_FOUND",
                message="Target user account was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if not target_user.is_active:
            raise AppError(
                code="USER_INACTIVE",
                message="Inactive user accounts cannot be assigned FINANCE_APPROVER.",
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            )

        # Bidirectional separation: active PLATFORM_ADMINISTRATOR cannot become FINANCE_APPROVER.
        if self._platform_role_repo.list_active_for_user(session, user_id=target_user.id):
            raise AppError(
                code="PLATFORM_ADMIN_INELIGIBLE_FOR_FINANCE_ROLE",
                message=(
                    "Users holding active PLATFORM_ADMINISTRATOR status cannot be assigned "
                    "the FINANCE_APPROVER role."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        fa_role = self._membership_repo.get_role_by_code(session, RoleCode.FINANCE_APPROVER)
        if fa_role is None:
            raise AppError(
                code="ROLE_NOT_FOUND",
                message="Official role 'FINANCE_APPROVER' is missing from database seed data.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        existing_active = self._membership_repo.get_active_for_user_project(
            session,
            user_id=target_user.id,
            project_id=project.id,
            for_update=True,
        )
        if existing_active is not None:
            if existing_active.role_id == fa_role.id:
                raise AppError(
                    code="DUPLICATE_ACTIVE_FINANCE_APPROVER",
                    message=(
                        f"User '{target_user.email}' already holds an active FINANCE_APPROVER "
                        "membership on this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="ACTIVE_CONFLICTING_PROJECT_ROLE",
                message=(
                    f"User '{target_user.email}' already holds active role "
                    f"'{existing_active.role.code}' on this project."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        prior_fa = self._membership_repo.get_by_user_project_role(
            session,
            user_id=target_user.id,
            project_id=project.id,
            role_id=fa_role.id,
            for_update=True,
        )
        mutation_status: FinanceApproverMutationStatus
        if prior_fa is not None:
            now = utc_now()
            prior_fa.is_active = True
            prior_fa.contractor_id = None
            prior_fa.assigned_by_user_id = auth.user_id
            prior_fa.deactivated_at = None
            prior_fa.deactivated_by_user_id = None
            prior_fa.updated_at = now
            session.flush()
            membership = prior_fa
            mutation_status = "REACTIVATED"
        else:
            membership = self._membership_repo.create(
                session,
                user_id=target_user.id,
                project_id=project.id,
                role_id=fa_role.id,
                contractor_id=None,
                assigned_by_user_id=auth.user_id,
            )
            mutation_status = "ASSIGNED"

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            action="FINANCE_APPROVER_ASSIGNED",
            entity_type="user_project_role",
            entity_id=str(membership.id),
            request_id=request_id,
            details={
                "actor_user_id": str(auth.user_id),
                "target_user_id": str(target_user.id),
                "target_email": target_user.email,
                "project_id": str(project.id),
                "role_code": RoleCode.FINANCE_APPROVER.value,
                "action": "FINANCE_APPROVER_ASSIGNED",
                "reason": payload.reason,
                "reactivated": mutation_status == "REACTIVATED",
            },
        )
        session.commit()
        reloaded = self._membership_repo.get_by_id_in_project(
            session, membership_id=membership.id, project_id=project.id
        )
        assert reloaded is not None
        return FinanceApproverMutationResponse(
            assignment=self._to_finance_approver_dto(reloaded),
            mutation_status=mutation_status,
        )

    def revoke_finance_approver(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        target_user_id: uuid.UUID,
        payload: FinanceApproverRevokeRequest,
        request_id: str | None = None,
    ) -> FinanceApproverMutationResponse:
        """Soft-deactivate a project-scoped FINANCE_APPROVER under locks 1000 -> 1001."""
        if not auth.has_permission(PlatformPermission.PLATFORM_ADMIN_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to revoke Finance Approvers.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if target_user_id == auth.user_id:
            raise AppError(
                code="SELF_FINANCE_ROLE_MUTATION_DENIED",
                message="Platform Administrators cannot revoke FINANCE_APPROVER from themselves.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        # Canonical lock order: LOCK_NAMESPACE_PLATFORM_ADMIN (1000) -> MEMBERSHIP (1001).
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_PLATFORM_ADMIN,
            project_id=PLATFORM_GLOBAL_LOCK_ID,
        )
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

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
                message="Archived projects are read-only; Finance Approvers cannot be revoked.",
                status_code=status.HTTP_409_CONFLICT,
            )

        fa_role = self._membership_repo.get_role_by_code(session, RoleCode.FINANCE_APPROVER)
        if fa_role is None:
            raise AppError(
                code="ROLE_NOT_FOUND",
                message="Official role 'FINANCE_APPROVER' is missing from database seed data.",
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        membership = self._membership_repo.get_by_user_project_role(
            session,
            user_id=target_user_id,
            project_id=project.id,
            role_id=fa_role.id,
            for_update=True,
        )
        if membership is None or not membership.is_active:
            raise AppError(
                code="FINANCE_APPROVER_NOT_FOUND",
                message="Active FINANCE_APPROVER membership was not found for this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        target_email = membership.user.email
        now = utc_now()
        membership.is_active = False
        membership.deactivated_at = now
        membership.deactivated_by_user_id = auth.user_id
        membership.updated_at = now
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            action="FINANCE_APPROVER_REVOKED",
            entity_type="user_project_role",
            entity_id=str(membership.id),
            request_id=request_id,
            details={
                "actor_user_id": str(auth.user_id),
                "target_user_id": str(target_user_id),
                "target_email": target_email,
                "project_id": str(project.id),
                "role_code": RoleCode.FINANCE_APPROVER.value,
                "action": "FINANCE_APPROVER_REVOKED",
                "reason": payload.reason,
            },
        )
        session.commit()
        reloaded = self._membership_repo.get_by_id_in_project(
            session, membership_id=membership.id, project_id=project.id
        )
        assert reloaded is not None
        return FinanceApproverMutationResponse(
            assignment=self._to_finance_approver_dto(reloaded),
            mutation_status="DEACTIVATED",
        )

