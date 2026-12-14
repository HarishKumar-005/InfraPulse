"""Reservation ORM model with PostGIS MultiPolygon SRID 4326 geometry."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.activity_type import ActivityType
    from app.models.project import Project
    from app.models.static_zone import StaticZone
    from app.models.user import User
    from app.models.work_package import WorkPackage
    from app.models.work_zone import WorkZone


class Reservation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Confirmed or cancelled spatial-temporal allocation of a work or static zone.

    Mapping to WorkPackage.status:
    - ``CONFIRMED`` represents an active slot allocation evaluated in 3D conflict checks
      and places the associated WorkPackage into ``RESERVED`` (or ``BLOCKED`` /
      ``READY_TO_START`` after dependency evaluation).
    - ``CANCELLED`` releases the active slot allocation when a reservation is explicitly
      cancelled, allowing the WorkPackage to move to ``CANCELLED`` or be re-reserved.
    """

    __tablename__ = "reservations"
    __table_args__ = (
        CheckConstraint("start_at < end_at", name="reservation_valid_time_window"),
        CheckConstraint(
            "status IN ('CONFIRMED', 'CANCELLED')",
            name="valid_reservation_status",
        ),
        CheckConstraint(
            "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
            name="valid_reservation_assigned_zone_mode",
        ),
        CheckConstraint(
            "(assigned_zone_mode = 'DYNAMIC' AND work_zone_id IS NOT NULL "
            "AND static_zone_id IS NULL) "
            "OR (assigned_zone_mode = 'STATIC' AND static_zone_id IS NOT NULL "
            "AND work_zone_id IS NULL)",
            name="exclusive_reservation_zone_reference",
        ),
        CheckConstraint(
            "NOT ST_IsEmpty(reserved_geometry)",
            name="reservation_geometry_non_empty",
        ),
        CheckConstraint(
            "ST_SRID(reserved_geometry) = 4326",
            name="reservation_geometry_srid_4326",
        ),
        CheckConstraint(
            "ST_IsValid(reserved_geometry)",
            name="reservation_geometry_valid",
        ),
        CheckConstraint(
            "GeometryType(reserved_geometry) = 'MULTIPOLYGON'",
            name="reservation_geometry_multipolygon",
        ),
        Index("ix_reservations_project_id", "project_id"),
        Index("ix_reservations_work_package_id", "work_package_id"),
        Index("ix_reservations_work_zone_id", "work_zone_id"),
        Index("ix_reservations_static_zone_id", "static_zone_id"),
        Index("ix_reservations_activity_type_id", "activity_type_id"),
        Index("ix_reservations_status", "status"),
        Index(
            "ix_reservations_active_window",
            "project_id",
            "status",
            "start_at",
            "end_at",
        ),
        Index(
            "ix_reservations_geometry_gist",
            "reserved_geometry",
            postgresql_using="gist",
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="RESTRICT"),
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
    activity_type_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("activity_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    reserved_geometry: Mapped[WKBElement] = mapped_column(
        Geometry(
            geometry_type="MULTIPOLYGON",
            srid=4326,
            spatial_index=False,
            dimension=2,
        ),
        nullable=False,
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="CONFIRMED",
        server_default="CONFIRMED",
    )
    cancellation_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship()
    work_package: Mapped[WorkPackage] = relationship(back_populates="reservations")
    work_zone: Mapped[WorkZone | None] = relationship(back_populates="reservations")
    static_zone: Mapped[StaticZone | None] = relationship(back_populates="reservations")
    activity_type: Mapped[ActivityType] = relationship()
    creator: Mapped[User] = relationship(foreign_keys=[created_by])

    @property
    def effective_zone_id(self) -> uuid.UUID:
        if self.assigned_zone_mode == "STATIC":
            if self.static_zone_id is None:
                raise ValueError("Reservation in STATIC mode is missing static_zone_id.")
            return self.static_zone_id
        if self.work_zone_id is None:
            raise ValueError("Reservation in DYNAMIC mode is missing work_zone_id.")
        return self.work_zone_id

    @property
    def effective_zone_name(self) -> str:
        if self.assigned_zone_mode == "STATIC":
            return self.static_zone.name if self.static_zone is not None else "Unknown static zone"
        return self.work_zone.name if self.work_zone is not None else "Unknown work zone"

    @property
    def effective_zone_code(self) -> str | None:
        if self.assigned_zone_mode == "STATIC" and self.static_zone is not None:
            return self.static_zone.zone_code
        return None
