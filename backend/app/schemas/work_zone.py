"""Pydantic DTOs and GeoJSON structural validators for PostGIS work zones."""
from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WorkZoneStatus = Literal["DRAFT", "ACTIVE", "SUSPENDED", "ARCHIVED"]
ZoneMode = Literal["DYNAMIC", "STATIC"]
ZoneConflictStatus = Literal[
    "CONFLICT_DETECTED",
    "NO_DETECTED_CONFLICT",
    "NOT_ANALYSED",
]
MAX_GEOMETRY_VERTICES = 5000
MAX_COORDINATE_JSON_CHARS = 512_000


def _validate_ring(ring: object, *, max_vertices: int, running_count: int) -> int:
    if not isinstance(ring, list):
        raise ValueError("Polygon ring must be an array of [longitude, latitude] coordinates.")
    if len(ring) < 4:
        raise ValueError("Polygon ring must contain at least 4 coordinate positions.")
    next_count = running_count + len(ring)
    if next_count > max_vertices:
        raise ValueError(
            f"Geometry exceeds maximum allowed vertex count of {max_vertices}."
        )

    for idx, point in enumerate(ring):
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError(
                f"Coordinate at index {idx} must be a 2-element [longitude, latitude] array."
            )
        lon_raw, lat_raw = point[0], point[1]
        if isinstance(lon_raw, bool) or isinstance(lat_raw, bool):
            raise ValueError("Coordinate values must be finite numbers, not booleans.")
        if not isinstance(lon_raw, (int, float)) or not isinstance(lat_raw, (int, float)):
            raise ValueError("Coordinate values must be finite numbers.")
        lon = float(lon_raw)
        lat = float(lat_raw)
        if not math.isfinite(lon) or not math.isfinite(lat):
            raise ValueError("Coordinate values must be finite (NaN/Infinity are rejected).")
        if lon < -180.0 or lon > 180.0:
            raise ValueError(f"Longitude {lon} is out of valid WGS84 range [-180, 180].")
        if lat < -90.0 or lat > 90.0:
            raise ValueError(f"Latitude {lat} is out of valid WGS84 range [-90, 90].")

    first_lon, first_lat = float(ring[0][0]), float(ring[0][1])
    last_lon, last_lat = float(ring[-1][0]), float(ring[-1][1])
    if first_lon != last_lon or first_lat != last_lat:
        raise ValueError("Polygon ring must be closed (first and last coordinates must match).")
    return next_count


class GeoJsonPolygonGeometry(BaseModel):
    """GeoJSON Polygon or MultiPolygon input validated before PostGIS checks."""

    model_config = ConfigDict(extra="forbid")

    type: Literal["Polygon", "MultiPolygon"]
    coordinates: Any

    @model_validator(mode="after")
    def _validate_structure_and_bounds(self) -> GeoJsonPolygonGeometry:
        import json

        serialized = json.dumps(self.coordinates, separators=(",", ":"))
        if len(serialized) > MAX_COORDINATE_JSON_CHARS:
            raise ValueError("Geometry payload exceeds maximum permitted size.")

        coords = self.coordinates
        if not isinstance(coords, list) or not coords:
            raise ValueError("Geometry coordinates must be a non-empty array.")

        vertex_count = 0
        if self.type == "Polygon":
            for ring in coords:
                vertex_count = _validate_ring(
                    ring, max_vertices=MAX_GEOMETRY_VERTICES, running_count=vertex_count
                )
        else:
            for polygon in coords:
                if not isinstance(polygon, list) or not polygon:
                    raise ValueError("MultiPolygon elements must be non-empty Polygon ring arrays.")
                for ring in polygon:
                    vertex_count = _validate_ring(
                        ring, max_vertices=MAX_GEOMETRY_VERTICES, running_count=vertex_count
                    )
        return self


