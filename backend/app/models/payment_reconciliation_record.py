"""Sandbox payment reconciliation record and exception-review model."""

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
    Numeric,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

RECONCILIATION_STATUSES = (
    "MATCHED",
    "MISSING_PROVIDER_RECORD",
    "DUPLICATE_PROVIDER_RECORD",
    "AMOUNT_MISMATCH",
    "CURRENCY_MISMATCH",
    "UNKNOWN_REFERENCE",
    "FAILED_OR_REVERSED",
    "PENDING_PROVIDER",
    "SETTLEMENT_UNREFLECTED",
)


class PaymentReconciliationRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Compares expected internal instruction state vs provider-reported records."""

    __tablename__ = "payment_reconciliation_records"
    __table_args__ = (
        CheckConstraint(
            "reconciliation_status IN ("
            "'MATCHED','MISSING_PROVIDER_RECORD','DUPLICATE_PROVIDER_RECORD',"
            "'AMOUNT_MISMATCH','CURRENCY_MISMATCH','UNKNOWN_REFERENCE',"
            "'FAILED_OR_REVERSED','PENDING_PROVIDER','SETTLEMENT_UNREFLECTED'"
            ")",
            name="prr_valid_status",
        ),
        CheckConstraint("is_sandbox IS true", name="prr_sandbox_only_inc1"),
        Index("ix_prr_project_batch", "project_id", "report_batch_id"),
        Index("ix_prr_provider_txn", "provider_id", "provider_transaction_ref"),
        Index("ix_prr_instruction_id", "instruction_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    report_batch_id: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_transaction_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    instruction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_instructions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    milestone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_milestones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    expected_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    provider_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    provider_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reconciliation_status: Mapped[str] = mapped_column(String(40), nullable=False)
    exception_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    matched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
