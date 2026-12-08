"""UserPlatformRole ORM model assigning global platform roles strictly server-side."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.platform_role import PlatformRole
    from app.models.user import User


class UserPlatformRole(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Server-side assignment of a global platform role to an InfraPulse user."""

    __tablename__ = "user_platform_roles"
    __table_args__ = (
        Index(
            "uq_user_platform_role_active",
            "user_id",
            "platform_role_id",
            unique=True,
            postgresql_where=text("is_active IS true"),
        ),
        Index("ix_user_platform_roles_user_id", "user_id"),
        Index("ix_user_platform_roles_active", "platform_role_id", "is_active"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    platform_role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("platform_roles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    assigned_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    deactivated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(
        back_populates="platform_roles",
        foreign_keys=[user_id],
    )
    platform_role: Mapped[PlatformRole] = relationship(
        back_populates="user_platform_roles",
    )
    assigned_by: Mapped[User | None] = relationship(foreign_keys=[assigned_by_user_id])
    deactivated_by: Mapped[User | None] = relationship(foreign_keys=[deactivated_by_user_id])
