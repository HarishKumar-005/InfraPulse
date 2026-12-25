"""PaymentAuthorizationEvent ORM model (append-only financial ledger)."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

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
    event,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.payment_milestone import PaymentMilestone
    from app.models.project import Project
    from app.models.user import User


class PaymentAuthorizationEventImmutableError(RuntimeError):
    """Raised when application code attempts to mutate or delete a financial ledger event."""


class PaymentAuthorizationEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only financial authorization event ledger for Payment Phase 1.

    Updates, deletes, and truncates are forbidden by ORM hooks, session execute
    guards, PostgreSQL ENABLE ALWAYS triggers (SQLSTATE 42501), and least-privilege
    runtime role grants (``SELECT, INSERT`` only).
    """

    __tablename__ = "payment_authorization_events"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ("
            "'MILESTONE_CREATED', 'MILESTONE_UPDATED', "
            "'WORK_PACKAGE_LINKED', 'WORK_PACKAGE_UNLINKED', "
            "'CONTRACTUAL_VERIFIED', 'ELIGIBILITY_EVALUATED', "
            "'PAYMENT_MANUAL_HOLD_APPLIED', 'PAYMENT_MANUAL_HOLD_CLEARED', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZATION_BLOCKED_HELD', "
            "'MILESTONE_AUTHORIZED', 'MILESTONE_CANCELLED'"
            ")",
            name="valid_pae_event_type",
        ),
        CheckConstraint(
            "new_status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name="pae_valid_new_status",
        ),
        CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name="pae_valid_prev_status",
        ),
        CheckConstraint(
            "amount_snapshot IS NULL OR amount_snapshot > 0",
            name="pae_positive_amount",
        ),
        CheckConstraint(
            "currency_code_snapshot IS NULL OR currency_code_snapshot = 'INR'",
            name="pae_currency_inr_only",
        ),
        CheckConstraint(
            "(amount_snapshot IS NULL AND currency_code_snapshot IS NULL) "
            "OR (amount_snapshot IS NOT NULL AND currency_code_snapshot IS NOT NULL)",
            name="pae_amt_curr_paired",
        ),
        CheckConstraint(
            "(geofence_warning_acknowledged IS false "
            "AND geofence_warning_acknowledged_by IS NULL "
            "AND geofence_warning_acknowledged_at IS NULL) "
            "OR (geofence_warning_acknowledged IS true "
            "AND geofence_warning_acknowledged_by IS NOT NULL "
            "AND geofence_warning_acknowledged_at IS NOT NULL)",
            name="pae_geofence_ack_valid",
        ),
        CheckConstraint(
            "event_type NOT IN ('PAYMENT_MANUAL_HOLD_APPLIED', "
            "'PAYMENT_MANUAL_HOLD_CLEARED', 'MILESTONE_CANCELLED') "
            "OR (notes IS NOT NULL AND length(btrim(notes)) > 0)",
            name="pae_reason_req_hold_cancel",
        ),
        CheckConstraint(
            "(event_type <> 'PAYMENT_MANUAL_HOLD_APPLIED' "
            "OR (previous_manual_hold_active IS false AND new_manual_hold_active IS true)) "
            "AND (event_type <> 'PAYMENT_MANUAL_HOLD_CLEARED' "
            "OR (previous_manual_hold_active IS true AND new_manual_hold_active IS false))",
            name="pae_hold_transition_flags",
        ),
        Index("ix_pae_milestone_id", "milestone_id"),
        Index("ix_pae_project_id", "project_id"),
        Index("ix_pae_milestone_occurred", "milestone_id", "occurred_at", "id"),
        Index("ix_pae_event_type", "event_type"),
    )

    milestone_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("payment_milestones.id", ondelete="RESTRICT"),
        nullable=False,
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    actor_role_code: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    currency_code_snapshot: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    contract_reference_snapshot: Mapped[str | None] = mapped_column(String(120), nullable=True)
    hold_reason_codes_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    previous_manual_hold_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    new_manual_hold_active: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    geofence_warning_acknowledged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    geofence_warning_acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", name="fk_pae_geofence_ack_by", ondelete="RESTRICT"),
        nullable=True,
    )
    geofence_warning_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    geofence_advisory_summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    milestone: Mapped[PaymentMilestone] = relationship(back_populates="authorization_events")
    project: Mapped[Project] = relationship()
    actor: Mapped[User] = relationship(foreign_keys=[actor_user_id])
    geofence_acknowledger: Mapped[User | None] = relationship(
        foreign_keys=[geofence_warning_acknowledged_by]
    )


@event.listens_for(PaymentAuthorizationEvent, "before_update")
def _prevent_pae_orm_update(
    mapper: Any, connection: Any, target: PaymentAuthorizationEvent
) -> None:
    raise PaymentAuthorizationEventImmutableError(
        "PaymentAuthorizationEvent records are append-only and cannot be updated."
    )


@event.listens_for(PaymentAuthorizationEvent, "before_delete")
def _prevent_pae_orm_delete(
    mapper: Any, connection: Any, target: PaymentAuthorizationEvent
) -> None:
    raise PaymentAuthorizationEventImmutableError(
        "PaymentAuthorizationEvent records are append-only and cannot be deleted."
    )


@event.listens_for(Session, "do_orm_execute")
def _prevent_bulk_pae_mutation(orm_execute_state: ORMExecuteState) -> None:
    if not (orm_execute_state.is_update or orm_execute_state.is_delete):
        return
    statement = orm_execute_state.statement
    table = getattr(statement, "table", None)
    if table is not None and getattr(table, "name", None) == "payment_authorization_events":
        if orm_execute_state.is_update:
            raise PaymentAuthorizationEventImmutableError(
                "Bulk UPDATE operations on PaymentAuthorizationEvent are prohibited."
            )
        raise PaymentAuthorizationEventImmutableError(
            "Bulk DELETE operations on PaymentAuthorizationEvent are prohibited."
        )
