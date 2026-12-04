"""Persistence repository for User entities."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.user import User


class UserRepository:
    """Database persistence operations for User accounts."""

    def get_by_id(self, session: Session, user_id: uuid.UUID) -> User | None:
        return session.get(User, user_id)

    def get_by_email(self, session: Session, normalized_email: str) -> User | None:
        stmt = select(User).where(func.lower(User.email) == normalized_email)
        return session.scalar(stmt)

    def list_active_for_assignment(
        self,
        session: Session,
        *,
        search: str | None = None,
        limit: int = 100,
    ) -> list[User]:
        stmt = select(User).where(User.is_active.is_(True))
        if search and search.strip():
            pattern = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                func.lower(User.email).like(pattern)
                | func.lower(User.display_name).like(pattern)
            )
        stmt = stmt.order_by(User.display_name.asc(), User.email.asc()).limit(limit)
        return list(session.scalars(stmt))

    def create(
        self,
        session: Session,
        *,
        email: str,
        password_hash: str,
        display_name: str,
        is_active: bool = True,
    ) -> User:
        user = User(
            email=email,
            password_hash=password_hash,
            display_name=display_name,
            is_active=is_active,
            token_version=1,
        )
        session.add(user)
        session.flush()
        return user

    def update_display_name(self, session: Session, user: User, display_name: str) -> User:
        user.display_name = display_name
        session.flush()
        return user

    def increment_token_version(self, session: Session, user_id: uuid.UUID) -> int:
        """Atomically increment token_version and return the updated value."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(token_version=User.token_version + 1)
            .returning(User.token_version)
        )
        new_version = session.execute(stmt).scalar_one()
        session.flush()
        return int(new_version)

    def update_password_and_increment_token_version(
        self,
        session: Session,
        user_id: uuid.UUID,
        password_hash: str,
    ) -> int:
        """Atomically update password hash and revoke prior tokens."""
        stmt = (
            update(User)
            .where(User.id == user_id)
            .values(
                password_hash=password_hash,
                token_version=User.token_version + 1,
            )
            .returning(User.token_version)
        )
        new_version = session.execute(stmt).scalar_one()
        session.flush()
        return int(new_version)
