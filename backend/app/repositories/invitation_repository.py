"""Persistence repository for single-use SHA-256 hashed project onboarding invitations."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.db.base import utc_now
from app.models.project_invitation import ProjectInvitation


class InvitationRepository:
    """Database persistence operations for project_invitations."""

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        invitation_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> ProjectInvitation | None:
        stmt = (
            select(ProjectInvitation)
            .options(
                joinedload(ProjectInvitation.project),
                joinedload(ProjectInvitation.role),
            )
            .where(
                ProjectInvitation.id == invitation_id,
                ProjectInvitation.project_id == project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=ProjectInvitation)
        return session.scalar(stmt)

    def get_by_token_hash(
        self,
        session: Session,
        *,
        token_hash: str,
        for_update: bool = False,
    ) -> ProjectInvitation | None:
        stmt = (
            select(ProjectInvitation)
            .options(
                joinedload(ProjectInvitation.project),
                joinedload(ProjectInvitation.role),
            )
            .where(ProjectInvitation.token_hash == token_hash)
        )
        if for_update:
            stmt = stmt.with_for_update(of=ProjectInvitation)
        return session.scalar(stmt)

    def get_pending_for_project_email(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        normalized_email: str,
        for_update: bool = False,
    ) -> ProjectInvitation | None:
        stmt = select(ProjectInvitation).where(
            ProjectInvitation.project_id == project_id,
            func.lower(ProjectInvitation.invited_email) == normalized_email,
            ProjectInvitation.status == "PENDING",
        )
        if for_update:
            stmt = stmt.with_for_update(of=ProjectInvitation)
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> list[ProjectInvitation]:
        stmt = (
            select(ProjectInvitation)
            .options(joinedload(ProjectInvitation.role))
            .where(ProjectInvitation.project_id == project_id)
            .order_by(ProjectInvitation.created_at.desc(), ProjectInvitation.id.desc())
        )
        return list(session.scalars(stmt).unique())

    def create(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        role_id: uuid.UUID,
        invited_email: str,
        token_hash: str,
        expires_at: datetime,
        invited_by_user_id: uuid.UUID | None,
    ) -> ProjectInvitation:
        row = ProjectInvitation(
            project_id=project_id,
            role_id=role_id,
            invited_email=invited_email,
            token_hash=token_hash,
            status="PENDING",
            expires_at=expires_at,
            invited_by_user_id=invited_by_user_id,
        )
        session.add(row)
        session.flush()
        return row

    def mark_accepted(
        self,
        session: Session,
        row: ProjectInvitation,
        *,
        accepted_by_user_id: uuid.UUID,
    ) -> ProjectInvitation:
        row.status = "ACCEPTED"
        row.accepted_by_user_id = accepted_by_user_id
        row.accepted_at = utc_now()
        session.flush()
        return row

    def mark_revoked(
        self,
        session: Session,
        row: ProjectInvitation,
        *,
        revoked_by_user_id: uuid.UUID,
    ) -> ProjectInvitation:
        row.status = "REVOKED"
        row.revoked_by_user_id = revoked_by_user_id
        row.revoked_at = utc_now()
        session.flush()
        return row

    def mark_expired(
        self,
        session: Session,
        row: ProjectInvitation,
    ) -> ProjectInvitation:
        row.status = "EXPIRED"
        session.flush()
        return row