class NormalizedMultiPolygonGeoJson(BaseModel):
    """Canonical GeoJSON MultiPolygon representation returned by API responses."""

    type: Literal["MultiPolygon"] = "MultiPolygon"
    coordinates: list[list[list[list[float]]]]


class WorkZoneProperties(BaseModel):
    """Safe WorkZone or StaticZone attributes serialized into GeoJSON Feature.properties."""

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    status: WorkZoneStatus
    suspension_reason: str | None
    conflict_status: ZoneConflictStatus = "NOT_ANALYSED"
    conflict_count: int = 0
    zone_mode: ZoneMode = "DYNAMIC"
    zone_code: str | None = None
    pincode: str | None = None
    locality_name: str | None = None
    boundary_source: str | None = None
    is_demo_placeholder: bool = False
    is_boundary_locked: bool = False
    is_active_mode: bool = True
    static_is_active: bool | None = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class WorkZoneFeature(BaseModel):
    """GeoJSON Feature representation of a persisted WorkZone or StaticZone."""

    type: Literal["Feature"] = "Feature"
    id: uuid.UUID
    geometry: NormalizedMultiPolygonGeoJson
    properties: WorkZoneProperties


class WorkZoneFeatureCollection(BaseModel):
    """GeoJSON FeatureCollection of authorised project WorkZones or StaticZones."""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    project_zone_mode: ZoneMode = "DYNAMIC"
    resolved_mode: ZoneMode = "DYNAMIC"
    features: list[WorkZoneFeature]


class WorkZoneCreateRequest(BaseModel):
    """Payload to create a new DRAFT work zone (PROJECT_ADMINISTRATOR only)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    geometry: GeoJsonPolygonGeometry

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Work-zone name must not be blank.")
        return stripped


class WorkZoneUpdateRequest(BaseModel):
    """Payload to edit a DRAFT work zone's name and/or geometry."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    geometry: GeoJsonPolygonGeometry | None = None

    @field_validator("name")
    @classmethod
    def _clean_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("Work-zone name must not be blank.")
        return stripped

    @model_validator(mode="after")
    def _require_non_empty_patch(self) -> WorkZoneUpdateRequest:
        if not self.model_fields_set:
            raise ValueError("At least one updatable field ('name' or 'geometry') is required.")
        return self


class WorkZoneStatusTransitionRequest(BaseModel):
    """Explicit lifecycle transition payload for a work zone."""

    model_config = ConfigDict(extra="forbid")

    status: WorkZoneStatus
    suspension_reason: str | None = Field(default=None, max_length=1000)

    @field_validator("suspension_reason")
    @classmethod
    def _clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


def parse_bbox_query(raw_bbox: str) -> tuple[float, float, float, float]:
    """Parse and validate minLon,minLat,maxLon,maxLat query parameter."""
    parts = [part.strip() for part in raw_bbox.split(",")]
    if len(parts) != 4:
        raise ValueError("Bounding box must contain 4 numbers: minLon,minLat,maxLon,maxLat.")
    try:
        min_lon, min_lat, max_lon, max_lat = (float(p) for p in parts)
    except ValueError as exc:
        raise ValueError("Bounding box values must be valid numbers.") from exc

    if not all(math.isfinite(v) for v in (min_lon, min_lat, max_lon, max_lat)):
        raise ValueError("Bounding box coordinates must be finite numbers.")
    if min_lon < -180.0 or max_lon > 180.0 or min_lon >= max_lon:
        raise ValueError("Bounding box longitudes must satisfy -180 <= minLon < maxLon <= 180.")
    if min_lat < -90.0 or max_lat > 90.0 or min_lat >= max_lat:
        raise ValueError("Bounding box latitudes must satisfy -90 <= minLat < maxLat <= 90.")
    return min_lon, min_lat, max_lon, max_lat


SpatialRelationship = Literal[
    "EQUALS",
    "CONTAINS",
    "WITHIN",
    "PARTIAL_OVERLAP",
    "TOUCHES",
    "DISJOINT",
]

