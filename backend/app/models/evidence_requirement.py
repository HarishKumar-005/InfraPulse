"""EvidenceRequirement ORM model."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.activity_type import ActivityType
    from app.models.evidence import Evidence


class EvidenceRequirement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Required photo category configured for an activity type."""

    __tablename__ = "evidence_requirements"
    __table_args__ = (
        UniqueConstraint("activity_type_id", "code", name="uq_evidence_requirement_code"),
        CheckConstraint("display_order >= 1", name="evidence_requirement_positive_order"),
        Index("ix_evidence_requirements_activity_type_id", "activity_type_id"),
    )

    activity_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("activity_types.id", ondelete="CASCADE"),
        nullable=False,
    )
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    is_required: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    display_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )

    activity_type: Mapped[ActivityType] = relationship(back_populates="evidence_requirements")
    evidence_items: Mapped[list[Evidence]] = relationship(back_populates="requirement")
