"""ActivityType ORM model."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Index, String, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.evidence_requirement import EvidenceRequirement
    from app.models.project import Project
    from app.models.work_package import WorkPackage


class ActivityType(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Infrastructure activity catalogue (global defaults or project-scoped)."""

    __tablename__ = "activity_types"
    __table_args__ = (
        Index("ix_activity_types_project_id", "project_id"),
        Index(
            "uq_activity_types_global_code",
            "code",
            unique=True,
            postgresql_where=text("project_id IS NULL"),
        ),
        Index(
            "uq_activity_types_project_code",
            "project_id",
            "code",
            unique=True,
            postgresql_where=text("project_id IS NOT NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=True,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    project: Mapped[Project | None] = relationship()
    evidence_requirements: Mapped[list[EvidenceRequirement]] = relationship(
        back_populates="activity_type",
        cascade="all, delete-orphan",
    )
    work_packages: Mapped[list[WorkPackage]] = relationship(back_populates="activity_type")
