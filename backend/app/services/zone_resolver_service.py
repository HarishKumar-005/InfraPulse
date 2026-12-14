"""Shared dual-mode zone resolver unifying Dynamic (WorkZone) and Static (StaticZone) lookup."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.models.project import Project
from app.models.reservation import Reservation
from app.models.static_zone import StaticZone
from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone
from app.repositories.static_zone_repository import StaticZoneRepository
from app.repositories.work_zone_repository import WorkZoneRepository
from app.schemas.work_zone import WorkZoneStatus, ZoneMode


def coerce_zone_mode(raw: str) -> ZoneMode:
    if raw == "STATIC":
        return "STATIC"
    return "DYNAMIC"


def coerce_dynamic_zone_status(raw: str) -> WorkZoneStatus:
    if raw in {"DRAFT", "ACTIVE", "SUSPENDED", "ARCHIVED"}:
        return cast(WorkZoneStatus, raw)
    return "DRAFT"


@dataclass(frozen=True)
class ResolvedZone:
    """Mode-normalized read representation of a Dynamic or Static project zone."""

    zone_id: uuid.UUID
    zone_mode: ZoneMode
    project_id: uuid.UUID
    name: str
    zone_code: str | None
    status: WorkZoneStatus
    is_active_for_allocation: bool
    is_boundary_locked: bool
    pincode: str | None
    locality_name: str | None
    boundary_source: str | None
    is_demo_placeholder: bool
    static_is_active: bool | None
    suspension_reason: str | None
    geometry_raw_wkb: bytes
    geometry_geojson: dict[str, Any]
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime
    geometry_sha256: str | None = None


class ZoneResolverService:
    """Unambiguous composite ``(zone_mode, zone_id)`` resolver shared across services."""

    def __init__(
        self,
        *,
        work_zone_repo: WorkZoneRepository | None = None,
        static_zone_repo: StaticZoneRepository | None = None,
    ) -> None:
        self._work_zone_repo = work_zone_repo or WorkZoneRepository()
        self._static_zone_repo = static_zone_repo or StaticZoneRepository()

    @staticmethod
    def from_dynamic(zone: WorkZone, geojson: dict[str, Any]) -> ResolvedZone:
        return ResolvedZone(
            zone_id=zone.id,
            zone_mode="DYNAMIC",
            project_id=zone.project_id,
            name=zone.name,
            zone_code=None,
            status=coerce_dynamic_zone_status(zone.status),
            is_active_for_allocation=zone.status == "ACTIVE",
            is_boundary_locked=False,
            pincode=None,
            locality_name=None,
            boundary_source=None,
            is_demo_placeholder=False,
            static_is_active=None,
            suspension_reason=zone.suspension_reason,
            geometry_raw_wkb=bytes(zone.geometry.data),
            geometry_geojson=geojson,
            created_by=zone.created_by,
            created_at=zone.created_at,
            updated_at=zone.updated_at,
            geometry_sha256=None,
        )

    @staticmethod
    def from_static(zone: StaticZone, geojson: dict[str, Any]) -> ResolvedZone:
        mapped_status: WorkZoneStatus = "ACTIVE" if zone.is_active else "SUSPENDED"
        return ResolvedZone(
            zone_id=zone.id,
            zone_mode="STATIC",
            project_id=zone.project_id,
            name=zone.name,
            zone_code=zone.zone_code,
            status=mapped_status,
            is_active_for_allocation=bool(zone.is_active),
            is_boundary_locked=True,
            pincode=zone.pincode,
            locality_name=zone.locality_name,
            boundary_source=zone.boundary_source,
            is_demo_placeholder=bool(zone.is_demo_placeholder),
            static_is_active=bool(zone.is_active),
            suspension_reason=None if zone.is_active else "Static zone deactivated by admin.",
            geometry_raw_wkb=bytes(zone.geometry.data),
            geometry_geojson=geojson,
            created_by=zone.created_by,
            created_at=zone.created_at,
            updated_at=zone.updated_at,
            geometry_sha256=zone.geometry_sha256,
        )

    def resolve_composite(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_mode: ZoneMode,
        zone_id: uuid.UUID,
        for_update: bool = False,
    ) -> ResolvedZone | None:
        if zone_mode == "STATIC":
            static_row = self._static_zone_repo.get_by_id_in_project(
                session,
                static_zone_id=zone_id,
                project_id=project_id,
                for_update=for_update,
            )
            if static_row is None:
                return None
            return self.from_static(static_row[0], static_row[1])

        dyn_row = self._work_zone_repo.get_by_id_in_project(
            session,
            zone_id=zone_id,
            project_id=project_id,
            for_update=for_update,
        )
        if dyn_row is None:
            return None
        return self.from_dynamic(dyn_row[0], dyn_row[1])

    def resolve_with_optional_mode(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_id: uuid.UUID,
        requested_mode: ZoneMode | None = None,
    ) -> ResolvedZone | None:
        """Resolve explicitly by ``requested_mode`` when supplied; otherwise fail on collision."""
        if requested_mode is not None:
            return self.resolve_composite(
                session,
                project_id=project_id,
                zone_mode=requested_mode,
                zone_id=zone_id,
            )

        dyn = self.resolve_composite(
            session,
            project_id=project_id,
            zone_mode="DYNAMIC",
            zone_id=zone_id,
        )
        static = self.resolve_composite(
            session,
            project_id=project_id,
            zone_mode="STATIC",
            zone_id=zone_id,
        )
        if dyn is not None and static is not None:
            raise AppError(
                code="AMBIGUOUS_ZONE_REFERENCE",
                message=(
                    "Zone identifier exists in both DYNAMIC and STATIC registries; "
                    "supply explicit zone_mode ('DYNAMIC' or 'STATIC')."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )
        return dyn or static

    def resolve_for_new_allocation(
        self,
        session: Session,
        *,
        project: Project,
        zone_id: uuid.UUID,
        requested_zone_mode: ZoneMode | None = None,
        for_update: bool = False,
    ) -> ResolvedZone:
        """Strictly resolve the target zone for a new reservation in the project's active mode."""
        active_mode = coerce_zone_mode(project.zone_mode)
        if requested_zone_mode is not None and requested_zone_mode != active_mode:
            raise AppError(
                code="ZONE_INACTIVE_MODE_MISMATCH",
                message=(
                    f"Project is operating in '{active_mode}' mode; new work requests cannot "
                    f"target '{requested_zone_mode}' zones."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        resolved = self.resolve_composite(
            session,
            project_id=project.id,
            zone_mode=active_mode,
            zone_id=zone_id,
            for_update=for_update,
        )
        if resolved is None:
            other_mode: Literal["DYNAMIC", "STATIC"] = (
                "STATIC" if active_mode == "DYNAMIC" else "DYNAMIC"
            )
            in_other_mode = self.resolve_composite(
                session,
                project_id=project.id,
                zone_mode=other_mode,
                zone_id=zone_id,
                for_update=False,
            )
            if in_other_mode is not None:
                raise AppError(
                    code="ZONE_INACTIVE_MODE_MISMATCH",
                    message=(
                        f"Zone '{in_other_mode.name}' belongs to the inactive '{other_mode}' "
                        f"mode while project '{project.name}' is in '{active_mode}' mode."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Zone was not found in the active zone mode for this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if not resolved.is_active_for_allocation:
            if active_mode == "STATIC":
                raise AppError(
                    code="STATIC_ZONE_INACTIVE",
                    message=(
                        f"Static zone '{resolved.name}' ({resolved.zone_code}) is inactive; "
                        "only active static zones can be allocated."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )
            raise AppError(
                code="WORK_ZONE_NOT_ACTIVE",
                message=(
                    f"Work zone '{resolved.name}' is '{resolved.status}'; "
                    "only ACTIVE work zones can be reserved."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        return resolved

    def resolve_for_work_package(
        self,
        session: Session,
        *,
        wp: WorkPackage,
        for_update: bool = False,
    ) -> ResolvedZone | None:
        return self.resolve_composite(
            session,
            project_id=wp.project_id,
            zone_mode=coerce_zone_mode(wp.assigned_zone_mode),
            zone_id=wp.effective_zone_id,
            for_update=for_update,
        )

    def resolve_for_reservation(
        self,
        session: Session,
        *,
        reservation: Reservation,
        for_update: bool = False,
    ) -> ResolvedZone | None:
        return self.resolve_composite(
            session,
            project_id=reservation.project_id,
            zone_mode=coerce_zone_mode(reservation.assigned_zone_mode),
            zone_id=reservation.effective_zone_id,
            for_update=for_update,
        )

    def list_mode_zones(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        mode: ZoneMode,
        status_filter: WorkZoneStatus | None = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> list[ResolvedZone]:
        if mode == "STATIC":
            active_only: bool | None = None
            if status_filter == "ACTIVE":
                active_only = True
            elif status_filter == "SUSPENDED":
                active_only = False
            elif status_filter in {"DRAFT", "ARCHIVED"}:
                return []
            rows = self._static_zone_repo.list_for_project(
                session,
                project_id=project_id,
                active_only=active_only,
                bbox=bbox,
            )
            return [self.from_static(zone, geo) for zone, geo in rows]

        dyn_rows = self._work_zone_repo.list_for_project(
            session,
            project_id=project_id,
            status_filter=status_filter,
            bbox=bbox,
        )
        return [self.from_dynamic(zone, geo) for zone, geo in dyn_rows]
