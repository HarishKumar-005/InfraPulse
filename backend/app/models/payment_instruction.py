"""Separate Payment Phase 2 execution instruction model (never mutates Phase 1 AUTHORIZED)."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CHAR,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

EXECUTION_STATUSES = (
    "INSTRUCTION_CREATED",
    "SUBMITTED_TO_PROVIDER",
    "PROCESSING",
    "PROVIDER_CONFIRMED_SUCCESS",
    "FAILED",
    "CANCELLED",
    "REVERSED",
    "RECONCILIATION_REQUIRED",
)


class PaymentInstruction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Sandbox payment execution record linked to an AUTHORIZED Phase 1 milestone."""

    __tablename__ = "payment_instructions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="pi_positive_amount"),
        CheckConstraint("currency_code = 'INR'", name="pi_currency_inr_only"),
        CheckConstraint("version >= 1", name="pi_positive_version"),
        CheckConstraint("is_sandbox IS true", name="pi_sandbox_only_inc1"),
        CheckConstraint(
            "execution_status IN ("
            "'INSTRUCTION_CREATED','SUBMITTED_TO_PROVIDER','PROCESSING',"
            "'PROVIDER_CONFIRMED_SUCCESS','FAILED','CANCELLED','REVERSED',"
            "'RECONCILIATION_REQUIRED'"
            ")",
            name="pi_valid_execution_status",
        ),
        CheckConstraint(
            "reconciliation_status IN ("
            "'UNRECONCILED','MATCHED','EXCEPTION','RECONCILIATION_REQUIRED'"
            ")",
            name="pi_valid_reconciliation_status",
        ),
        UniqueConstraint("project_id", "idempotency_key", name="uq_pi_project_idempotency"),
        Index("ix_pi_milestone_id", "milestone_id"),
        Index("ix_pi_provider_ref", "provider_id", "provider_instruction_ref"),
        Index("ix_pi_project_status", "project_id", "execution_status"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    milestone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_milestones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    contractor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    onboarding_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractor_provider_onboardings.id", ondelete="RESTRICT"),
        nullable=False,
    )
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency_code: Mapped[str] = mapped_column(CHAR(3), nullable=False, default="INR")
    execution_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="INSTRUCTION_CREATED"
    )
    provider_instruction_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    provider_status_raw: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reconciliation_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="UNRECONCILED", server_default="UNRECONCILED"
    )
    reconciled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reconciliation_batch_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
