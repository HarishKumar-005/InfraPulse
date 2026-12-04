"""ActivityCompatibility ORM model with canonical symmetric pair constraint."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.activity_type import ActivityType
    from app.models.project import Project
    from app.models.user import User


class ActivityCompatibility(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Project-scoped symmetric compatibility rule between two activity types.

    Pairs are stored canonically with ``activity_a_id <= activity_b_id`` so (A, B)
    and (B, A) cannot both exist. Unconfigured pairs fail closed in the reservation service.
    """

    __tablename__ = "activity_compatibility"
    __table_args__ = (
        CheckConstraint(
            "rule IN ('COMPATIBLE', 'INCOMPATIBLE')",
            name="valid_compatibility_rule",
        ),
        CheckConstraint(
            "activity_a_id <= activity_b_id",
            name="canonical_activity_pair_order",
        ),
        UniqueConstraint(
            "project_id",
            "activity_a_id",
            "activity_b_id",
            name="uq_activity_compatibility_pair",
        ),
        Index("ix_activity_compatibility_project_id", "project_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    activity_a_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("activity_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    activity_b_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("activity_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    rule: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship()
    activity_a: Mapped[ActivityType] = relationship(foreign_keys=[activity_a_id])
    activity_b: Mapped[ActivityType] = relationship(foreign_keys=[activity_b_id])
    updater: Mapped[User] = relationship(foreign_keys=[updated_by])
