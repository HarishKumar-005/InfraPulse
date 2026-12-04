"""HumanDecision ORM model (Quality Inspector sign-off ledger)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.evidence_submission import EvidenceSubmission
    from app.models.user import User
    from app.models.work_package import WorkPackage


class HumanDecision(UUIDPrimaryKeyMixin, Base):
    """Authorised Quality Inspector QA decision, strictly separate from ai_findings."""

    __tablename__ = "human_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('ACCEPTED', 'REWORK_REQUIRED')",
            name="valid_human_decision",
        ),
        UniqueConstraint("submission_id", name="uq_human_decisions_submission_id"),
        Index("ix_human_decisions_work_package_id", "work_package_id"),
        Index("ix_human_decisions_inspector_id", "inspector_id"),
        Index("ix_human_decisions_submission_id", "submission_id"),
    )

    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="RESTRICT"),
        nullable=False,
    )
    submission_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence_submissions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    inspector_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    comments: Mapped[str | None] = mapped_column(Text, nullable=True)
    rework_reasons_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    evidence_ids_json: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    decided_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    work_package: Mapped[WorkPackage] = relationship(back_populates="human_decisions")
    submission: Mapped[EvidenceSubmission | None] = relationship(back_populates="human_decision")
    inspector: Mapped[User] = relationship(foreign_keys=[inspector_id])
