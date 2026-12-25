"""PaymentMilestone ORM model (non-custodial Phase 1 milestone authorization)."""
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
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.contractor import Contractor
    from app.models.payment_authorization_event import PaymentAuthorizationEvent
    from app.models.payment_milestone_work_package import PaymentMilestoneWorkPackage
    from app.models.project import Project
    from app.models.user import User


class PaymentMilestone(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Project- and contractor-scoped payment milestone authorization record.

    Phase 1 is strictly non-custodial and non-settlement: ``AUTHORIZED`` means
    internal authorization only and never indicates fund transfer or payout.
    Indian Rupees (``INR``) is the sole supported currency in Phase 1.
    """

    __tablename__ = "payment_milestones"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name="valid_pm_status",
        ),
        CheckConstraint(
            "amount IS NULL OR amount > 0",
            name="positive_pm_amount",
        ),
        CheckConstraint(
            "currency_code IS NULL OR currency_code = 'INR'",
            name="pm_currency_inr_only",
        ),
        CheckConstraint(
            "(amount IS NULL AND currency_code IS NULL) "
            "OR (amount IS NOT NULL AND currency_code IS NOT NULL)",
            name="pm_amount_currency_paired",
        ),
        CheckConstraint(
            "authorized_by IS NULL OR requested_by IS NULL OR authorized_by <> requested_by",
            name="pm_maker_checker_distinct",
        ),
        CheckConstraint(
            "version >= 1",
            name="pm_positive_version",
        ),
        CheckConstraint(
            "status <> 'CANCELLED' "
            "OR (cancellation_reason IS NOT NULL AND length(btrim(cancellation_reason)) > 0)",
            name="pm_cancelled_reason_required",
        ),
        CheckConstraint(
            "(manual_hold_active IS false AND manual_hold_reason IS NULL "
            "AND manual_hold_by IS NULL AND manual_hold_at IS NULL) "
            "OR (manual_hold_active IS true AND manual_hold_reason IS NOT NULL "
            "AND length(btrim(manual_hold_reason)) > 0 "
            "AND manual_hold_by IS NOT NULL AND manual_hold_at IS NOT NULL)",
            name="pm_manual_hold_consistency",
        ),
        CheckConstraint(
            "(geofence_warning_acknowledged IS false "
            "AND geofence_warning_acknowledged_by IS NULL "
            "AND geofence_warning_acknowledged_at IS NULL) "
            "OR (geofence_warning_acknowledged IS true "
            "AND geofence_warning_acknowledged_by IS NOT NULL "
            "AND geofence_warning_acknowledged_at IS NOT NULL)",
            name="pm_geofence_ack_consistency",
        ),
        Index("ix_payment_milestones_project_id", "project_id"),
        Index("ix_payment_milestones_contractor_id", "contractor_id"),
        Index("ix_payment_milestones_status", "status"),
        Index("ix_payment_milestones_project_status", "project_id", "status"),
        Index(
            "uq_payment_milestones_project_code_lower",
            "project_id",
            text("lower(milestone_code)"),
            unique=True,
        ),
        Index(
            "uq_payment_milestones_project_req_idem",
            "project_id",
            "request_idempotency_key",
            unique=True,
            postgresql_where=text("request_idempotency_key IS NOT NULL"),
        ),
        Index(
            "uq_payment_milestones_project_auth_idem",
            "project_id",
            "authorize_idempotency_key",
            unique=True,
            postgresql_where=text("authorize_idempotency_key IS NOT NULL"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    contractor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("contractors.id", ondelete="RESTRICT"),
        nullable=False,
    )
    milestone_code: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    contract_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    currency_code: Mapped[str | None] = mapped_column(CHAR(3), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="PENDING",
        server_default="PENDING",
    )
    hold_reason_codes_json: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    hold_details_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    manual_hold_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    manual_hold_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    manual_hold_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    manual_hold_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    contractual_conditions_met: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    contractual_verified_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    contractual_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    contractual_verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_evaluated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    requested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    request_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_payload_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    authorized_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    authorized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    authorize_idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    authorize_payload_hash: Mapped[str | None] = mapped_column(CHAR(64), nullable=True)
    geofence_warning_acknowledged: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    geofence_warning_acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    geofence_warning_acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship()
    contractor: Mapped[Contractor] = relationship()
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    manual_hold_actor: Mapped[User | None] = relationship(foreign_keys=[manual_hold_by])
    contractual_verifier: Mapped[User | None] = relationship(
        foreign_keys=[contractual_verified_by]
    )
    requester: Mapped[User | None] = relationship(foreign_keys=[requested_by])
    authorizer: Mapped[User | None] = relationship(foreign_keys=[authorized_by])
    geofence_acknowledger: Mapped[User | None] = relationship(
        foreign_keys=[geofence_warning_acknowledged_by]
    )
    canceller: Mapped[User | None] = relationship(foreign_keys=[cancelled_by])
    work_package_links: Mapped[list[PaymentMilestoneWorkPackage]] = relationship(
        back_populates="milestone",
    )
    authorization_events: Mapped[list[PaymentAuthorizationEvent]] = relationship(
        back_populates="milestone",
    )
