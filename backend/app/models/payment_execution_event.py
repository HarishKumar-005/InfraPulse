"""Append-only Payment Phase 2 execution event ledger."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.orm.state import InstanceState

from app.db.base import Base, UUIDPrimaryKeyMixin


class PaymentExecutionEventImmutableError(RuntimeError):
    """Raised on any ORM attempt to mutate or delete payment_execution_events."""


class PaymentExecutionEvent(UUIDPrimaryKeyMixin, Base):
    """Insert-only audit history for sandbox instructions, webhooks, and reconciliation."""

    __tablename__ = "payment_execution_events"
    __table_args__ = (
        CheckConstraint("currency_code IS NULL OR currency_code = 'INR'", name="pee_inr_only"),
        CheckConstraint("amount_snapshot IS NULL OR amount_snapshot > 0", name="pee_positive_amt"),
        Index("ix_pee_project_occurred", "project_id", "occurred_at"),
        Index("ix_pee_instruction_occurred", "instruction_id", "occurred_at"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    instruction_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_instructions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    onboarding_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractor_provider_onboardings.id", ondelete="RESTRICT"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_role_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    provider_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


@event.listens_for(PaymentExecutionEvent, "before_update")
def _prevent_pee_update(
    _mapper: object, _connection: object, _target: PaymentExecutionEvent
) -> None:
    raise PaymentExecutionEventImmutableError("payment_execution_events is append-only.")


@event.listens_for(PaymentExecutionEvent, "before_delete")
def _prevent_pee_delete(
    _mapper: object, _connection: object, _target: PaymentExecutionEvent
) -> None:
    raise PaymentExecutionEventImmutableError("payment_execution_events cannot be deleted.")


@event.listens_for(Session, "do_orm_execute")
def _prevent_pee_bulk_mutation(execute_state: object) -> None:
    state: InstanceState[object] | None = None
    _ = state
    is_update = getattr(execute_state, "is_update", False)
    is_delete = getattr(execute_state, "is_delete", False)
    if not (is_update or is_delete):
        return
    all_mappers = getattr(execute_state, "all_mappers", ())
    for mapper in all_mappers:
        if getattr(mapper, "class_", None) is PaymentExecutionEvent:
            raise PaymentExecutionEventImmutableError(
                "Bulk UPDATE/DELETE on payment_execution_events is prohibited."
            )
