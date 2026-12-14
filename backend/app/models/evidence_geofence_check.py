"""Append-only advisory PostGIS geofence verification records linked to Evidence."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.evidence import Evidence
    from app.models.static_zone import StaticZone
    from app.models.user import User
    from app.models.work_zone import WorkZone


class EvidenceGeofenceCheck(UUIDPrimaryKeyMixin, Base):
    """Auditable PostGIS geofence verification record for one Evidence photograph.

    Preserves historical verification checks when a work-zone polygon changes;
    never duplicates raw coordinates already held in ``evidence_locations``.
    Advisory only: never automatically approves or rejects work.
    """

    __tablename__ = "evidence_geofence_checks"
    __table_args__ = (
        UniqueConstraint(
            "evidence_id",
            "evaluation_sequence",
            name="uq_evidence_geofence_checks_evidence_seq",
        ),
        CheckConstraint(
            "geofence_status IN ("
            "'WITHIN_ZONE', 'OUTSIDE_ZONE', 'BOUNDARY_UNCERTAIN', 'LOW_ACCURACY', "
            "'NOT_CHECKED', 'INVALID_LOCATION', 'ZONE_UNAVAILABLE', 'CHECK_FAILED'"
            ")",
            name="valid_evidence_geofence_status",
        ),
        CheckConstraint(
            "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
            name="valid_geofence_assigned_zone_mode",
        ),
        CheckConstraint(
            "NOT (work_zone_id IS NOT NULL AND static_zone_id IS NOT NULL) "
            "AND ("
            "(assigned_zone_mode = 'DYNAMIC' AND static_zone_id IS NULL) "
            "OR (assigned_zone_mode = 'STATIC' AND work_zone_id IS NULL)"
            ") "
            "AND ("
            "(work_zone_id IS NOT NULL OR static_zone_id IS NOT NULL) "
            "OR geofence_status IN ("
            "'ZONE_UNAVAILABLE', 'NOT_CHECKED', 'INVALID_LOCATION', 'CHECK_FAILED'"
            ")"
            ")",
            name="valid_geofence_zone_reference",
        ),
        CheckConstraint(
            "trigger_source IN ('UPLOAD', 'RE_EVALUATION')",
            name="valid_evidence_geofence_trigger_source",
        ),
        CheckConstraint(
            "evaluation_sequence >= 1",
            name="positive_geofence_evaluation_sequence",
        ),
        CheckConstraint(
            "max_accuracy_threshold_m > 0.0",
            name="positive_geofence_max_accuracy_threshold",
        ),
        CheckConstraint(
            "reported_accuracy_m IS NULL OR reported_accuracy_m > 0.0",
            name="positive_geofence_reported_accuracy",
        ),
        CheckConstraint(
            "distance_to_boundary_m IS NULL OR distance_to_boundary_m >= 0.0",
            name="non_negative_geofence_distance",
        ),
        CheckConstraint(
            "zone_geometry_sha256 IS NULL OR char_length(zone_geometry_sha256) = 64",
            name="valid_geofence_zone_geometry_sha256",
        ),
        Index(
            "ix_evidence_geofence_checks_evidence_seq",
            "evidence_id",
            "evaluation_sequence",
        ),
        Index("ix_evidence_geofence_checks_work_zone_id", "work_zone_id"),
        Index("ix_evidence_geofence_checks_static_zone_id", "static_zone_id"),
        Index("ix_evidence_geofence_checks_status", "geofence_status"),
    )

    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    assigned_zone_mode: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="DYNAMIC",
        server_default="DYNAMIC",
    )
    work_zone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    static_zone_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("static_zones.id", ondelete="RESTRICT"),
        nullable=True,
    )
    evaluation_sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    geofence_status: Mapped[str] = mapped_column(String(32), nullable=False)
    location_provenance: Mapped[str | None] = mapped_column(String(48), nullable=True)
    reported_accuracy_m: Mapped[float | None] = mapped_column(Double, nullable=True)
    max_accuracy_threshold_m: Mapped[float] = mapped_column(Double, nullable=False)
    distance_to_boundary_m: Mapped[float | None] = mapped_column(Double, nullable=True)
    is_point_within_geometry: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    zone_geometry_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    zone_updated_at_evaluated: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    trigger_source: Mapped[str] = mapped_column(String(32), nullable=False)
    evaluated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    reason: Mapped[str] = mapped_column(String(500), nullable=False)

    evidence: Mapped[Evidence] = relationship(back_populates="geofence_checks")
    work_zone: Mapped[WorkZone | None] = relationship(foreign_keys=[work_zone_id])
    static_zone: Mapped[StaticZone | None] = relationship(foreign_keys=[static_zone_id])
    evaluated_by: Mapped[User | None] = relationship(foreign_keys=[evaluated_by_user_id])

    @property
    def effective_zone_id(self) -> uuid.UUID | None:
        if self.assigned_zone_mode == "STATIC":
            return self.static_zone_id
        return self.work_zone_id

    @property
    def effective_zone_name(self) -> str | None:
        if self.assigned_zone_mode == "STATIC":
            return self.static_zone.name if self.static_zone is not None else None
        return self.work_zone.name if self.work_zone is not None else None