ProximityRelationship = Literal[
    "INTERSECTING",
    "TOUCHING",
    "WITHIN_DISTANCE",
]

MAX_PROXIMITY_RADIUS_M = 10_000.0


class SpatialAnalysisRequest(BaseModel):
    """Parameters for GIS-03 work-zone spatial relationship & overlap analysis."""

    model_config = ConfigDict(extra="forbid")

    include_disjoint: bool = False
    limit: int = Field(default=100, ge=1, le=500)


class SpatialAnalysisZoneSummary(BaseModel):
    """Authoritative selected work-zone summary with PostGIS geography area."""

    id: uuid.UUID
    name: str
    status: WorkZoneStatus
    zone_mode: ZoneMode = "DYNAMIC"
    zone_code: str | None = None
    area_m2: float
    area_ha: float
    geometry: NormalizedMultiPolygonGeoJson


class SpatialAnalysisComparisonResult(BaseModel):
    """Single comparison work-zone spatial relationship and overlap measurement."""

    zone_id: uuid.UUID
    zone_name: str
    zone_status: WorkZoneStatus
    zone_mode: ZoneMode = "DYNAMIC"
    zone_code: str | None = None
    relationship: SpatialRelationship
    area_m2: float
    area_ha: float
    shared_area_m2: float
    shared_area_ha: float
    overlap_pct_selected: float
    overlap_pct_comparison: float
    geometry: NormalizedMultiPolygonGeoJson
    intersection_geojson: dict[str, Any] | None = None
    shared_polygon_geojson: dict[str, Any] | None = None
    shared_boundary_geojson: dict[str, Any] | None = None
    touch_points_geojson: dict[str, Any] | None = None


class SpatialAnalysisResponse(BaseModel):
    """GIS-03 authoritative PostGIS spatial intersection & overlap response."""

    selected_zone: SpatialAnalysisZoneSummary
    total_compared: int
    returned_count: int
    relationship_counts: dict[SpatialRelationship, int]
    warnings: list[str]
    advisory_note: str
    results: list[SpatialAnalysisComparisonResult]


class ProximityAnalysisRequest(BaseModel):
    """Parameters for GIS-04 proximity, shortest-distance, and buffer analysis."""

    model_config = ConfigDict(extra="forbid")

    radius_m: float = Field(default=100.0, gt=0.0, le=MAX_PROXIMITY_RADIUS_M)
    include_buffer: bool = True
    limit: int = Field(default=100, ge=1, le=500)
    comparison_zone_id: uuid.UUID | None = None

    @field_validator("radius_m")
    @classmethod
    def _validate_finite_radius(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("Search radius must be a finite number in metres.")
        return float(value)


class ProximityComparisonResult(BaseModel):
    """Boundary-to-boundary PostGIS distance result for a comparison work zone."""

    zone_id: uuid.UUID
    zone_name: str
    zone_status: WorkZoneStatus
    zone_mode: ZoneMode = "DYNAMIC"
    zone_code: str | None = None
    relationship: ProximityRelationship
    distance_m: float
    distance_km: float
    geometry: NormalizedMultiPolygonGeoJson
    shortest_line_geojson: dict[str, Any] | None = None


class ProximityBufferGeometry(BaseModel):
    """Temporary PostGIS geography buffer (never persisted to the database)."""

    radius_m: float
    radius_km: float
    area_m2: float
    area_ha: float
    geometry: NormalizedMultiPolygonGeoJson
    persisted: Literal[False] = False


class ProximityAnalysisResponse(BaseModel):
    """GIS-04 authoritative PostGIS proximity, distance, and buffer response."""

    selected_zone: SpatialAnalysisZoneSummary
    radius_m: float
    radius_km: float
    total_matching: int
    returned_count: int
    buffer: ProximityBufferGeometry | None = None
    warnings: list[str]
    advisory_note: str
    results: list[ProximityComparisonResult]
