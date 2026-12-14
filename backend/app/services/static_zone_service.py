"""Service layer for predefined, boundary-immutable StaticZone registration and activation."""
from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_WORK_ZONE, acquire_project_advisory_lock
from app.models.project import Project
from app.models.static_zone import StaticZone
from app.repositories.audit_repository import AuditRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.static_zone_repository import StaticZoneRepository
from app.repositories.work_zone_repository import (
    GeometryValidationError,
    WorkZoneRepository,
)
from app.schemas.static_zone import (
    StaticZoneActivationRequest,
    StaticZoneCreateRequest,
    StaticZoneListResponse,
    StaticZoneRead,
)
from app.schemas.work_zone import NormalizedMultiPolygonGeoJson
from app.services.zone_resolver_service import coerce_zone_mode


class StaticZoneService:
    """Manages immutable StaticZones independently of active project DYNAMIC/STATIC mode."""

    def __init__(
        self,
        *,
        static_zone_repo: StaticZoneRepository | None = None,
        work_zone_repo: WorkZoneRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
    ) -> None:
        self._static_zone_repo = static_zone_repo or StaticZoneRepository()
        self._work_zone_repo = work_zone_repo or WorkZoneRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()

    @staticmethod
    def canonical_geometry_sha256(normalized_geojson: dict[str, Any]) -> str:
        canonical = json.dumps(normalized_geojson, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def to_read_dto(zone: StaticZone, geojson: dict[str, Any]) -> StaticZoneRead:
        return StaticZoneRead(
            id=zone.id,
            project_id=zone.project_id,
            zone_mode="STATIC",
            zone_code=zone.zone_code,
            name=zone.name,
            pincode=zone.pincode,
            locality_name=zone.locality_name,
            boundary_source=zone.boundary_source,
            is_demo_placeholder=bool(zone.is_demo_placeholder),
            is_active=bool(zone.is_active),
            is_boundary_locked=True,
            geometry=NormalizedMultiPolygonGeoJson.model_validate(geojson),
            geometry_sha256=zone.geometry_sha256,
            created_by=zone.created_by,
            created_at=zone.created_at,
            updated_at=zone.updated_at,
        )

    def _require_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return project

    def _require_writable_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._require_project(session, project_id)
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; static zones cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def list_static_zones(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        active_only: bool | None = None,
    ) -> StaticZoneListResponse:
        """Inspect predefined StaticZones regardless of whether the project is DYNAMIC or STATIC."""
        project = self._require_project(session, auth.project_id)
        rows = self._static_zone_repo.list_for_project(
            session,
            project_id=project.id,
            active_only=active_only,
        )
        items = [self.to_read_dto(zone, geo) for zone, geo in rows]
        active_count = sum(1 for item in items if item.is_active) if active_only is None else (
            self._static_zone_repo.count_active_for_project(session, project_id=project.id)
        )
        return StaticZoneListResponse(
            project_id=project.id,
            project_zone_mode=coerce_zone_mode(project.zone_mode),
            items=items,
            total=len(items),
            active_count=active_count,
        )

    def register_static_zone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: StaticZoneCreateRequest,
        request_id: str | None = None,
    ) -> StaticZoneRead:
        """Register an immutable StaticZone in either DYNAMIC or STATIC project mode."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
        )
        session.expire_all()

        project = self._require_writable_project(session, auth.project_id)

        existing_code = self._static_zone_repo.get_by_code_ci(
            session,
            project_id=project.id,
            zone_code=payload.zone_code,
        )
        if existing_code is not None:
            raise AppError(
                code="STATIC_ZONE_CODE_EXISTS",
                message=f"Static zone code '{payload.zone_code}' already exists in this project.",
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            validated = self._work_zone_repo.validate_and_normalize_geometry(
                session,
                geojson_dict=payload.geometry.model_dump(),
            )
        except GeometryValidationError as exc:
            raise AppError(
                code="INVALID_GEOMETRY",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

        overlapping = self._static_zone_repo.find_overlapping_static_zones(
            session,
            project_id=project.id,
            geometry=validated.wkb_element,
        )
        if overlapping:
            codes = ", ".join(f"{z.zone_code} ({z.name})" for z in overlapping[:3])
            raise AppError(
                code="STATIC_ZONE_OVERLAP",
                message=(
                    f"Static zone '{payload.zone_code}' overlaps the interior area of existing "
                    f"static zone(s): {codes}. Adjacent boundary contact is permitted, but "
                    "overlapping static definitions are disallowed."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        geom_sha = self.canonical_geometry_sha256(validated.normalized_geojson)
        try:
            zone = self._static_zone_repo.create(
                session,
                project_id=project.id,
                zone_code=payload.zone_code,
                name=payload.name,
                pincode=payload.pincode,
                locality_name=payload.locality_name,
                boundary_source=payload.boundary_source,
                is_demo_placeholder=payload.is_demo_placeholder,
                is_active=payload.is_active,
                geometry=validated.wkb_element,
                geometry_sha256=geom_sha,
                created_by=auth.user_id,
            )
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise AppError(
                code="STATIC_ZONE_CODE_EXISTS",
                message=f"Static zone code '{payload.zone_code}' already exists in this project.",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        self._audit_repo.create_event(
            session,
            project_id=project.id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="STATIC_ZONE_CREATED",
            entity_type="static_zone",
            entity_id=str(zone.id),
            request_id=request_id,
            details={
                "zone_code": zone.zone_code,
                "name": zone.name,
                "pincode": zone.pincode,
                "locality_name": zone.locality_name,
                "boundary_source": zone.boundary_source,
                "is_demo_placeholder": zone.is_demo_placeholder,
                "is_active": zone.is_active,
                "project_zone_mode": project.zone_mode,
                "srid": 4326,
                "geometry_type": "MULTIPOLYGON",
                "geometry_sha256": geom_sha,
            },
        )
        session.commit()

        reloaded = self._static_zone_repo.get_by_id_in_project(
            session,
            static_zone_id=zone.id,
            project_id=project.id,
        )
        assert reloaded is not None
        return self.to_read_dto(reloaded[0], reloaded[1])

    def set_static_zone_activation(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        static_zone_id: uuid.UUID,
        payload: StaticZoneActivationRequest,
        request_id: str | None = None,
    ) -> StaticZoneRead:
        """Toggle StaticZone operational active/inactive state without altering geometry."""
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        reloaded = self._static_zone_repo.get_by_id_in_project(
            session,
            static_zone_id=static_zone_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if reloaded is None:
            raise AppError(
                code="STATIC_ZONE_NOT_FOUND",
                message="Static zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        zone, current_geojson = reloaded
        previous_active = bool(zone.is_active)
        if previous_active == payload.is_active:
            session.rollback()
            return self.to_read_dto(zone, current_geojson)

        zone.is_active = payload.is_active
        zone.updated_at = utc_now()
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="STATIC_ZONE_ACTIVATED" if payload.is_active else "STATIC_ZONE_DEACTIVATED",
            entity_type="static_zone",
            entity_id=str(zone.id),
            request_id=request_id,
            details={
                "zone_code": zone.zone_code,
                "name": zone.name,
                "before_is_active": previous_active,
                "after_is_active": payload.is_active,
                "geometry_sha256": zone.geometry_sha256,
            },
        )
        session.commit()

        refreshed = self._static_zone_repo.get_by_id_in_project(
            session,
            static_zone_id=zone.id,
            project_id=auth.project_id,
        )
        assert refreshed is not None
        return self.to_read_dto(refreshed[0], refreshed[1])
