"""Delegated contractor provider onboarding metadata (zero raw KYC/PII storage)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

ONBOARDING_STATUSES = (
    "NOT_STARTED",
    "SESSION_CREATED",
    "PENDING_VERIFICATION",
    "VERIFIED",
    "REJECTED",
    "EXPIRED",
)


class ContractorProviderOnboarding(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Minimal delegated onboarding/KYC status reference returned by a provider."""

    __tablename__ = "contractor_provider_onboardings"
    __table_args__ = (
        CheckConstraint(
            "onboarding_status IN ("
            "'NOT_STARTED','SESSION_CREATED','PENDING_VERIFICATION',"
            "'VERIFIED','REJECTED','EXPIRED'"
            ")",
            name="cpo_valid_status",
        ),
        CheckConstraint("is_sandbox IS true", name="cpo_sandbox_only_inc1"),
        Index(
            "uq_cpo_active_proj_contractor_provider",
            "project_id",
            "contractor_id",
            "provider_id",
            unique=True,
            postgresql_where=text(
                "onboarding_status IN ('SESSION_CREATED','PENDING_VERIFICATION','VERIFIED')"
            ),
        ),
        Index("ix_cpo_project_contractor", "project_id", "contractor_id"),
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
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False)
    external_onboarding_ref: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    hosted_session_ref: Mapped[str | None] = mapped_column(String(256), nullable=True)
    onboarding_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="SESSION_CREATED"
    )
    provider_status_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    consent_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    initiated_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_sandbox: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
