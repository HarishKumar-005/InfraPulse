"""Persistence and PostGIS spatial query repository for WorkZone entities."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from geoalchemy2 import WKBElement
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.reservation import Reservation
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone


@dataclass(frozen=True)
class ValidatedPostgisGeometry:
    """Result of authoritative PostGIS MultiPolygon SRID 4326 validation."""

    wkb_element: WKBElement
    normalized_geojson: dict[str, Any]


class GeometryValidationError(ValueError):
    """Raised when PostGIS rejects incoming GeoJSON geometry."""


class WorkZoneRepository:
    """Database persistence and spatial queries reusing ix_work_zones_geometry_gist."""

    def validate_and_normalize_geometry(
        self,
        session: Session,
        *,
        geojson_dict: dict[str, Any],
    ) -> ValidatedPostgisGeometry:
        """Validate, normalize to MultiPolygon, enforce SRID 4326 via PostGIS."""
        geojson_str = json.dumps(geojson_dict, separators=(",", ":"))
        stmt = text(
            """
            WITH parsed AS (
                SELECT ST_SetSRID(ST_GeomFromGeoJSON(:geojson), 4326) AS g
            ),
            normalized AS (
                SELECT ST_Multi(g) AS m FROM parsed
            )
            SELECT
                ST_IsEmpty(m) AS is_empty,
                ST_IsValid(m) AS is_valid,
                ST_IsValidReason(m) AS valid_reason,
                ST_SRID(m) AS srid,
                GeometryType(m) AS geom_type,
                ST_AsEWKB(m) AS ewkb,
                ST_AsGeoJSON(m, 15) AS normalized_geojson
            FROM normalized
            """
        )
        try:
            row = session.execute(stmt, {"geojson": geojson_str}).mappings().one()
        except SQLAlchemyError as exc:
            raise GeometryValidationError("Malformed GeoJSON geometry payload.") from exc

        if bool(row["is_empty"]):
            raise GeometryValidationError("Work-zone geometry must not be empty.")
        if str(row["geom_type"]).upper() != "MULTIPOLYGON":
            raise GeometryValidationError("Work-zone geometry must normalize to MultiPolygon.")
        if int(row["srid"]) != 4326:
            raise GeometryValidationError("Work-zone geometry SRID must equal 4326.")
        if not bool(row["is_valid"]):
            reason = str(row["valid_reason"] or "Invalid polygon topology")
            raise GeometryValidationError(f"Invalid polygon geometry: {reason}.")

        ewkb_bytes = bytes(row["ewkb"])
        normalized_dict = json.loads(str(row["normalized_geojson"]))
        return ValidatedPostgisGeometry(
            wkb_element=WKBElement(ewkb_bytes, srid=4326),
            normalized_geojson=normalized_dict,
        )

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        zone_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> tuple[WorkZone, dict[str, Any]] | None:
        stmt = select(
            WorkZone,
            func.ST_AsGeoJSON(WorkZone.geometry, 15).label("geojson_str"),
        ).where(
            WorkZone.id == zone_id,
            WorkZone.project_id == project_id,
        )
        if for_update:
            stmt = stmt.with_for_update(of=WorkZone)
        row = session.execute(stmt).first()
        if row is None:
            return None
        return row[0], json.loads(str(row[1]))

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        status_filter: str | None = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> list[tuple[WorkZone, dict[str, Any]]]:
        """List project work zones, applying GiST-indexed PostGIS bbox filter if supplied."""
        stmt = select(
            WorkZone,
            func.ST_AsGeoJSON(WorkZone.geometry, 15).label("geojson_str"),
        ).where(WorkZone.project_id == project_id)

        if status_filter is not None:
            stmt = stmt.where(WorkZone.status == status_filter)
        if bbox is not None:
            min_lon, min_lat, max_lon, max_lat = bbox
            envelope = func.ST_MakeEnvelope(min_lon, min_lat, max_lon, max_lat, 4326)
            stmt = stmt.where(WorkZone.geometry.intersects(envelope))

        stmt = stmt.order_by(WorkZone.created_at.asc(), WorkZone.id.asc())
        rows = session.execute(stmt).all()
        return [(row[0], json.loads(str(row[1]))) for row in rows]

    def list_intersecting_geometry(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        geometry: WKBElement,
        status_filter: str | None = None,
        exclude_zone_id: uuid.UUID | None = None,
    ) -> list[tuple[WorkZone, dict[str, Any]]]:
        """Find project work zones intersecting geometry via ST_Intersects (GiST-indexed).

        Boundary contact counts as intersection per domain invariant #3.
        Reusable by Phase 2 Week 2 reservation/coordination services.
        """
        stmt = select(
            WorkZone,
            func.ST_AsGeoJSON(WorkZone.geometry, 15).label("geojson_str"),
        ).where(
            WorkZone.project_id == project_id,
            WorkZone.geometry.intersects(geometry),
        )
        if status_filter is not None:
            stmt = stmt.where(WorkZone.status == status_filter)
        if exclude_zone_id is not None:
            stmt = stmt.where(WorkZone.id != exclude_zone_id)

        stmt = stmt.order_by(WorkZone.created_at.asc(), WorkZone.id.asc())
        rows = session.execute(stmt).all()
        return [(row[0], json.loads(str(row[1]))) for row in rows]

    def count_blocking_work_for_archive(
        self,
        session: Session,
        *,
        zone_id: uuid.UUID,
    ) -> tuple[int, int]:
        """Return (in_progress_work_package_count, confirmed_reservation_count)."""
        wp_count = int(
            session.scalar(
                select(func.count(WorkPackage.id)).where(
                    WorkPackage.work_zone_id == zone_id,
                    WorkPackage.status == "IN_PROGRESS",
                )
            )
            or 0
        )
        res_count = int(
            session.scalar(
                select(func.count(Reservation.id)).where(
                    Reservation.work_zone_id == zone_id,
                    Reservation.status == "CONFIRMED",
                )
            )
            or 0
        )
        return wp_count, res_count

    def create(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        name: str,
        geometry: WKBElement,
        created_by: uuid.UUID,
    ) -> WorkZone:
        zone = WorkZone(
            project_id=project_id,
            name=name,
            status="DRAFT",
            suspension_reason=None,
            geometry=geometry,
            created_by=created_by,
        )
        session.add(zone)
        session.flush()
        return zone
