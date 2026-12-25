"""PaymentMilestoneWorkPackage association ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
    from app.models.evidence_submission import EvidenceSubmission
    from app.models.human_decision import HumanDecision
    from app.models.payment_milestone import PaymentMilestone
    from app.models.project import Project
    from app.models.user import User
    from app.models.work_package import WorkPackage


class PaymentMilestoneWorkPackage(UUIDPrimaryKeyMixin, Base):
    """Mandatory Work Package binding for a PaymentMilestone (history-preserving).

    Enforces B3 (at most one active milestone per Work Package) and B5/Q5.1
    (all linked Work Packages are mandatory in Phase 1). Cancelled or unlinked
    associations remain persisted with ``is_active = false``; all FKs use
    ``ON DELETE RESTRICT`` to prevent destruction of financial history.
    """

    __tablename__ = "payment_milestone_work_packages"
    __table_args__ = (
        CheckConstraint("is_mandatory IS true", name="pmwp_mandatory_only"),
        UniqueConstraint("milestone_id", "work_package_id", name="uq_pmwp_milestone_wp"),
        Index(
            "uq_pmwp_active_work_package",
            "work_package_id",
            unique=True,
            postgresql_where=text("is_active IS true"),
        ),
        Index("ix_pmwp_milestone_id", "milestone_id"),
        Index("ix_pmwp_project_id", "project_id"),
        Index("ix_pmwp_contractor_id", "contractor_id"),
        Index("ix_pmwp_work_package_id", "work_package_id"),
    )

    milestone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "payment_milestones.id",
            name="fk_pmwp_milestone",
            ondelete="RESTRICT",
        ),
        nullable=False,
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
    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "work_packages.id",
            name="fk_pmwp_work_package",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    accepted_decision_id_snapshot: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "human_decisions.id",
            name="fk_pmwp_acc_decision",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    accepted_submission_id_snapshot: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "evidence_submissions.id",
            name="fk_pmwp_acc_submission",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    milestone: Mapped[PaymentMilestone] = relationship(back_populates="work_package_links")
    project: Mapped[Project] = relationship()
    contractor: Mapped[Contractor] = relationship()
    work_package: Mapped[WorkPackage] = relationship()
    accepted_decision: Mapped[HumanDecision | None] = relationship(
        foreign_keys=[accepted_decision_id_snapshot]
    )
    accepted_submission: Mapped[EvidenceSubmission | None] = relationship(
        foreign_keys=[accepted_submission_id_snapshot]
    )
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
