"""User ORM model."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user_platform_role import UserPlatformRole
    from app.models.user_project_role import UserProjectRole


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Authenticated platform user."""

    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_email_lower", text("lower(email)"), unique=True),
    )

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(150), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    token_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )

    project_roles: Mapped[list[UserProjectRole]] = relationship(
        back_populates="user",
        foreign_keys="UserProjectRole.user_id",
        cascade="all, delete-orphan",
    )
    platform_roles: Mapped[list[UserPlatformRole]] = relationship(
        back_populates="user",
        foreign_keys="UserPlatformRole.user_id",
        cascade="all, delete-orphan",
    )
