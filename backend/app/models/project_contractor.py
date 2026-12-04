"""Project–contractor participation association ORM model."""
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
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.contractor import Contractor
    from app.models.project import Project
    from app.models.user import User


class ProjectContractor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Explicit association linking a shared global Contractor to a specific Project."""

    __tablename__ = "project_contractors"
    __table_args__ = (
        UniqueConstraint("project_id", "contractor_id", name="uq_project_contractor"),
        Index("ix_project_contractors_project_id", "project_id"),
        Index("ix_project_contractors_contractor_id", "contractor_id"),
        Index("ix_project_contractors_project_active", "project_id", "is_active"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    contractor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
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

    project: Mapped[Project] = relationship(back_populates="project_contractors")
    contractor: Mapped[Contractor] = relationship(back_populates="project_contractors")
    added_by_user: Mapped[User | None] = relationship(foreign_keys=[added_by_user_id])
    deactivated_by_user: Mapped[User | None] = relationship(
        foreign_keys=[deactivated_by_user_id]
    )
