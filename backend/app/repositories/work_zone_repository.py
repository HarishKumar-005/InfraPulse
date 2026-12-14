"""Persistence and PostGIS spatial query repository for WorkZone entities."""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any, Literal

from geoalchemy2 import WKBElement
from sqlalchemy import func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.reservation import Reservation
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone


def _mode_source_sql(zone_mode: Literal["DYNAMIC", "STATIC"]) -> str:
    if zone_mode == "STATIC":
        return (
            "SELECT id, project_id, name, zone_code, "
            "CASE WHEN is_active THEN 'ACTIVE' ELSE 'SUSPENDED' END AS status, "
            "geometry FROM static_zones"
        )
    return (
        "SELECT id, project_id, name, CAST(NULL AS VARCHAR(64)) AS zone_code, "
        "status, geometry FROM work_zones"
    )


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

    def get_zone_spatial_summary(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_id: uuid.UUID,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> dict[str, Any] | None:
        """Fetch persisted work-zone or static-zone metadata, PostGIS validity, and area."""
        source_sql = _mode_source_sql(zone_mode)
        stmt = text(
            f"""
            WITH zone_source AS ({source_sql})
            SELECT
                id,
                name,
                zone_code,
                status,
                ST_IsValid(geometry) AS is_valid,
                ST_IsValidReason(geometry) AS valid_reason,
                ST_Area(geometry::geography) AS area_m2,
                ST_AsGeoJSON(geometry, 15) AS geojson_str
            FROM zone_source
            WHERE id = :zone_id AND project_id = :project_id
            """
        )
        row = (
            session.execute(stmt, {"zone_id": zone_id, "project_id": project_id})
            .mappings()
            .first()
        )
        if row is None:
            return None
        return {
            "id": row["id"],
            "name": str(row["name"]),
            "zone_code": str(row["zone_code"]) if row["zone_code"] is not None else None,
            "status": str(row["status"]),
            "is_valid": bool(row["is_valid"]),
            "valid_reason": str(row["valid_reason"] or ""),
            "area_m2": float(row["area_m2"] or 0.0),
            "geometry": json.loads(str(row["geojson_str"])),
        }

    def analyze_spatial_relationships(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_id: uuid.UUID,
        include_disjoint: bool,
        limit: int,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> tuple[list[dict[str, Any]], dict[str, int], int]:
        """Compute GIS-03 PostGIS relationships, geography shared areas, and overlap GeoJSON."""
        source_sql = _mode_source_sql(zone_mode)
        base_cte = f"""
            WITH zone_source AS ({source_sql}),
            target AS (
                SELECT
                    id,
                    geometry,
                    ST_Area(geometry::geography) AS selected_area_m2
                FROM zone_source
                WHERE id = :zone_id AND project_id = :project_id
            ),
            evaluated AS (
                SELECT
                    w.id AS zone_id,
                    w.name AS zone_name,
                    w.zone_code AS zone_code,
                    w.status AS zone_status,
                    ST_IsValid(w.geometry) AS is_valid,
                    ST_IsValidReason(w.geometry) AS valid_reason,
                    ST_Area(w.geometry::geography) AS comparison_area_m2,
                    t.selected_area_m2,
                    ST_AsGeoJSON(w.geometry, 15) AS comparison_geojson,
                    ST_Intersects(t.geometry, w.geometry) AS intersects,
                    ST_Equals(t.geometry, w.geometry) AS is_equals,
                    ST_Covers(t.geometry, w.geometry) AS target_covers_other,
                    ST_Covers(w.geometry, t.geometry) AS other_covers_target,
                    ST_Touches(t.geometry, w.geometry) AS is_touches,
                    CASE
                        WHEN ST_Intersects(t.geometry, w.geometry)
                        THEN ST_Intersection(t.geometry, w.geometry)
                        ELSE NULL
                    END AS ix_geom
                FROM zone_source w
                CROSS JOIN target t
                WHERE w.project_id = :project_id
                  AND w.id <> t.id
                  AND (:include_disjoint OR ST_Intersects(t.geometry, w.geometry))
            ),
            classified AS (
                SELECT
                    *,
                    CASE
                        WHEN NOT intersects THEN 'DISJOINT'
                        WHEN is_equals THEN 'EQUALS'
                        WHEN target_covers_other THEN 'CONTAINS'
                        WHEN other_covers_target THEN 'WITHIN'
                        WHEN is_touches THEN 'TOUCHES'
                        ELSE 'PARTIAL_OVERLAP'
                    END AS relationship,
                    CASE
                        WHEN ix_geom IS NOT NULL AND NOT ST_IsEmpty(ix_geom)
                        THEN ST_CollectionExtract(ix_geom, 3)
                        ELSE NULL
                    END AS poly_geom,
                    CASE
                        WHEN ix_geom IS NOT NULL AND NOT ST_IsEmpty(ix_geom)
                        THEN ST_CollectionExtract(ix_geom, 2)
                        ELSE NULL
                    END AS line_geom,
                    CASE
                        WHEN ix_geom IS NOT NULL AND NOT ST_IsEmpty(ix_geom)
                        THEN ST_CollectionExtract(ix_geom, 1)
                        ELSE NULL
                    END AS point_geom
                FROM evaluated
            ),
            measured AS (
                SELECT
                    zone_id,
                    zone_name,
                    zone_code,
                    zone_status,
                    is_valid,
                    valid_reason,
                    relationship,
                    comparison_area_m2,
                    selected_area_m2,
                    comparison_geojson,
                    CASE
                        WHEN poly_geom IS NOT NULL AND NOT ST_IsEmpty(poly_geom)
                        THEN ST_Area(poly_geom::geography)
                        ELSE 0.0
                    END AS shared_area_m2,
                    CASE
                        WHEN ix_geom IS NOT NULL AND NOT ST_IsEmpty(ix_geom)
                        THEN ST_AsGeoJSON(ix_geom, 15)
                        ELSE NULL
                    END AS intersection_geojson,
                    CASE
                        WHEN poly_geom IS NOT NULL AND NOT ST_IsEmpty(poly_geom)
                        THEN ST_AsGeoJSON(poly_geom, 15)
                        ELSE NULL
                    END AS shared_polygon_geojson,
                    CASE
                        WHEN line_geom IS NOT NULL AND NOT ST_IsEmpty(line_geom)
                        THEN ST_AsGeoJSON(line_geom, 15)
                        ELSE NULL
                    END AS shared_boundary_geojson,
                    CASE
                        WHEN point_geom IS NOT NULL AND NOT ST_IsEmpty(point_geom)
                        THEN ST_AsGeoJSON(point_geom, 15)
                        ELSE NULL
                    END AS touch_points_geojson
                FROM classified
            )
        """

        counts_stmt = text(
            base_cte
            + """
            SELECT relationship, COUNT(*) AS cnt
            FROM classified
            GROUP BY relationship
            """
        )
        counts_rows = session.execute(
            counts_stmt,
            {
                "zone_id": zone_id,
                "project_id": project_id,
                "include_disjoint": include_disjoint,
            },
        ).mappings().all()

        relationship_counts: dict[str, int] = {
            "EQUALS": 0,
            "CONTAINS": 0,
            "WITHIN": 0,
            "PARTIAL_OVERLAP": 0,
            "TOUCHES": 0,
            "DISJOINT": 0,
        }
        total_compared = 0
        for r in counts_rows:
            rel = str(r["relationship"])
            cnt = int(r["cnt"])
            relationship_counts[rel] = cnt
            total_compared += cnt

        results_stmt = text(
            base_cte
            + """
            SELECT
                zone_id,
                zone_name,
                zone_code,
                zone_status,
                is_valid,
                valid_reason,
                relationship,
                comparison_area_m2,
                selected_area_m2,
                shared_area_m2,
                comparison_geojson,
                intersection_geojson,
                shared_polygon_geojson,
                shared_boundary_geojson,
                touch_points_geojson
            FROM measured
            ORDER BY
                CASE relationship
                    WHEN 'EQUALS' THEN 1
                    WHEN 'CONTAINS' THEN 2
                    WHEN 'WITHIN' THEN 3
                    WHEN 'PARTIAL_OVERLAP' THEN 4
                    WHEN 'TOUCHES' THEN 5
                    ELSE 6
                END ASC,
                shared_area_m2 DESC,
                zone_name ASC,
                zone_id ASC
            LIMIT :limit
            """
        )
        rows = session.execute(
            results_stmt,
            {
                "zone_id": zone_id,
                "project_id": project_id,
                "include_disjoint": include_disjoint,
                "limit": limit,
            },
        ).mappings().all()

        results: list[dict[str, Any]] = []
        for row in rows:
            results.append(
                {
                    "zone_id": row["zone_id"],
                    "zone_name": str(row["zone_name"]),
                    "zone_code": str(row["zone_code"]) if row["zone_code"] is not None else None,
                    "zone_status": str(row["zone_status"]),
                    "is_valid": bool(row["is_valid"]),
                    "valid_reason": str(row["valid_reason"] or ""),
                    "relationship": str(row["relationship"]),
                    "comparison_area_m2": float(row["comparison_area_m2"] or 0.0),
                    "selected_area_m2": float(row["selected_area_m2"] or 0.0),
                    "shared_area_m2": float(row["shared_area_m2"] or 0.0),
                    "geometry": json.loads(str(row["comparison_geojson"])),
                    "intersection_geojson": (
                        json.loads(str(row["intersection_geojson"]))
                        if row["intersection_geojson"]
                        else None
                    ),
                    "shared_polygon_geojson": (
                        json.loads(str(row["shared_polygon_geojson"]))
                        if row["shared_polygon_geojson"]
                        else None
                    ),
                    "shared_boundary_geojson": (
                        json.loads(str(row["shared_boundary_geojson"]))
                        if row["shared_boundary_geojson"]
                        else None
                    ),
                    "touch_points_geojson": (
                        json.loads(str(row["touch_points_geojson"]))
                        if row["touch_points_geojson"]
                        else None
                    ),
                }
            )

        return results, relationship_counts, total_compared

    def analyze_proximity(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_id: uuid.UUID,
        radius_m: float,
        limit: int,
        comparison_zone_id: uuid.UUID | None = None,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> tuple[list[dict[str, Any]], int]:
        """Compute GIS-04 PostGIS boundary-to-boundary proximity & distance measurements."""
        source_sql = _mode_source_sql(zone_mode)
        where_extra = (
            "AND w.id = :comparison_zone_id"
            if comparison_zone_id is not None
            else "AND ST_DWithin(t.geometry::geography, w.geometry::geography, :radius_m)"
        )
        base_sql = f"""
            WITH zone_source AS ({source_sql}),
            target AS (
                SELECT id, geometry
                FROM zone_source
                WHERE id = :zone_id AND project_id = :project_id
            ),
            matched AS (
                SELECT
                    w.id AS zone_id,
                    w.name AS zone_name,
                    w.zone_code AS zone_code,
                    w.status AS zone_status,
                    ST_IsValid(w.geometry) AS is_valid,
                    ST_IsValidReason(w.geometry) AS valid_reason,
                    ST_AsGeoJSON(w.geometry, 15) AS comparison_geojson,
                    CASE
                        WHEN ST_Touches(t.geometry, w.geometry) THEN 'TOUCHING'
                        WHEN ST_Intersects(t.geometry, w.geometry) THEN 'INTERSECTING'
                        ELSE 'WITHIN_DISTANCE'
                    END AS relationship,
                    CASE
                        WHEN ST_Intersects(t.geometry, w.geometry) THEN 0.0
                        ELSE ST_Distance(t.geometry::geography, w.geometry::geography)
                    END AS distance_m,
                    CASE
                        WHEN NOT ST_Intersects(t.geometry, w.geometry)
                        THEN ST_AsGeoJSON(ST_ShortestLine(t.geometry, w.geometry), 15)
                        ELSE NULL
                    END AS shortest_line_geojson
                FROM zone_source w
                CROSS JOIN target t
                WHERE w.project_id = :project_id
                  AND w.id <> t.id
                  {where_extra}
            )
        """
        params: dict[str, Any] = {
            "zone_id": zone_id,
            "project_id": project_id,
            "radius_m": radius_m,
            "limit": limit,
        }
        if comparison_zone_id is not None:
            params["comparison_zone_id"] = comparison_zone_id

        total_matching = int(
            session.scalar(text(base_sql + " SELECT COUNT(*) FROM matched"), params) or 0
        )

        rows = (
            session.execute(
                text(
                    base_sql
                    + """
                    SELECT
                        zone_id,
                        zone_name,
                        zone_code,
                        zone_status,
                        is_valid,
                        valid_reason,
                        comparison_geojson,
                        relationship,
                        distance_m,
                        shortest_line_geojson
                    FROM matched
                    ORDER BY distance_m ASC, zone_name ASC, zone_id ASC
                    LIMIT :limit
                    """
                ),
                params,
            )
            .mappings()
            .all()
        )

        results: list[dict[str, Any]] = []
        for row in rows:
            results.append(
                {
                    "zone_id": row["zone_id"],
                    "zone_name": str(row["zone_name"]),
                    "zone_code": str(row["zone_code"]) if row["zone_code"] is not None else None,
                    "zone_status": str(row["zone_status"]),
                    "is_valid": bool(row["is_valid"]),
                    "valid_reason": str(row["valid_reason"] or ""),
                    "relationship": str(row["relationship"]),
                    "distance_m": float(row["distance_m"] or 0.0),
                    "geometry": json.loads(str(row["comparison_geojson"])),
                    "shortest_line_geojson": (
                        json.loads(str(row["shortest_line_geojson"]))
                        if row["shortest_line_geojson"]
                        else None
                    ),
                }
            )
        return results, total_matching

    def generate_temporary_buffer(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_id: uuid.UUID,
        radius_m: float,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> dict[str, Any] | None:
        """Generate a temporary non-persisted PostGIS geography buffer in EPSG:4326."""
        source_sql = _mode_source_sql(zone_mode)
        stmt = text(
            f"""
            WITH zone_source AS ({source_sql}),
            target AS (
                SELECT geometry
                FROM zone_source
                WHERE id = :zone_id AND project_id = :project_id
            ),
            buf AS (
                SELECT ST_Multi(ST_Buffer(geometry::geography, :radius_m)::geometry) AS bgeom
                FROM target
            )
            SELECT
                ST_IsValid(bgeom) AS is_valid,
                ST_IsValidReason(bgeom) AS valid_reason,
                ST_Area(bgeom::geography) AS area_m2,
                ST_AsGeoJSON(bgeom, 15) AS geojson_str
            FROM buf
            """
        )
        row = (
            session.execute(
                stmt,
                {"zone_id": zone_id, "project_id": project_id, "radius_m": radius_m},
            )
            .mappings()
            .first()
        )
        if row is None or not row["geojson_str"]:
            return None
        return {
            "is_valid": bool(row["is_valid"]),
            "valid_reason": str(row["valid_reason"] or ""),
            "area_m2": float(row["area_m2"] or 0.0),
            "geometry": json.loads(str(row["geojson_str"])),
        }
