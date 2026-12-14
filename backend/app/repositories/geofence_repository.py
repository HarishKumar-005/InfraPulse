"""PostGIS geofence query and check-persistence repository."""
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, joinedload

from app.models.evidence_geofence_check import EvidenceGeofenceCheck


def compute_geometry_sha256(geojson_str: str) -> str:
    """Compute canonical SHA-256 fingerprint matching WorkZoneService._geometry_sha256."""
    parsed = json.loads(geojson_str)
    canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class WorkZoneGeometryContext:
    """Authoritative database work-zone or static-zone geometry health and snapshot."""

    work_zone_id: uuid.UUID
    zone_name: str
    zone_status: str
    zone_updated_at: datetime
    has_geometry: bool
    is_empty: bool
    is_valid: bool
    valid_reason: str | None
    srid: int
    geom_type: str
    geometry_sha256: str | None
    zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC"

    @property
    def is_usable_polygon(self) -> bool:
        return (
            self.has_geometry
            and not self.is_empty
            and self.is_valid
            and self.srid == 4326
            and self.geom_type in {"POLYGON", "MULTIPOLYGON"}
            and self.geometry_sha256 is not None
        )


@dataclass(frozen=True)
class PostGISPointGeofenceMeasurement:
    """Authoritative PostGIS boundary-aware evaluation for one WGS84 point."""

    zone_context: WorkZoneGeometryContext
    is_covered: bool | None
    is_on_boundary: bool | None
    distance_to_boundary_m: float | None


