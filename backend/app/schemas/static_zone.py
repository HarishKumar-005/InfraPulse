"""Pydantic DTOs for predefined immutable StaticZone resources."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.work_zone import GeoJsonPolygonGeometry, NormalizedMultiPolygonGeoJson

ZoneMode = Literal["DYNAMIC", "STATIC"]


class StaticZoneCreateRequest(BaseModel):
    """Payload to register a predefined, boundary-immutable StaticZone."""

    model_config = ConfigDict(extra="forbid")

    zone_code: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    pincode: str | None = Field(default=None, max_length=16)
    locality_name: str | None = Field(default=None, max_length=200)
    boundary_source: str = Field(default="ADMIN_REGISTERED", min_length=1, max_length=120)
    is_demo_placeholder: bool = False
    is_active: bool = True
    geometry: GeoJsonPolygonGeometry

    @field_validator("zone_code")
    @classmethod
    def _clean_code(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Static zone code must not be blank.")
        return stripped

    @field_validator("name", "boundary_source")
    @classmethod
    def _clean_required_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("Field must not be blank.")
        return stripped

    @field_validator("pincode", "locality_name")
    @classmethod
    def _clean_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped if stripped else None


class StaticZoneActivationRequest(BaseModel):
    """Operational active/inactive toggle for a StaticZone without altering its boundary."""

    model_config = ConfigDict(extra="forbid")

    is_active: bool


class StaticZoneRead(BaseModel):
    """Authorised view of a registered StaticZone with canonical geometry metadata."""

    id: uuid.UUID
    project_id: uuid.UUID
    zone_mode: Literal["STATIC"] = "STATIC"
    zone_code: str
    name: str
    pincode: str | None
    locality_name: str | None
    boundary_source: str
    is_demo_placeholder: bool
    is_active: bool
    is_boundary_locked: bool = True
    geometry: NormalizedMultiPolygonGeoJson
    geometry_sha256: str
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime


class StaticZoneListResponse(BaseModel):
    """List of predefined StaticZones for a project regardless of active project mode."""

    project_id: uuid.UUID
    project_zone_mode: ZoneMode
    items: list[StaticZoneRead]
    total: int
    active_count: int
