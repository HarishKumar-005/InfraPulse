"""Persistence and PostGIS spatial query repository for StaticZone entities."""
from __future__ import annotations

import json
import uuid
from typing import Any

from geoalchemy2 import WKBElement
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.static_zone import StaticZone


class StaticZoneRepository:
    """Database persistence and GiST-indexed overlap queries for immutable StaticZones."""

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        static_zone_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> tuple[StaticZone, dict[str, Any]] | None:
        stmt = select(
            StaticZone,
            func.ST_AsGeoJSON(StaticZone.geometry, 15).label("geojson_str"),
        ).where(
            StaticZone.id == static_zone_id,
            StaticZone.project_id == project_id,
        )
        if for_update:
            stmt = stmt.with_for_update(of=StaticZone)
        row = session.execute(stmt).first()
        if row is None:
            return None
        return row[0], json.loads(str(row[1]))

    def get_by_code_ci(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_code: str,
    ) -> StaticZone | None:
        normalized = zone_code.strip().lower()
        stmt = select(StaticZone).where(
            StaticZone.project_id == project_id,
            func.lower(StaticZone.zone_code) == normalized,
        )
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        active_only: bool | None = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> list[tuple[StaticZone, dict[str, Any]]]:
        """List project static zones with optional active filter and GiST bbox filter."""
        stmt = select(
            StaticZone,
            func.ST_AsGeoJSON(StaticZone.geometry, 15).label("geojson_str"),
        ).where(StaticZone.project_id == project_id)

        if active_only is True:
            stmt = stmt.where(StaticZone.is_active.is_(True))
        elif active_only is False:
            stmt = stmt.where(StaticZone.is_active.is_(False))

        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            envelope = func.ST_MakeEnvelope(min_lon, min_lat, max_lon, max_lat, 4326)
            stmt = stmt.where(StaticZone.geometry.intersects(envelope))

        stmt = stmt.order_by(
            StaticZone.zone_code.asc(),
            StaticZone.created_at.asc(),
            StaticZone.id.asc(),
        )
        rows = session.execute(stmt).all()
        return [(row[0], json.loads(str(row[1]))) for row in rows]

    def count_active_for_project(self, session: Session, *, project_id: uuid.UUID) -> int:
        stmt = select(func.count(StaticZone.id)).where(
            StaticZone.project_id == project_id,
            StaticZone.is_active.is_(True),
        )
        return int(session.scalar(stmt) or 0)

    def find_overlapping_static_zones(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        geometry: WKBElement,
        exclude_static_zone_id: uuid.UUID | None = None,
    ) -> list[StaticZone]:
        """Return project StaticZones sharing 2D interior area with ``geometry``.

        Uses the GiST bounding-box operator (``&&``) as a fast index prefilter
        followed by exact PostGIS DE-9IM ``ST_Relate(..., '2********')`` so adjacent
        sectors sharing only boundary edges/points are permitted while interior
        area overlaps are detected accurately.
        """
        stmt = select(StaticZone).where(
            StaticZone.project_id == project_id,
            StaticZone.geometry.op("&&")(geometry),
            func.ST_Relate(StaticZone.geometry, geometry, "2********"),
        )
        if exclude_static_zone_id is not None:
            stmt = stmt.where(StaticZone.id != exclude_static_zone_id)
        stmt = stmt.order_by(StaticZone.zone_code.asc(), StaticZone.id.asc())
        return list(session.scalars(stmt).all())

    def create(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_code: str,
        name: str,
        pincode: str | None,
        locality_name: str | None,
        boundary_source: str,
        is_demo_placeholder: bool,
        is_active: bool,
        geometry: WKBElement,
        geometry_sha256: str,
        created_by: uuid.UUID,
    ) -> StaticZone:
        zone = StaticZone(
            project_id=project_id,
            zone_code=zone_code,
            name=name,
            pincode=pincode,
            locality_name=locality_name,
            boundary_source=boundary_source,
            is_demo_placeholder=is_demo_placeholder,
            is_active=is_active,
            geometry=geometry,
            geometry_sha256=geometry_sha256,
            created_by=created_by,
        )
        session.add(zone)
        session.flush()
        return zone
