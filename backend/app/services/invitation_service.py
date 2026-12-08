"""Service for single-use, SHA-256 hashed project onboarding invitations."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import timedelta

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import (
    PlatformAuthContext,
    PlatformPermission,
    PlatformRoleCode,
    RoleCode,
)
from app.core.security import (
    create_access_token,
    hash_password,
    normalize_email,
    validate_password_policy,
)
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_MEMBERSHIP, acquire_project_advisory_lock
from app.models.project import Project
from app.models.project_invitation import ProjectInvitation
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.repositories.invitation_repository import InvitationRepository
from app.repositories.membership_repository import MembershipRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import UserPublic
from app.schemas.invitation import (
    InvitationAcceptResponse,
    InvitationCreateRequest,
    InvitationIssueResponse,
    InvitationPreviewResponse,
    InvitationRegisterAndAcceptRequest,
    InvitationRevokeResponse,
)
from app.schemas.platform_admin import (
    InvitationStatus,
    PlatformProjectInvitationSummaryRead,
)
from app.services.email_service import EmailDeliveryResult, EmailService


def generate_invitation_token() -> str:
    """Return a high-entropy cryptographic URL-safe raw invitation token."""
    return secrets.token_urlsafe(32)


def hash_invitation_token(raw_token: str) -> str:
    """Compute SHA-256 hex digest so raw invitation tokens are never stored."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def build_invitation_fragment_url(*, settings: Settings, raw_token: str) -> str:
    """Construct invitation URL carrying raw token strictly in the URL fragment."""
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/invitations/accept#token={raw_token}"


