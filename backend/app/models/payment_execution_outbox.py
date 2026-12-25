"""Durable transactional outbox table for Phase 2 provider-instruction submission."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

OUTBOX_JOB_STATUSES = (
    "PENDING",
    "PROCESSING",
    "RETRY_SCHEDULED",
    "SUCCEEDED",
    "DEAD_LETTER",
)


class PaymentExecutionOutboxJob(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Durable PostgreSQL outbox job ensuring committed instructions never lose submission."""

    __tablename__ = "payment_execution_outbox"
    __table_args__ = (
        CheckConstraint(
            "job_status IN ('PENDING','PROCESSING','RETRY_SCHEDULED','SUCCEEDED','DEAD_LETTER')",
            name="peo_valid_status",
        ),
        CheckConstraint("attempt_count >= 0", name="peo_non_neg_attempts"),
        CheckConstraint("max_attempts >= 1", name="peo_pos_max_attempts"),
        CheckConstraint("is_sandbox IS true", name="peo_sandbox_only"),
        UniqueConstraint("instruction_id", "job_type", name="uq_peo_instruction_job_type"),
        Index("ix_peo_claimable", "job_status", "next_attempt_at"),
        Index("ix_peo_project_id", "project_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    instruction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_instructions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    job_type: Mapped[str] = mapped_column(
        String(48), nullable=False, default="SUBMIT_PAYMENT_INSTRUCTION"
    )
    job_status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDING")
    simulation_directive: Mapped[str | None] = mapped_column(String(48), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    correlation_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
