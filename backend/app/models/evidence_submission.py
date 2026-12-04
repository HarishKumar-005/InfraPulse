"""EvidenceSubmission ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.evidence import Evidence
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
        CheckConstraint("submission_number >= 1", name="positive_submission_number"),
        CheckConstraint(
            "status IN ('DRAFT', 'SUBMITTED', 'SUPERSEDED')",
            name="valid_evidence_submission_status",
        ),
        Index("ix_evidence_submissions_work_package_id", "work_package_id"),
    )

    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="CASCADE"),
        nullable=False,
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

    work_package: Mapped[WorkPackage] = relationship(back_populates="evidence_submissions")
    submitter: Mapped[User] = relationship(foreign_keys=[submitted_by])
    evidence_items: Mapped[list[Evidence]] = relationship(
        back_populates="submission",
        cascade="all, delete-orphan",
    )