def _raise_generic_unavailable() -> AppError:
    return AppError(
        code="INVITATION_UNAVAILABLE",
        message="This invitation could not be verified or completed with the supplied details.",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


class InvitationService:
    """Handles issuance, SMTP/fallback delivery, preview, acceptance, and revocation."""

    def __init__(
        self,
        *,
        invitation_repo: InvitationRepository | None = None,
        project_repo: ProjectRepository | None = None,
        membership_repo: MembershipRepository | None = None,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        email_service: EmailService | None = None,
    ) -> None:
        self._invitation_repo = invitation_repo or InvitationRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._membership_repo = membership_repo or MembershipRepository()
        self._user_repo = user_repo or UserRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._email_service = email_service or EmailService()

    @staticmethod
    def to_summary_dto(row: ProjectInvitation) -> PlatformProjectInvitationSummaryRead:
        status_value: InvitationStatus = (
            "ACCEPTED"
            if row.status == "ACCEPTED"
            else "REVOKED"
            if row.status == "REVOKED"
            else "EXPIRED"
            if row.status == "EXPIRED" or row.expires_at <= utc_now()
            else "PENDING"
        )
        return PlatformProjectInvitationSummaryRead(
            id=row.id,
            invited_email=row.invited_email,
            role_code=RoleCode(row.role.code),
            status=status_value,
            expires_at=row.expires_at,
            created_at=row.created_at,
            accepted_at=row.accepted_at,
            revoked_at=row.revoked_at,
        )

    def create_invitation_in_tx(
        self,
        session: Session,
        *,
        project: Project,
        invited_email: str,
        actor_user_id: uuid.UUID,
        actor_role_code: str,
        settings: Settings,
        expires_in_hours: int | None = None,
        request_id: str | None = None,
    ) -> tuple[ProjectInvitation, str]:
        """Create a single-use PROJECT_ADMINISTRATOR invitation within an open transaction."""
        normalized_email = normalize_email(invited_email)
        pa_role = self._membership_repo.get_role_by_code(
            session, RoleCode.PROJECT_ADMINISTRATOR
        )
        assert pa_role is not None

        existing_user = self._user_repo.get_by_email(session, normalized_email)
        if existing_user is not None:
            active_membership = self._membership_repo.get_active_for_user_project(
                session,
                user_id=existing_user.id,
                project_id=project.id,
                for_update=True,
            )
            if active_membership is not None:
                if active_membership.role_id == pa_role.id:
                    raise AppError(
                        code="ALREADY_PROJECT_ADMIN",
                        message=(
                            f"User '{normalized_email}' is already an active "
                            "PROJECT_ADMINISTRATOR on this project."
                        ),
                        status_code=status.HTTP_409_CONFLICT,
                    )
                raise AppError(
                    code="EXISTING_PROJECT_ROLE_CONFLICT",
                    message=(
                        f"User '{normalized_email}' already holds active role "
                        f"'{active_membership.role.code}' on this project."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

        existing_pending = self._invitation_repo.get_pending_for_project_email(
            session,
            project_id=project.id,
            normalized_email=normalized_email,
            for_update=True,
        )
        if existing_pending is not None:
            if existing_pending.expires_at <= utc_now():
                self._invitation_repo.mark_expired(session, existing_pending)
            else:
                raise AppError(
                    code="INVITATION_ALREADY_PENDING",
                    message=(
                        f"An active invitation is already pending for '{normalized_email}' "
                        "on this project. Revoke it first to issue a replacement."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

        raw_token = generate_invitation_token()
        token_hash = hash_invitation_token(raw_token)
        ttl_hours = expires_in_hours or settings.INVITATION_EXPIRE_HOURS
        expires_at = utc_now() + timedelta(hours=ttl_hours)

        invitation = self._invitation_repo.create(
            session,
            project_id=project.id,
            role_id=pa_role.id,
            invited_email=normalized_email,
            token_hash=token_hash,
            expires_at=expires_at,
            invited_by_user_id=actor_user_id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            action="PROJECT_ADMIN_INVITATION_CREATED",
            entity_type="project_invitation",
            entity_id=str(invitation.id),
            request_id=request_id,
            details={
                "invited_email": normalized_email,
                "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                "expires_at": expires_at.isoformat(),
            },
        )
        return invitation, raw_token

    def deliver_invitation_after_commit(
        self,
        *,
        settings: Settings,
        recipient_email: str,
        project_name: str,
        raw_token: str,
        expires_at,
        inviter_email: str | None,
    ) -> tuple[EmailDeliveryResult, str | None]:
        """Deliver invitation via SMTP post-commit; return fallback URL ONLY when != SENT."""
        invitation_url = build_invitation_fragment_url(
            settings=settings,
            raw_token=raw_token,
        )
        delivery = self._email_service.send_project_admin_invitation(
            settings=settings,
            recipient_email=recipient_email,
            project_name=project_name,
            invitation_url=invitation_url,
            expires_at=expires_at,
            inviter_email=inviter_email,
        )
        fallback_url = invitation_url if delivery.status != "SENT" else None
        return delivery, fallback_url

    def issue_project_admin_invitation(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        payload: InvitationCreateRequest,
        settings: Settings,
        request_id: str | None = None,
    ) -> InvitationIssueResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to issue project invitations.",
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
                message="Archived projects are read-only; invitations cannot be issued.",
                status_code=status.HTTP_409_CONFLICT,
            )

        invitation, raw_token = self.create_invitation_in_tx(
            session,
            project=project,
            invited_email=str(payload.email),
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            settings=settings,
            expires_in_hours=payload.expires_in_hours,
            request_id=request_id,
        )
        session.commit()

        reloaded = self._invitation_repo.get_by_id_in_project(
            session,
            invitation_id=invitation.id,
            project_id=project.id,
        )
        assert reloaded is not None
        delivery, fallback_url = self.deliver_invitation_after_commit(
            settings=settings,
            recipient_email=reloaded.invited_email,
            project_name=project.name,
            raw_token=raw_token,
            expires_at=reloaded.expires_at,
            inviter_email=auth.user_email,
        )
        return InvitationIssueResponse(
            invitation=self.to_summary_dto(reloaded),
            delivery_status=delivery.status,
            delivery_error=delivery.error,
            one_time_invitation_url=fallback_url,
        )

    def revoke_invitation(
        self,
        session: Session,
        *,
        auth: PlatformAuthContext,
        project_id: uuid.UUID,
        invitation_id: uuid.UUID,
        request_id: str | None = None,
    ) -> InvitationRevokeResponse:
        if not auth.has_permission(PlatformPermission.PLATFORM_PROJECT_MANAGE):
            raise AppError(
                code="PERMISSION_DENIED",
                message="Missing platform permission to revoke invitations.",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=project_id,
        )
        session.expire_all()

        invitation = self._invitation_repo.get_by_id_in_project(
            session,
            invitation_id=invitation_id,
            project_id=project_id,
            for_update=True,
        )
        if invitation is None:
            raise AppError(
                code="INVITATION_NOT_FOUND",
                message="Invitation was not found for this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if invitation.status != "PENDING":
            raise AppError(
                code="INVITATION_NOT_PENDING",
                message=f"Invitation is already '{invitation.status}' and cannot be revoked.",
                status_code=status.HTTP_409_CONFLICT,
            )

        self._invitation_repo.mark_revoked(
            session,
            invitation,
            revoked_by_user_id=auth.user_id,
        )
        self._audit_repo.create_event(
            session,
            project_id=project_id,
            actor_user_id=auth.user_id,
            actor_role_code=PlatformRoleCode.PLATFORM_ADMINISTRATOR.value,
            action="PROJECT_ADMIN_INVITATION_REVOKED",
            entity_type="project_invitation",
            entity_id=str(invitation.id),
            request_id=request_id,
            details={
                "invited_email": invitation.invited_email,
                "role_code": RoleCode(invitation.role.code).value,
            },
        )
        session.commit()

        reloaded = self._invitation_repo.get_by_id_in_project(
            session,
            invitation_id=invitation.id,
            project_id=project_id,
        )
        assert reloaded is not None
        return InvitationRevokeResponse(invitation=self.to_summary_dto(reloaded))

    def preview_invitation(
        self,
        session: Session,
        *,
        raw_token: str,
    ) -> InvitationPreviewResponse:
        token_hash = hash_invitation_token(raw_token)
        invitation = self._invitation_repo.get_by_token_hash(
            session,
            token_hash=token_hash,
        )
        if (
            invitation is None
            or invitation.status != "PENDING"
            or invitation.expires_at <= utc_now()
            or invitation.project.status == "ARCHIVED"
            or invitation.role.code != RoleCode.PROJECT_ADMINISTRATOR.value
        ):
            raise _raise_generic_unavailable()

        return InvitationPreviewResponse(
            valid=True,
            project_id=invitation.project_id,
            project_name=invitation.project.name,
            role_code=RoleCode(invitation.role.code),
            invited_email=invitation.invited_email,
            expires_at=invitation.expires_at,
        )

    def _lock_and_validate_pending_invitation(
        self,
        session: Session,
        *,
        token_hash: str,
    ) -> ProjectInvitation:
        """Resolve project scope cleanly then lock under LOCK_NAMESPACE_MEMBERSHIP + FOR UPDATE."""
        initial = self._invitation_repo.get_by_token_hash(
            session,
            token_hash=token_hash,
        )
        if initial is None:
            raise _raise_generic_unavailable()

        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_MEMBERSHIP,
            project_id=initial.project_id,
        )
        session.expire_all()

        invitation = self._invitation_repo.get_by_token_hash(
            session,
            token_hash=token_hash,
            for_update=True,
        )
        if invitation is None:
            raise _raise_generic_unavailable()
        if invitation.status != "PENDING":
            raise _raise_generic_unavailable()
        if invitation.expires_at <= utc_now():
            self._invitation_repo.mark_expired(session, invitation)
            session.commit()
            raise _raise_generic_unavailable()
        if (
            invitation.project.status == "ARCHIVED"
            or invitation.role.code != RoleCode.PROJECT_ADMINISTRATOR.value
        ):
            raise _raise_generic_unavailable()
        return invitation

    def accept_invitation(
        self,
        session: Session,
        *,
        user: User,
        raw_token: str,
        request_id: str | None = None,
    ) -> InvitationAcceptResponse:
        token_hash = hash_invitation_token(raw_token)
        invitation = self._lock_and_validate_pending_invitation(
            session,
            token_hash=token_hash,
        )

        if not user.is_active or normalize_email(user.email) != normalize_email(
            invitation.invited_email
        ):
            raise _raise_generic_unavailable()

        existing_active = self._membership_repo.get_active_for_user_project(
            session,
            user_id=user.id,
            project_id=invitation.project_id,
            for_update=True,
        )
        if existing_active is not None:
            if existing_active.role_id != invitation.role_id:
                raise _raise_generic_unavailable()
        else:
            prior = self._membership_repo.get_by_user_project_role(
                session,
                user_id=user.id,
                project_id=invitation.project_id,
                role_id=invitation.role_id,
                for_update=True,
            )
            if prior is not None:
                prior.is_active = True
                prior.contractor_id = None
                prior.assigned_by_user_id = invitation.invited_by_user_id
                prior.deactivated_at = None
                prior.deactivated_by_user_id = None
                session.flush()
            else:
                self._membership_repo.create(
                    session,
                    user_id=user.id,
                    project_id=invitation.project_id,
                    role_id=invitation.role_id,
                    contractor_id=None,
                    assigned_by_user_id=invitation.invited_by_user_id,
                )

        self._invitation_repo.mark_accepted(
            session,
            invitation,
            accepted_by_user_id=user.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=invitation.project_id,
            actor_user_id=user.id,
            actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
            action="PROJECT_ADMIN_INVITATION_ACCEPTED",
            entity_type="project_invitation",
            entity_id=str(invitation.id),
            request_id=request_id,
            details={
                "invited_email": invitation.invited_email,
                "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                "registration_mode": "EXISTING_USER",
            },
        )
        session.commit()

        return InvitationAcceptResponse(
            project_id=invitation.project_id,
            project_name=invitation.project.name,
            role_code=RoleCode.PROJECT_ADMINISTRATOR,
        )

    def register_and_accept_invitation(
        self,
        session: Session,
        *,
        payload: InvitationRegisterAndAcceptRequest,
        settings: Settings,
        request_id: str | None = None,
    ) -> InvitationAcceptResponse:
        try:
            validate_password_policy(payload.password)
        except ValueError as exc:
            raise AppError(
                code="PASSWORD_POLICY_VIOLATION",
                message=str(exc),
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        token_hash = hash_invitation_token(payload.token)
        invitation = self._lock_and_validate_pending_invitation(
            session,
            token_hash=token_hash,
        )

        # Do NOT disclose whether an account already exists for invited_email.
        existing_user = self._user_repo.get_by_email(
            session, normalize_email(invitation.invited_email)
        )
        if existing_user is not None:
            raise _raise_generic_unavailable()

        new_user = self._user_repo.create(
            session,
            email=normalize_email(invitation.invited_email),
            password_hash=hash_password(payload.password, settings),
            display_name=payload.display_name,
            is_active=True,
        )
        membership = self._membership_repo.create(
            session,
            user_id=new_user.id,
            project_id=invitation.project_id,
            role_id=invitation.role_id,
            contractor_id=None,
            assigned_by_user_id=invitation.invited_by_user_id,
        )
        self._invitation_repo.mark_accepted(
            session,
            invitation,
            accepted_by_user_id=new_user.id,
        )
        self._audit_repo.create_event(
            session,
            project_id=invitation.project_id,
            actor_user_id=new_user.id,
            actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
            action="INVITED_USER_REGISTERED",
            entity_type="user",
            entity_id=str(new_user.id),
            request_id=request_id,
            details={
                "email": new_user.email,
                "assigned_membership_id": str(membership.id),
                "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
            },
        )
        self._audit_repo.create_event(
            session,
            project_id=invitation.project_id,
            actor_user_id=new_user.id,
            actor_role_code=RoleCode.PROJECT_ADMINISTRATOR.value,
            action="PROJECT_ADMIN_INVITATION_ACCEPTED",
            entity_type="project_invitation",
            entity_id=str(invitation.id),
            request_id=request_id,
            details={
                "invited_email": invitation.invited_email,
                "role_code": RoleCode.PROJECT_ADMINISTRATOR.value,
                "registration_mode": "NEW_USER_INVITATION_ONLY",
            },
        )
        session.commit()

        access_token, expires_in = create_access_token(
            user_id=new_user.id,
            token_version=new_user.token_version,
            settings=settings,
        )
        return InvitationAcceptResponse(
            project_id=invitation.project_id,
            project_name=invitation.project.name,
            role_code=RoleCode.PROJECT_ADMINISTRATOR,
            access_token=access_token,
            token_type="bearer",
            expires_in=expires_in,
            user=UserPublic(
                id=new_user.id,
                email=new_user.email,
                display_name=new_user.display_name,
                is_active=new_user.is_active,
                is_platform_admin=False,
                platform_roles=[],
                created_at=new_user.created_at,
                updated_at=new_user.updated_at,
            ),
        )
