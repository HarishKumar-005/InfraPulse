"""Persisted self-reported device location metadata linked 1:1 with Evidence."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Double,
    ForeignKey,
    Index,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.evidence import Evidence


class EvidenceLocation(UUIDPrimaryKeyMixin, Base):
    """One-to-one PostGIS-indexed location reading associated with an evidence photo.

    Stored separately from the normalized, EXIF-stripped image bytes in SeaweedFS.
    Browser coordinates are self-reported telemetry and do not verify physical presence.
    """

    __tablename__ = "evidence_locations"
    __table_args__ = (
        CheckConstraint(
            "capture_method IN ('IN_APP_CAMERA', 'EXISTING_PHOTO')",
            name="valid_evidence_location_capture_method",
        ),
        CheckConstraint(
            "location_provenance IN "
            "('CAPTURE_TIME_DEVICE_FIX', 'SUBMISSION_TIME_DEVICE_FIX', 'NONE')",
            name="valid_evidence_location_provenance",
        ),
        CheckConstraint(
            "location_status IN ("
            "'ACQUIRED', 'POOR_ACCURACY', 'PERMISSION_DENIED', 'PERMISSION_UNAVAILABLE', "
            "'TIMEOUT', 'POSITION_UNAVAILABLE', 'UNSUPPORTED', 'INSECURE_CONTEXT', "
            "'SKIPPED', 'INVALID', 'STALE'"
            ")",
            name="valid_evidence_location_status",
        ),
        CheckConstraint(
            "(location_provenance = 'NONE') "
            "OR (capture_method = 'IN_APP_CAMERA' "
            "AND location_provenance = 'CAPTURE_TIME_DEVICE_FIX') "
            "OR (capture_method = 'EXISTING_PHOTO' "
            "AND location_provenance = 'SUBMISSION_TIME_DEVICE_FIX')",
            name="valid_evidence_location_method_provenance",
        ),
        CheckConstraint(
            "("
            "location_provenance = 'NONE' "
            "AND location_status NOT IN ('ACQUIRED', 'POOR_ACCURACY') "
            "AND location_point IS NULL "
            "AND latitude IS NULL "
            "AND longitude IS NULL "
            "AND accuracy_m IS NULL "
            "AND location_acquired_at IS NULL "
            "AND timestamp_delta_ms IS NULL"
            ") OR ("
            "location_provenance IN ('CAPTURE_TIME_DEVICE_FIX', 'SUBMISSION_TIME_DEVICE_FIX') "
            "AND location_status IN ('ACQUIRED', 'POOR_ACCURACY') "
            "AND location_point IS NOT NULL "
            "AND latitude IS NOT NULL "
            "AND longitude IS NOT NULL "
            "AND accuracy_m IS NOT NULL "
            "AND location_acquired_at IS NOT NULL"
            ")",
            name="valid_evidence_location_payload_consistency",
        ),
        CheckConstraint(
            "location_point IS NULL OR ("
            "NOT ST_IsEmpty(location_point) "
            "AND ST_SRID(location_point) = 4326 "
            "AND GeometryType(location_point) = 'POINT'"
            ")",
            name="evidence_location_point_valid_srid_4326",
        ),
        CheckConstraint(
            "latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)",
            name="valid_evidence_location_latitude",
        ),
        CheckConstraint(
            "longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)",
            name="valid_evidence_location_longitude",
        ),
        CheckConstraint(
            "accuracy_m IS NULL OR (accuracy_m > 0.0 AND accuracy_m <= 100000.0)",
            name="valid_evidence_location_accuracy",
        ),
        CheckConstraint(
            "(capture_method = 'IN_APP_CAMERA' AND photo_captured_at IS NOT NULL) "
            "OR (capture_method = 'EXISTING_PHOTO' AND photo_captured_at IS NULL "
            "AND timestamp_delta_ms IS NULL)",
            name="valid_evidence_location_capture_timestamps",
        ),
        Index("ix_evidence_locations_point_gist", "location_point", postgresql_using="gist"),
        Index("ix_evidence_locations_provenance_status", "location_provenance", "location_status"),
    )

    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    location_point: Mapped[WKBElement | None] = mapped_column(
        Geometry(
            geometry_type="POINT",
            srid=4326,
            spatial_index=False,
            dimension=2,
        ),
        nullable=True,
    )
    latitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    accuracy_m: Mapped[float | None] = mapped_column(Double, nullable=True)
    location_acquired_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    photo_captured_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    capture_method: Mapped[str] = mapped_column(String(32), nullable=False)
    location_provenance: Mapped[str] = mapped_column(String(48), nullable=False)
    location_status: Mapped[str] = mapped_column(String(32), nullable=False)
    timestamp_delta_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status_detail: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    evidence: Mapped[Evidence] = relationship(back_populates="location")
