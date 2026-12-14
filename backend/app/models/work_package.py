"""WorkPackage ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.activity_type import ActivityType
    from app.models.contractor import Contractor
    from app.models.evidence import Evidence
    from app.models.evidence_submission import EvidenceSubmission
    from app.models.human_decision import HumanDecision
    from app.models.project import Project
    from app.models.reservation import Reservation
    from app.models.static_zone import StaticZone
    from app.models.task_dependency import TaskDependency
    from app.models.user import User
    from app.models.work_zone import WorkZone


class WorkPackage(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Contractor work package linked to dynamic or static zone, activity, and UTC window."""

    __tablename__ = "work_packages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT', 'REQUESTED', 'RESERVED', 'BLOCKED', 'READY_TO_START', "
            "'IN_PROGRESS', 'EVIDENCE_PENDING', 'UNDER_INSPECTION', 'REWORK_REQUIRED', "
            "'ACCEPTED', 'CANCELLED')",
            name="valid_work_package_status",
        ),
        CheckConstraint(
            "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
            name="valid_work_package_assigned_zone_mode",
        ),
        CheckConstraint(
            "(assigned_zone_mode = 'DYNAMIC' AND work_zone_id IS NOT NULL "
            "AND static_zone_id IS NULL) "
            "OR (assigned_zone_mode = 'STATIC' AND static_zone_id IS NOT NULL "
            "AND work_zone_id IS NULL)",
            name="exclusive_work_package_zone_reference",
        ),
        CheckConstraint(
            "planned_start_at < planned_end_at",
            name="work_package_valid_planned_window",
        ),
        Index("ix_work_packages_project_id", "project_id"),
        Index("ix_work_packages_contractor_id", "contractor_id"),
        Index("ix_work_packages_work_zone_id", "work_zone_id"),
        Index("ix_work_packages_static_zone_id", "static_zone_id"),
        Index("ix_work_packages_activity_type_id", "activity_type_id"),
        Index("ix_work_packages_assigned_engineer_id", "assigned_engineer_id"),
        Index("ix_work_packages_status", "status"),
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
    assigned_zone_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="DYNAMIC",
        server_default="DYNAMIC",
    )
    work_zone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    static_zone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("static_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    activity_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("activity_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_engineer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="DRAFT",
        server_default="DRAFT",
    )
    planned_start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    planned_end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship(back_populates="work_packages")
    contractor: Mapped[Contractor] = relationship(back_populates="work_packages")
    work_zone: Mapped[WorkZone | None] = relationship(back_populates="work_packages")
    static_zone: Mapped[StaticZone | None] = relationship(back_populates="work_packages")
    activity_type: Mapped[ActivityType] = relationship(back_populates="work_packages")
    assigned_engineer: Mapped[User | None] = relationship(foreign_keys=[assigned_engineer_id])
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    reservations: Mapped[list[Reservation]] = relationship(back_populates="work_package")
    predecessor_links: Mapped[list[TaskDependency]] = relationship(
        foreign_keys="TaskDependency.successor_work_package_id",
        back_populates="successor",
        cascade="all, delete-orphan",
    )
    successor_links: Mapped[list[TaskDependency]] = relationship(
        foreign_keys="TaskDependency.predecessor_work_package_id",
        back_populates="predecessor",
        cascade="all, delete-orphan",
    )
    evidence_submissions: Mapped[list[EvidenceSubmission]] = relationship(
        back_populates="work_package",
    )
    evidence_items: Mapped[list[Evidence]] = relationship(back_populates="work_package")
    human_decisions: Mapped[list[HumanDecision]] = relationship(back_populates="work_package")

    @property
    def effective_zone_id(self) -> uuid.UUID:
        if self.assigned_zone_mode == "STATIC":
            if self.static_zone_id is None:
                raise ValueError("WorkPackage in STATIC mode is missing static_zone_id.")
            return self.static_zone_id
        if self.work_zone_id is None:
            raise ValueError("WorkPackage in DYNAMIC mode is missing work_zone_id.")
        return self.work_zone_id

    @property
    def effective_zone_name(self) -> str:
        if self.assigned_zone_mode == "STATIC":
            return self.static_zone.name if self.static_zone is not None else "Unknown static zone"
        return self.work_zone.name if self.work_zone is not None else "Unknown work zone"

    @property
    def effective_zone_code(self) -> str | None:
        if self.assigned_zone_mode == "STATIC" and self.static_zone is not None:
            return self.static_zone.zone_code
        return None
