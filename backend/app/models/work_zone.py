"""WorkZone ORM model with PostGIS MultiPolygon SRID 4326 geometry."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.reservation import Reservation
    from app.models.user import User
    from app.models.work_package import WorkPackage


class WorkZone(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Validated polygonal geography within a project."""

    __tablename__ = "work_zones"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT', 'ACTIVE', 'SUSPENDED', 'ARCHIVED')",
            name="valid_work_zone_status",
        ),
        CheckConstraint("NOT ST_IsEmpty(geometry)", name="work_zone_geometry_non_empty"),
        CheckConstraint("ST_SRID(geometry) = 4326", name="work_zone_geometry_srid_4326"),
        CheckConstraint("ST_IsValid(geometry)", name="work_zone_geometry_valid"),
        CheckConstraint(
            "GeometryType(geometry) = 'MULTIPOLYGON'",
            name="work_zone_geometry_multipolygon",
        ),
        Index("ix_work_zones_project_id", "project_id"),
        Index("ix_work_zones_status", "status"),
        Index("ix_work_zones_geometry_gist", "geometry", postgresql_using="gist"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="DRAFT",
        server_default="DRAFT",
    )
    suspension_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry(
            geometry_type="MULTIPOLYGON",
            srid=4326,
            spatial_index=False,
            dimension=2,
        ),
        nullable=False,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship(back_populates="work_zones")
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    work_packages: Mapped[list[WorkPackage]] = relationship(back_populates="work_zone")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="work_zone")
