"""Project ORM model."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project_contractor import ProjectContractor
    from app.models.static_zone import StaticZone
    from app.models.user import User
    from app.models.user_project_role import UserProjectRole
    from app.models.work_package import WorkPackage
    from app.models.work_zone import WorkZone


class Project(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Bounded infrastructure programme."""

    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'ARCHIVED')",
            name="valid_project_status",
        ),
        CheckConstraint(
            "zone_mode IN ('DYNAMIC', 'STATIC')",
            name="valid_project_zone_mode",
        ),
        Index("ix_projects_status", "status"),
        Index("ix_projects_zone_mode", "zone_mode"),
        Index("uq_projects_name_lower", text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ACTIVE",
        server_default="ACTIVE",
    )
    zone_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="DYNAMIC",
        server_default="DYNAMIC",
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    user_roles: Mapped[list[UserProjectRole]] = relationship(
        back_populates="project",
        cascade="all, delete-orphan",
    )
    project_contractors: Mapped[list[ProjectContractor]] = relationship(
        back_populates="project",
    )
    work_zones: Mapped[list[WorkZone]] = relationship(back_populates="project")
    static_zones: Mapped[list[StaticZone]] = relationship(back_populates="project")
    work_packages: Mapped[list[WorkPackage]] = relationship(back_populates="project")
