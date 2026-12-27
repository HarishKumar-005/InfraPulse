"""Evidence metadata ORM model (image bytes live in private SeaweedFS S3 storage)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.ai_finding import AIFinding
    from app.models.capture import CaptureSession
    from app.models.evidence_geofence_check import EvidenceGeofenceCheck
    from app.models.evidence_location import EvidenceLocation
    from app.models.evidence_requirement import EvidenceRequirement
    from app.models.evidence_submission import EvidenceSubmission
    from app.models.user import User
    from app.models.work_package import WorkPackage


class Evidence(UUIDPrimaryKeyMixin, Base):
    """Metadata and private SeaweedFS object key for an uploaded photograph.

    No binary image BLOBs are stored in PostgreSQL.
    """

    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "content_type IN ('image/jpeg', 'image/png')",
            name="allowed_evidence_content_type",
        ),
        CheckConstraint("size_bytes > 0", name="positive_evidence_size"),
        CheckConstraint("char_length(sha256) = 64", name="valid_evidence_sha256_length"),
        CheckConstraint("width > 0 AND height > 0", name="positive_evidence_dimensions"),
        CheckConstraint(
            "status IN ('STORED', 'REJECTED', 'SUPERSEDED')",
            name="valid_evidence_status",
        ),
        Index("ix_evidence_submission_id", "submission_id"),
        Index("ix_evidence_work_package_id", "work_package_id"),
        Index("ix_evidence_requirement_id", "requirement_id"),
        Index("ix_evidence_uploaded_by", "uploaded_by"),
    )

    submission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence_submissions.id", ondelete="CASCADE"),
        nullable=False,
    )
    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    requirement_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence_requirements.id", ondelete="RESTRICT"),
        nullable=False,
    )
    object_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="STORED",
        server_default="STORED",
    )

    submission: Mapped[EvidenceSubmission] = relationship(back_populates="evidence_items")
    work_package: Mapped[WorkPackage] = relationship(back_populates="evidence_items")
    requirement: Mapped[EvidenceRequirement] = relationship(back_populates="evidence_items")
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])
    ai_findings: Mapped[list[AIFinding]] = relationship(
        back_populates="evidence",
        cascade="all, delete-orphan",
    )
    capture: Mapped[CaptureSession | None] = relationship(viewonly=True, uselist=False)
    location: Mapped[EvidenceLocation | None] = relationship(
        back_populates="evidence",
        uselist=False,
        cascade="all, delete-orphan",
    )
    geofence_checks: Mapped[list[EvidenceGeofenceCheck]] = relationship(
        back_populates="evidence",
        order_by="EvidenceGeofenceCheck.evaluation_sequence.asc()",
        cascade="all, delete-orphan",
    )
