"""EvidenceSubmission ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.evidence import Evidence
    from app.models.human_decision import HumanDecision
    from app.models.user import User
    from app.models.work_package import WorkPackage


class EvidenceSubmission(UUIDPrimaryKeyMixin, Base):
    """Submission batch grouping uploaded evidence for a work package."""

    __tablename__ = "evidence_submissions"
    __table_args__ = (
        UniqueConstraint(
            "work_package_id",
            "submission_number",
            name="uq_evidence_submission_number",
        ),
        UniqueConstraint(
            "supersedes_submission_id",
            name="uq_evidence_submissions_supersedes_id",
        ),
        CheckConstraint("submission_number >= 1", name="positive_submission_number"),
        CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'SUPERSEDED')",
            name="valid_evidence_submission_status",
        ),
        CheckConstraint(
            "supersedes_submission_id IS NULL OR supersedes_submission_id <> id",
            name="evidence_submission_no_self_supersede",
        ),
        Index("ix_evidence_submissions_work_package_id", "work_package_id"),
        Index(
            "ix_evidence_submissions_supersedes_submission_id",
            "supersedes_submission_id",
        ),
        Index(
            "uq_evidence_submissions_single_active_draft",
            "work_package_id",
            unique=True,
            postgresql_where=text("status = 'DRAFT'"),
        ),
    )

    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    supersedes_submission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence_submissions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    submitted_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submission_number: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="SUBMITTED",
        server_default="SUBMITTED",
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    checklist_snapshot_json: Mapped[list[dict[str, Any]] | None] = mapped_column(
        JSONB,
        nullable=True,
    )

    work_package: Mapped[WorkPackage] = relationship(back_populates="evidence_submissions")
    supersedes_submission: Mapped[EvidenceSubmission | None] = relationship(
        remote_side="EvidenceSubmission.id",
        foreign_keys=[supersedes_submission_id],
    )
    submitter: Mapped[User] = relationship(foreign_keys=[submitted_by])
    evidence_items: Mapped[list[Evidence]] = relationship(
        back_populates="submission",
        cascade="all, delete-orphan",
    )
    human_decision: Mapped[HumanDecision | None] = relationship(
        back_populates="submission",
        uselist=False,
    )
