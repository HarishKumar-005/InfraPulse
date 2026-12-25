"""Signed webhook receipt, deduplication, and processing-status record."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin

WEBHOOK_PROCESSING_STATUSES = (
    "RECEIVED",
    "PROCESSED",
    "IGNORED_DUPLICATE",
    "IGNORED_OUT_OF_ORDER",
    "UNRECOGNIZED_EVENT",
    "FAILED_RETRYABLE",
    "DEAD_LETTER",
    "REJECTED_INVALID_SIGNATURE",
    "REJECTED_EXPIRED_TIMESTAMP",
)


class PaymentWebhookReceipt(UUIDPrimaryKeyMixin, Base):
    """Deduplicated webhook receipt storing redacted payload & SHA-256 body hash only."""

    __tablename__ = "payment_webhook_receipts"
    __table_args__ = (
        CheckConstraint(
            "processing_status IN ("
            "'RECEIVED','PROCESSED','IGNORED_DUPLICATE','IGNORED_OUT_OF_ORDER',"
            "'UNRECOGNIZED_EVENT','FAILED_RETRYABLE','DEAD_LETTER',"
            "'REJECTED_INVALID_SIGNATURE','REJECTED_EXPIRED_TIMESTAMP'"
            ")",
            name="pwr_valid_status",
        ),
        CheckConstraint("retry_count >= 0", name="pwr_non_neg_retries"),
        CheckConstraint("max_attempts >= 1", name="pwr_pos_max_attempts"),
        UniqueConstraint("provider_id", "provider_event_id", name="uq_pwr_provider_event"),
        Index("ix_pwr_instruction_id", "instruction_id"),
        Index("ix_pwr_claimable", "processing_status", "next_retry_at"),
    )

    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    provider_event_id: Mapped[str] = mapped_column(String(128), nullable=False)
    instruction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_instructions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(80), nullable=False)
    body_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    event_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    processing_status: Mapped[str] = mapped_column(String(40), nullable=False, default="RECEIVED")
    redacted_payload_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=3, server_default="3"
    )
    next_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
