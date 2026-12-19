"""Persistence repository for rotating AuthRefreshSession records."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.auth_refresh_session import AuthRefreshSession


class RefreshSessionRepository:
    """Database persistence operations for hashed refresh sessions."""

    def create(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        family_id: uuid.UUID,
        token_hash: str,
        expires_at: datetime,
    ) -> AuthRefreshSession:
        record = AuthRefreshSession(
            user_id=user_id,
            family_id=family_id,
            token_hash=token_hash,
            expires_at=expires_at,
        )
        session.add(record)
        session.flush()
        return record

    def get_by_token_hash(
        self,
        session: Session,
        token_hash: str,
        *,
        for_update: bool = False,
    ) -> AuthRefreshSession | None:
        stmt = select(AuthRefreshSession).where(AuthRefreshSession.token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        return session.scalar(stmt)

    def revoke_family(
        self,
        session: Session,
        *,
        family_id: uuid.UUID,
        revoked_at: datetime,
    ) -> int:
        stmt = (
            update(AuthRefreshSession)
            .where(
                AuthRefreshSession.family_id == family_id,
                AuthRefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        result = session.execute(stmt)
        session.flush()
        return int(getattr(result, "rowcount", 0) or 0)

    def revoke_all_for_user(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        revoked_at: datetime,
    ) -> int:
        stmt = (
            update(AuthRefreshSession)
            .where(
                AuthRefreshSession.user_id == user_id,
                AuthRefreshSession.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
        )
        result = session.execute(stmt)
        session.flush()
        return int(getattr(result, "rowcount", 0) or 0)
