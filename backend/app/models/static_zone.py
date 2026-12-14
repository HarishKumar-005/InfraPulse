"""StaticZone ORM model with PostGIS MultiPolygon SRID 4326 immutable geometry."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.reservation import Reservation
    from app.models.user import User
    from app.models.work_package import WorkPackage


class StaticZone(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Predefined, boundary-immutable geographic polygon zone within a project."""

    __tablename__ = "static_zones"
    __table_args__ = (
        CheckConstraint("NOT ST_IsEmpty(geometry)", name="static_zone_geometry_non_empty"),
        CheckConstraint("ST_SRID(geometry) = 4326", name="static_zone_geometry_srid_4326"),
        CheckConstraint("ST_IsValid(geometry)", name="static_zone_geometry_valid"),
        CheckConstraint(
            "GeometryType(geometry) = 'MULTIPOLYGON'",
            name="static_zone_geometry_multipolygon",
        ),
        CheckConstraint(
            "char_length(geometry_sha256) = 64",
            name="valid_static_zone_geometry_sha256",
        ),
        Index("ix_static_zones_project_id", "project_id"),
        Index("ix_static_zones_is_active", "is_active"),
        Index(
            "uq_static_zones_project_code_lower",
            "project_id",
            text("lower(zone_code)"),
            unique=True,
        ),
        Index("ix_static_zones_geometry_gist", "geometry", postgresql_using="gist"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
    )
    zone_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    pincode: Mapped[str | None] = mapped_column(String(16), nullable=True)
    locality_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    boundary_source: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        default="ADMIN_REGISTERED",
        server_default="ADMIN_REGISTERED",
    )
    is_demo_placeholder: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="false",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
    geometry: Mapped[WKBElement] = mapped_column(
        Geometry(
            geometry_type="MULTIPOLYGON",
            srid=4326,
            spatial_index=False,
            dimension=2,
        ),
        nullable=False,
    )
    geometry_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    project: Mapped[Project] = relationship(back_populates="static_zones")
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
    work_packages: Mapped[list[WorkPackage]] = relationship(back_populates="static_zone")
    reservations: Mapped[list[Reservation]] = relationship(back_populates="static_zone")