class GeofenceRepository:
    """Parameterized PostGIS spatial queries and append-only geofence persistence."""

    def get_zone_geometry_context(
        self,
        session: Session,
        *,
        work_zone_id: uuid.UUID,
        project_id: uuid.UUID,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> WorkZoneGeometryContext | None:
        table_cte = (
            """
            SELECT id, project_id, name,
                   CASE WHEN is_active THEN 'ACTIVE' ELSE 'INACTIVE' END AS status,
                   updated_at, geometry
            FROM static_zones
            """
            if zone_mode == "STATIC"
            else "SELECT id, project_id, name, status, updated_at, geometry FROM work_zones"
        )
        stmt = text(
            f"""
            WITH zone_source AS ({table_cte})
            SELECT
                w.id AS work_zone_id,
                w.name AS zone_name,
                w.status AS zone_status,
                w.updated_at AS zone_updated_at,
                w.geometry IS NOT NULL AS has_geometry,
                COALESCE(ST_IsEmpty(w.geometry), TRUE) AS is_empty,
                COALESCE(ST_IsValid(w.geometry), FALSE) AS is_valid,
                ST_IsValidReason(w.geometry) AS valid_reason,
                COALESCE(ST_SRID(w.geometry), 0) AS srid,
                UPPER(COALESCE(GeometryType(w.geometry), '')) AS geom_type,
                CASE
                    WHEN w.geometry IS NOT NULL AND NOT ST_IsEmpty(w.geometry)
                    THEN ST_AsGeoJSON(w.geometry, 15)
                    ELSE NULL
                END AS geojson_str
            FROM zone_source w
            WHERE w.id = :work_zone_id
              AND w.project_id = :project_id
            """
        )
        row = (
            session.execute(
                stmt,
                {"work_zone_id": work_zone_id, "project_id": project_id},
            )
            .mappings()
            .first()
        )
        if row is None:
            return None

        geojson_str = row["geojson_str"]
        return WorkZoneGeometryContext(
            work_zone_id=row["work_zone_id"],
            zone_mode=zone_mode,
            zone_name=str(row["zone_name"]),
            zone_status=str(row["zone_status"]),
            zone_updated_at=row["zone_updated_at"],
            has_geometry=bool(row["has_geometry"]),
            is_empty=bool(row["is_empty"]),
            is_valid=bool(row["is_valid"]),
            valid_reason=str(row["valid_reason"]) if row["valid_reason"] is not None else None,
            srid=int(row["srid"]),
            geom_type=str(row["geom_type"]),
            geometry_sha256=(
                compute_geometry_sha256(str(geojson_str)) if geojson_str is not None else None
            ),
        )

    def get_current_zone_contexts_map(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_refs: Sequence[tuple[Literal["DYNAMIC", "STATIC"], uuid.UUID]] | None = None,
        work_zone_ids: Sequence[uuid.UUID] | None = None,
    ) -> dict[tuple[Literal["DYNAMIC", "STATIC"], uuid.UUID], WorkZoneGeometryContext]:
        refs: set[tuple[Literal["DYNAMIC", "STATIC"], uuid.UUID]] = set(zone_refs or ())
        if work_zone_ids:
            for wz_id in work_zone_ids:
                refs.add(("DYNAMIC", wz_id))
        if not refs:
            return {}
        contexts: dict[tuple[Literal["DYNAMIC", "STATIC"], uuid.UUID], WorkZoneGeometryContext] = {}
        for mode, wz_id in sorted(refs):
            ctx = self.get_zone_geometry_context(
                session,
                work_zone_id=wz_id,
                project_id=project_id,
                zone_mode=mode,
            )
            if ctx is not None:
                contexts[(mode, wz_id)] = ctx
        return contexts

    def measure_point_against_work_zone(
        self,
        session: Session,
        *,
        work_zone_id: uuid.UUID,
        project_id: uuid.UUID,
        longitude: float,
        latitude: float,
        zone_mode: Literal["DYNAMIC", "STATIC"] = "DYNAMIC",
    ) -> PostGISPointGeofenceMeasurement | None:
        """Evaluate ST_Covers, ST_Boundary, and geography ST_Distance in PostGIS (EPSG:4326)."""
        table_cte = (
            """
            SELECT id, project_id, name,
                   CASE WHEN is_active THEN 'ACTIVE' ELSE 'INACTIVE' END AS status,
                   updated_at, geometry
            FROM static_zones
            """
            if zone_mode == "STATIC"
            else "SELECT id, project_id, name, status, updated_at, geometry FROM work_zones"
        )
        stmt = text(
            f"""
            WITH pt AS (
                SELECT ST_SetSRID(ST_MakePoint(:longitude, :latitude), 4326) AS g
            ),
            zone_source AS ({table_cte})
            SELECT
                w.id AS work_zone_id,
                w.name AS zone_name,
                w.status AS zone_status,
                w.updated_at AS zone_updated_at,
                w.geometry IS NOT NULL AS has_geometry,
                COALESCE(ST_IsEmpty(w.geometry), TRUE) AS is_empty,
                COALESCE(ST_IsValid(w.geometry), FALSE) AS is_valid,
                ST_IsValidReason(w.geometry) AS valid_reason,
                COALESCE(ST_SRID(w.geometry), 0) AS srid,
                UPPER(COALESCE(GeometryType(w.geometry), '')) AS geom_type,
                CASE
                    WHEN w.geometry IS NOT NULL AND NOT ST_IsEmpty(w.geometry)
                    THEN ST_AsGeoJSON(w.geometry, 15)
                    ELSE NULL
                END AS geojson_str,
                CASE
                    WHEN w.geometry IS NOT NULL
                     AND NOT ST_IsEmpty(w.geometry)
                     AND ST_IsValid(w.geometry)
                     AND ST_SRID(w.geometry) = 4326
                     AND UPPER(GeometryType(w.geometry)) IN ('POLYGON', 'MULTIPOLYGON')
                    THEN ST_Covers(w.geometry, pt.g)
                    ELSE NULL
                END AS is_covered,
                CASE
                    WHEN w.geometry IS NOT NULL
                     AND NOT ST_IsEmpty(w.geometry)
                     AND ST_IsValid(w.geometry)
                     AND ST_SRID(w.geometry) = 4326
                     AND UPPER(GeometryType(w.geometry)) IN ('POLYGON', 'MULTIPOLYGON')
                    THEN ST_Covers(ST_Boundary(w.geometry), pt.g)
                    ELSE NULL
                END AS is_on_boundary,
                CASE
                    WHEN w.geometry IS NOT NULL
                     AND NOT ST_IsEmpty(w.geometry)
                     AND ST_IsValid(w.geometry)
                     AND ST_SRID(w.geometry) = 4326
                     AND UPPER(GeometryType(w.geometry)) IN ('POLYGON', 'MULTIPOLYGON')
                    THEN CASE
                        WHEN ST_Covers(ST_Boundary(w.geometry), pt.g) THEN 0.0
                        WHEN ST_Covers(w.geometry, pt.g)
                            THEN ST_Distance(ST_Boundary(w.geometry)::geography, pt.g::geography)
                        ELSE ST_Distance(w.geometry::geography, pt.g::geography)
                    END
                    ELSE NULL
                END AS distance_to_boundary_m
            FROM zone_source w
            CROSS JOIN pt
            WHERE w.id = :work_zone_id
              AND w.project_id = :project_id
            """
        )
        row = (
            session.execute(
                stmt,
                {
                    "work_zone_id": work_zone_id,
                    "project_id": project_id,
                    "longitude": longitude,
                    "latitude": latitude,
                },
            )
            .mappings()
            .first()
        )
        if row is None:
            return None

        geojson_str = row["geojson_str"]
        ctx = WorkZoneGeometryContext(
            work_zone_id=row["work_zone_id"],
            zone_mode=zone_mode,
            zone_name=str(row["zone_name"]),
            zone_status=str(row["zone_status"]),
            zone_updated_at=row["zone_updated_at"],
            has_geometry=bool(row["has_geometry"]),
            is_empty=bool(row["is_empty"]),
            is_valid=bool(row["is_valid"]),
            valid_reason=str(row["valid_reason"]) if row["valid_reason"] is not None else None,
            srid=int(row["srid"]),
            geom_type=str(row["geom_type"]),
            geometry_sha256=(
                compute_geometry_sha256(str(geojson_str)) if geojson_str is not None else None
            ),
        )
        raw_dist = row["distance_to_boundary_m"]
        is_on_boundary = bool(row["is_on_boundary"]) if row["is_on_boundary"] is not None else None
        distance_m = (
            0.0
            if is_on_boundary is True
            else (max(0.0, float(raw_dist)) if raw_dist is not None else None)
        )
        return PostGISPointGeofenceMeasurement(
            zone_context=ctx,
            is_covered=bool(row["is_covered"]) if row["is_covered"] is not None else None,
            is_on_boundary=is_on_boundary,
            distance_to_boundary_m=distance_m,
        )

    def get_next_sequence(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
    ) -> int:
        max_seq = session.scalar(
            select(func.coalesce(func.max(EvidenceGeofenceCheck.evaluation_sequence), 0)).where(
                EvidenceGeofenceCheck.evidence_id == evidence_id
            )
        )
        return int(max_seq or 0) + 1

    def create_check(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        assigned_zone_mode: str = "DYNAMIC",
        work_zone_id: uuid.UUID | None,
        static_zone_id: uuid.UUID | None = None,
        evaluation_sequence: int,
        geofence_status: str,
        location_provenance: str | None,
        reported_accuracy_m: float | None,
        max_accuracy_threshold_m: float,
        distance_to_boundary_m: float | None,
        is_point_within_geometry: bool | None,
        zone_geometry_sha256: str | None,
        zone_updated_at_evaluated: datetime | None,
        trigger_source: str,
        evaluated_by_user_id: uuid.UUID | None,
        evaluated_at: datetime,
        reason: str,
    ) -> EvidenceGeofenceCheck:
        row = EvidenceGeofenceCheck(
            evidence_id=evidence_id,
            assigned_zone_mode=assigned_zone_mode,
            work_zone_id=work_zone_id if assigned_zone_mode == "DYNAMIC" else None,
            static_zone_id=static_zone_id if assigned_zone_mode == "STATIC" else None,
            evaluation_sequence=evaluation_sequence,
            geofence_status=geofence_status,
            location_provenance=location_provenance,
            reported_accuracy_m=reported_accuracy_m,
            max_accuracy_threshold_m=max_accuracy_threshold_m,
            distance_to_boundary_m=distance_to_boundary_m,
            is_point_within_geometry=is_point_within_geometry,
            zone_geometry_sha256=zone_geometry_sha256,
            zone_updated_at_evaluated=zone_updated_at_evaluated,
            trigger_source=trigger_source,
            evaluated_by_user_id=evaluated_by_user_id,
            evaluated_at=evaluated_at,
            reason=reason[:500],
        )
        session.add(row)
        session.flush()
        return row

    def list_checks_for_evidence(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
    ) -> list[EvidenceGeofenceCheck]:
        stmt = (
            select(EvidenceGeofenceCheck)
            .options(
                joinedload(EvidenceGeofenceCheck.work_zone),
                joinedload(EvidenceGeofenceCheck.static_zone),
            )
            .where(EvidenceGeofenceCheck.evidence_id == evidence_id)
            .order_by(EvidenceGeofenceCheck.evaluation_sequence.asc())
        )
        return list(session.scalars(stmt).unique())

    def list_latest_checks_by_evidence_ids(
        self,
        session: Session,
        *,
        evidence_ids: Sequence[uuid.UUID],
    ) -> dict[uuid.UUID, Any]:
        """Not strictly needed when joinedload(Evidence.geofence_checks) is active."""
        if not evidence_ids:
            return {}
        rows = session.scalars(
            select(EvidenceGeofenceCheck)
            .where(EvidenceGeofenceCheck.evidence_id.in_(list(evidence_ids)))
            .order_by(
                EvidenceGeofenceCheck.evidence_id.asc(),
                EvidenceGeofenceCheck.evaluation_sequence.asc(),
            )
        )
        latest: dict[uuid.UUID, EvidenceGeofenceCheck] = {}
        for row in rows:
            latest[row.evidence_id] = row
        return latest
