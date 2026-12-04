"""Project-scoped user role membership ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.contractor import Contractor
    from app.models.project import Project
    from app.models.role import Role
    from app.models.user import User


class UserProjectRole(UUIDPrimaryKeyMixin, Base):
    """Project-scoped user role, lifecycle metadata, and optional contractor link."""

    __tablename__ = "user_project_roles"
    __table_args__ = (
        UniqueConstraint("user_id", "project_id", "role_id", name="uq_user_project_role"),
        Index(
            "uq_user_project_active_membership",
            "user_id",
            "project_id",
            unique=True,
            postgresql_where=text("is_active IS true"),
        ),
        Index("ix_user_project_roles_user_id", "user_id"),
        Index("ix_user_project_roles_project_id", "project_id"),
        Index("ix_user_project_roles_contractor_id", "contractor_id"),
        Index("ix_user_project_roles_project_active", "project_id", "is_active"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("roles.id", ondelete="RESTRICT"),
        nullable=False,
    )
    contractor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractors.id", ondelete="SET NULL"),
        nullable=True,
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
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
        server_default=func.now(),
    )

    user: Mapped[User] = relationship(
        back_populates="project_roles",
        foreign_keys=[user_id],
    )
    project: Mapped[Project] = relationship(back_populates="user_roles")
    role: Mapped[Role] = relationship(back_populates="user_project_roles")
    contractor: Mapped[Contractor | None] = relationship(back_populates="user_project_roles")
    assigned_by_user: Mapped[User | None] = relationship(foreign_keys=[assigned_by_user_id])
    deactivated_by_user: Mapped[User | None] = relationship(
        foreign_keys=[deactivated_by_user_id]
    )
