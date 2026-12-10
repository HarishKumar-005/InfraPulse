"""Geospatial work-zone validation, lifecycle state machine, and audit service."""
from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from typing import Any

from fastapi import status
from sqlalchemy.orm import Session

from app.api.v1.error_handlers import AppError
from app.core.permissions import ProjectAuthContext
from app.db.base import utc_now
from app.db.locks import LOCK_NAMESPACE_WORK_ZONE, acquire_project_advisory_lock
from app.models.project import Project
from app.models.work_zone import WorkZone
from app.repositories.audit_repository import AuditRepository
from app.repositories.project_repository import ProjectRepository
from app.repositories.reservation_repository import ReservationRepository
from app.repositories.work_package_repository import WorkPackageRepository
from app.repositories.work_zone_repository import (
    GeometryValidationError,
    ValidatedPostgisGeometry,
    WorkZoneRepository,
)
from app.schemas.work_zone import (
    GeoJsonPolygonGeometry,
    NormalizedMultiPolygonGeoJson,
    ProximityAnalysisRequest,
    ProximityAnalysisResponse,
    ProximityBufferGeometry,
    ProximityComparisonResult,
    ProximityRelationship,
    SpatialAnalysisComparisonResult,
    SpatialAnalysisRequest,
    SpatialAnalysisResponse,
    SpatialAnalysisZoneSummary,
    SpatialRelationship,
    WorkZoneCreateRequest,
    WorkZoneFeature,
    WorkZoneFeatureCollection,
    WorkZoneProperties,
    WorkZoneStatus,
    WorkZoneStatusTransitionRequest,
    WorkZoneUpdateRequest,
    ZoneConflictStatus,
    parse_bbox_query,
)
from app.services.activity_compatibility_service import (
    ActivityCompatibilityService,
    canonicalize_activity_pair,
)

ALLOWED_WORK_ZONE_TRANSITIONS: dict[str, frozenset[str]] = {
    "DRAFT": frozenset({"ACTIVE", "ARCHIVED"}),
    "ACTIVE": frozenset({"SUSPENDED", "ARCHIVED"}),
    "SUSPENDED": frozenset({"ACTIVE", "ARCHIVED"}),
    "ARCHIVED": frozenset(),
}

STATUS_AUDIT_ACTION: dict[str, str] = {
    "ACTIVE": "WORK_ZONE_ACTIVATED",
    "SUSPENDED": "WORK_ZONE_SUSPENDED",
    "ARCHIVED": "WORK_ZONE_ARCHIVED",
}

GIS_ADVISORY_NOTE = (
    "GIS spatial analysis is advisory only and does not determine operational "
    "reservation conflicts or quality inspection approval."
)


class WorkZoneService:
    """Coordinates PostGIS geometry validation, work-zone CRUD, transitions, and auditing."""

    def __init__(
        self,
        *,
        zone_repo: WorkZoneRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
        reservation_repo: ReservationRepository | None = None,
        work_package_repo: WorkPackageRepository | None = None,
        compatibility_service: ActivityCompatibilityService | None = None,
    ) -> None:
        self._zone_repo = zone_repo or WorkZoneRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._reservation_repo = reservation_repo or ReservationRepository()
        self._work_package_repo = work_package_repo or WorkPackageRepository()
        self._compatibility_service = compatibility_service or ActivityCompatibilityService(
            project_repo=self._project_repo,
            audit_repo=self._audit_repo,
            reservation_repo=self._reservation_repo,
        )

    @staticmethod
    def _geometry_sha256(normalized_geojson: dict[str, Any]) -> str:
        canonical = json.dumps(normalized_geojson, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def _coerce_status(raw: str) -> WorkZoneStatus:
        if raw == "ACTIVE":
            return "ACTIVE"
        if raw == "SUSPENDED":
            return "SUSPENDED"
        if raw == "ARCHIVED":
            return "ARCHIVED"
        return "DRAFT"

    @classmethod
    def to_feature(
        cls,
        zone: WorkZone,
        geojson_dict: dict[str, Any],
        *,
        conflict_status: ZoneConflictStatus = "NOT_ANALYSED",
        conflict_count: int = 0,
    ) -> WorkZoneFeature:
        return WorkZoneFeature(
            id=zone.id,
            geometry=NormalizedMultiPolygonGeoJson.model_validate(geojson_dict),
            properties=WorkZoneProperties(
                id=zone.id,
                project_id=zone.project_id,
                name=zone.name,
                status=cls._coerce_status(zone.status),
                suspension_reason=zone.suspension_reason,
                conflict_status=conflict_status,
                conflict_count=conflict_count,
                created_by=zone.created_by,
                created_at=zone.created_at,
                updated_at=zone.updated_at,
            ),
        )

    def _compute_zone_conflict_statuses(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        zone_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, tuple[ZoneConflictStatus, int]]:
        """Derive authoritative zone-level conflict status from existing 3D conflict rules.

        - Zones with active conflicting CONFIRMED reservation pairs or conflict-blocked
          REQUESTED work packages against live CONFIRMED reservations => CONFLICT_DETECTED.
        - Zones with at least one CONFIRMED reservation or evaluated REQUESTED package
          and zero 3D conflicts => NO_DETECTED_CONFLICT.
        - Zones with neither active reservations nor evaluated requests => NOT_ANALYSED.
        """
        if not zone_ids:
            return {}

        confirmed_zone_ids = self._reservation_repo.list_zone_ids_with_confirmed_reservations(
            session,
            project_id=project_id,
        )
        requested_zone_ids = self._work_package_repo.list_requested_zone_ids_for_project(
            session,
            project_id=project_id,
        )

        conflict_events_by_zone: dict[uuid.UUID, set[str]] = defaultdict(set)
        compatibility_cache: dict[tuple[uuid.UUID, uuid.UUID], bool] = {}

        def _is_compatible(act_a: uuid.UUID, act_b: uuid.UUID) -> bool:
            key = canonicalize_activity_pair(act_a, act_b)
            if key not in compatibility_cache:
                resolution = self._compatibility_service.resolve_compatibility(
                    session,
                    project_id=project_id,
                    activity_a_id=act_a,
                    activity_b_id=act_b,
                    require_active_existing=False,
                    require_active_requested=False,
                )
                compatibility_cache[key] = resolution.status == "COMPATIBLE"
            return compatibility_cache[key]

        overlap_pairs = self._reservation_repo.list_confirmed_overlap_activity_pairs_for_project(
            session,
            project_id=project_id,
        )
        for res_a_id, zone_a_id, act_a_id, res_b_id, zone_b_id, act_b_id in overlap_pairs:
            if not _is_compatible(act_a_id, act_b_id):
                pair_token = f"res:{res_a_id}:{res_b_id}"
                conflict_events_by_zone[zone_a_id].add(pair_token)
                conflict_events_by_zone[zone_b_id].add(pair_token)

        requested_overlaps = self._reservation_repo.list_requested_overlap_pairs_for_project(
            session,
            project_id=project_id,
        )
        for wp_id, wp_zone_id, wp_act_id, res_id, res_zone_id, res_act_id in requested_overlaps:
            if not _is_compatible(wp_act_id, res_act_id):
                token = f"req:{wp_id}:{res_id}"
                conflict_events_by_zone[wp_zone_id].add(token)
                conflict_events_by_zone[res_zone_id].add(token)

        statuses: dict[uuid.UUID, tuple[ZoneConflictStatus, int]] = {}
        for zone_id in zone_ids:
            count = len(conflict_events_by_zone.get(zone_id, ()))
            if count > 0:
                statuses[zone_id] = ("CONFLICT_DETECTED", count)
            elif zone_id in confirmed_zone_ids or zone_id in requested_zone_ids:
                statuses[zone_id] = ("NO_DETECTED_CONFLICT", 0)
            else:
                statuses[zone_id] = ("NOT_ANALYSED", 0)
        return statuses

    def _require_writable_project(self, session: Session, project_id: uuid.UUID) -> Project:
        project = self._project_repo.get_by_id(session, project_id)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; work zones cannot be modified.",
                status_code=status.HTTP_409_CONFLICT,
            )
        return project

    def _validate_geometry(
        self,
        session: Session,
        geometry_input: GeoJsonPolygonGeometry,
    ) -> ValidatedPostgisGeometry:
        try:
            return self._zone_repo.validate_and_normalize_geometry(
                session,
                geojson_dict=geometry_input.model_dump(),
            )
        except GeometryValidationError as exc:
            raise AppError(
                code="INVALID_GEOMETRY",
                message=str(exc),
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            ) from exc

    def list_work_zones(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        status_filter: WorkZoneStatus | None = None,
        raw_bbox: str | None = None,
    ) -> WorkZoneFeatureCollection:
        bbox: tuple[float, float, float, float] | None = None
        if raw_bbox is not None and raw_bbox.strip():
            try:
                bbox = parse_bbox_query(raw_bbox)
            except ValueError as exc:
                raise AppError(
                    code="INVALID_BBOX",
                    message=str(exc),
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                ) from exc

        rows = self._zone_repo.list_for_project(
            session,
            project_id=auth.project_id,
            status_filter=status_filter,
            bbox=bbox,
        )
        conflict_map = self._compute_zone_conflict_statuses(
            session,
            project_id=auth.project_id,
            zone_ids=[zone.id for zone, _ in rows],
        )
        return WorkZoneFeatureCollection(
            features=[
                self.to_feature(
                    zone,
                    geo,
                    conflict_status=conflict_map.get(zone.id, ("NOT_ANALYSED", 0))[0],
                    conflict_count=conflict_map.get(zone.id, ("NOT_ANALYSED", 0))[1],
                )
                for zone, geo in rows
            ]
        )

    def get_work_zone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        zone_id: uuid.UUID,
    ) -> WorkZoneFeature:
        row = self._zone_repo.get_by_id_in_project(
            session,
            zone_id=zone_id,
            project_id=auth.project_id,
        )
        if row is None:
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Work zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        zone, geo = row
        conflict_map = self._compute_zone_conflict_statuses(
            session,
            project_id=auth.project_id,
            zone_ids=[zone.id],
        )
        conflict_status, conflict_count = conflict_map.get(zone.id, ("NOT_ANALYSED", 0))
        return self.to_feature(
            zone,
            geo,
            conflict_status=conflict_status,
            conflict_count=conflict_count,
        )

    def create_work_zone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        payload: WorkZoneCreateRequest,
        request_id: str | None = None,
    ) -> WorkZoneFeature:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)
        validated = self._validate_geometry(session, payload.geometry)

        zone = self._zone_repo.create(
            session,
            project_id=auth.project_id,
            name=payload.name,
            geometry=validated.wkb_element,
            created_by=auth.user_id,
        )

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_ZONE_CREATED",
            entity_type="work_zone",
            entity_id=str(zone.id),
            request_id=request_id,
            details={
                "name": zone.name,
                "status": "DRAFT",
                "srid": 4326,
                "geometry_type": "MULTIPOLYGON",
                "geometry_sha256": self._geometry_sha256(validated.normalized_geojson),
            },
        )
        session.commit()
        reloaded = self._zone_repo.get_by_id_in_project(
            session, zone_id=zone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        return self.to_feature(reloaded[0], reloaded[1])

    def update_work_zone(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        zone_id: uuid.UUID,
        payload: WorkZoneUpdateRequest,
        request_id: str | None = None,
    ) -> WorkZoneFeature:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        existing = self._zone_repo.get_by_id_in_project(
            session,
            zone_id=zone_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if existing is None:
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Work zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        zone, current_geojson = existing
        if zone.status != "DRAFT":
            raise AppError(
                code="WORK_ZONE_NOT_EDITABLE",
                message=(
                    f"Work zone is in '{zone.status}' state; only DRAFT work zones "
                    "can have metadata or geometry modified."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        before_details: dict[str, Any] = {
            "name": zone.name,
            "geometry_sha256": self._geometry_sha256(current_geojson),
        }
        updated_fields: list[str] = []

        if "name" in payload.model_fields_set and payload.name is not None:
            zone.name = payload.name
            updated_fields.append("name")

        after_geojson = current_geojson
        if "geometry" in payload.model_fields_set:
            if payload.geometry is None:
                raise AppError(
                    code="INVALID_GEOMETRY",
                    message="Work-zone geometry cannot be set to null.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            validated = self._validate_geometry(session, payload.geometry)
            zone.geometry = validated.wkb_element
            after_geojson = validated.normalized_geojson
            updated_fields.append("geometry")

        zone.updated_at = utc_now()
        session.flush()

        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action="WORK_ZONE_UPDATED",
            entity_type="work_zone",
            entity_id=str(zone.id),
            request_id=request_id,
            details={
                "updated_fields": updated_fields,
                "before": before_details,
                "after": {
                    "name": zone.name,
                    "geometry_sha256": self._geometry_sha256(after_geojson),
                },
            },
        )
        session.commit()
        reloaded = self._zone_repo.get_by_id_in_project(
            session, zone_id=zone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        return self.to_feature(reloaded[0], reloaded[1])

    def transition_work_zone_status(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        zone_id: uuid.UUID,
        payload: WorkZoneStatusTransitionRequest,
        request_id: str | None = None,
    ) -> WorkZoneFeature:
        acquire_project_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_WORK_ZONE,
            project_id=auth.project_id,
        )
        session.expire_all()

        self._require_writable_project(session, auth.project_id)

        existing = self._zone_repo.get_by_id_in_project(
            session,
            zone_id=zone_id,
            project_id=auth.project_id,
            for_update=True,
        )
        if existing is None:
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Work zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        zone, current_geojson = existing
        current_status = zone.status
        target_status = payload.status

        allowed_targets = ALLOWED_WORK_ZONE_TRANSITIONS.get(current_status, frozenset())
        if target_status not in allowed_targets:
            raise AppError(
                code="INVALID_WORK_ZONE_TRANSITION",
                message=(
                    f"Cannot transition work zone from '{current_status}' "
                    f"to '{target_status}'."
                ),
                status_code=status.HTTP_409_CONFLICT,
            )

        if target_status == "ARCHIVED":
            wp_count, res_count = self._zone_repo.count_blocking_work_for_archive(
                session, zone_id=zone.id
            )
            if wp_count > 0 or res_count > 0:
                raise AppError(
                    code="WORK_ZONE_HAS_ACTIVE_WORK",
                    message=(
                        "Cannot archive work zone while in-progress work packages or "
                        "confirmed reservations remain open."
                    ),
                    status_code=status.HTTP_409_CONFLICT,
                )

        previous_reason = zone.suspension_reason
        zone.status = target_status
        if target_status == "SUSPENDED":
            zone.suspension_reason = payload.suspension_reason
        elif target_status == "ACTIVE":
            zone.suspension_reason = None
        zone.updated_at = utc_now()
        session.flush()

        audit_action = STATUS_AUDIT_ACTION[target_status]
        self._audit_repo.create_event(
            session,
            project_id=auth.project_id,
            actor_user_id=auth.user_id,
            actor_role_code=auth.role_code.value,
            action=audit_action,
            entity_type="work_zone",
            entity_id=str(zone.id),
            request_id=request_id,
            details={
                "name": zone.name,
                "before": {
                    "status": current_status,
                    "suspension_reason": previous_reason,
                },
                "after": {
                    "status": target_status,
                    "suspension_reason": zone.suspension_reason,
                },
                "geometry_sha256": self._geometry_sha256(current_geojson),
            },
        )
        session.commit()
        reloaded = self._zone_repo.get_by_id_in_project(
            session, zone_id=zone.id, project_id=auth.project_id
        )
        assert reloaded is not None
        conflict_map = self._compute_zone_conflict_statuses(
            session,
            project_id=auth.project_id,
            zone_ids=[zone.id],
        )
        conflict_status, conflict_count = conflict_map.get(zone.id, ("NOT_ANALYSED", 0))
        return self.to_feature(
            reloaded[0],
            reloaded[1],
            conflict_status=conflict_status,
            conflict_count=conflict_count,
        )

    @staticmethod
    def _coerce_spatial_relationship(raw: str) -> SpatialRelationship:
        if raw in {
            "EQUALS",
            "CONTAINS",
            "WITHIN",
            "PARTIAL_OVERLAP",
            "TOUCHES",
            "DISJOINT",
        }:
            return raw  # type: ignore[return-value]
        return "DISJOINT"

    @staticmethod
    def _coerce_proximity_relationship(raw: str) -> ProximityRelationship:
        if raw in {"INTERSECTING", "TOUCHING", "WITHIN_DISTANCE"}:
            return raw  # type: ignore[return-value]
        return "WITHIN_DISTANCE"

    def analyze_spatial_relationships(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        zone_id: uuid.UUID,
        payload: SpatialAnalysisRequest,
    ) -> SpatialAnalysisResponse:
        """Execute GIS-03 PostGIS relationship, shared area, and overlap analysis."""
        selected = self._zone_repo.get_zone_spatial_summary(
            session,
            project_id=auth.project_id,
            zone_id=zone_id,
        )
        if selected is None:
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Work zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        warnings: list[str] = []
        if not selected["is_valid"]:
            warnings.append(
                f"Selected zone '{selected['name']}' has PostGIS validity warning: "
                f"{selected['valid_reason'] or 'invalid topology'}."
            )

        rows, raw_counts, total_compared = self._zone_repo.analyze_spatial_relationships(
            session,
            project_id=auth.project_id,
            zone_id=zone_id,
            include_disjoint=payload.include_disjoint,
            limit=payload.limit,
        )

        selected_area_m2 = float(selected["area_m2"])
        selected_summary = SpatialAnalysisZoneSummary(
            id=selected["id"],
            name=selected["name"],
            status=self._coerce_status(selected["status"]),
            area_m2=round(selected_area_m2, 2),
            area_ha=round(selected_area_m2 / 10_000.0, 4),
            geometry=NormalizedMultiPolygonGeoJson.model_validate(selected["geometry"]),
        )

        results: list[SpatialAnalysisComparisonResult] = []
        for row in rows:
            if not row["is_valid"]:
                warnings.append(
                    f"Comparison zone '{row['zone_name']}' has PostGIS validity warning: "
                    f"{row['valid_reason'] or 'invalid topology'}."
                )
            comp_area_m2 = float(row["comparison_area_m2"])
            shared_area_m2 = float(row["shared_area_m2"])
            pct_selected = (
                min(100.0, (shared_area_m2 / selected_area_m2) * 100.0)
                if selected_area_m2 > 0.0
                else 0.0
            )
            pct_comparison = (
                min(100.0, (shared_area_m2 / comp_area_m2) * 100.0)
                if comp_area_m2 > 0.0
                else 0.0
            )
            results.append(
                SpatialAnalysisComparisonResult(
                    zone_id=row["zone_id"],
                    zone_name=row["zone_name"],
                    zone_status=self._coerce_status(row["zone_status"]),
                    relationship=self._coerce_spatial_relationship(row["relationship"]),
                    area_m2=round(comp_area_m2, 2),
                    area_ha=round(comp_area_m2 / 10_000.0, 4),
                    shared_area_m2=round(shared_area_m2, 2),
                    shared_area_ha=round(shared_area_m2 / 10_000.0, 4),
                    overlap_pct_selected=round(pct_selected, 2),
                    overlap_pct_comparison=round(pct_comparison, 2),
                    geometry=NormalizedMultiPolygonGeoJson.model_validate(row["geometry"]),
                    intersection_geojson=row["intersection_geojson"],
                    shared_polygon_geojson=row["shared_polygon_geojson"],
                    shared_boundary_geojson=row["shared_boundary_geojson"],
                    touch_points_geojson=row["touch_points_geojson"],
                )
            )

        relationship_counts: dict[SpatialRelationship, int] = {
            "EQUALS": raw_counts.get("EQUALS", 0),
            "CONTAINS": raw_counts.get("CONTAINS", 0),
            "WITHIN": raw_counts.get("WITHIN", 0),
            "PARTIAL_OVERLAP": raw_counts.get("PARTIAL_OVERLAP", 0),
            "TOUCHES": raw_counts.get("TOUCHES", 0),
            "DISJOINT": raw_counts.get("DISJOINT", 0),
        }

        if total_compared > len(results):
            warnings.append(
                f"Showing {len(results)} of {total_compared} matching comparison zones "
                f"(limit={payload.limit})."
            )

        return SpatialAnalysisResponse(
            selected_zone=selected_summary,
            total_compared=total_compared,
            returned_count=len(results),
            relationship_counts=relationship_counts,
            warnings=warnings,
            advisory_note=GIS_ADVISORY_NOTE,
            results=results,
        )

    def analyze_proximity(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        zone_id: uuid.UUID,
        payload: ProximityAnalysisRequest,
    ) -> ProximityAnalysisResponse:
        """Execute GIS-04 PostGIS proximity, boundary distance, and temporary buffer analysis."""
        selected = self._zone_repo.get_zone_spatial_summary(
            session,
            project_id=auth.project_id,
            zone_id=zone_id,
        )
        if selected is None:
            raise AppError(
                code="WORK_ZONE_NOT_FOUND",
                message="Work zone was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if payload.comparison_zone_id is not None:
            if payload.comparison_zone_id == zone_id:
                raise AppError(
                    code="INVALID_COMPARISON_ZONE",
                    message="Comparison work zone must differ from the selected work zone.",
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                )
            comparison = self._zone_repo.get_zone_spatial_summary(
                session,
                project_id=auth.project_id,
                zone_id=payload.comparison_zone_id,
            )
            if comparison is None:
                raise AppError(
                    code="WORK_ZONE_NOT_FOUND",
                    message="Comparison work zone was not found in this project.",
                    status_code=status.HTTP_404_NOT_FOUND,
                )

        warnings: list[str] = []
        if not selected["is_valid"]:
            warnings.append(
                f"Selected zone '{selected['name']}' has PostGIS validity warning: "
                f"{selected['valid_reason'] or 'invalid topology'}."
            )

        selected_area_m2 = float(selected["area_m2"])
        selected_summary = SpatialAnalysisZoneSummary(
            id=selected["id"],
            name=selected["name"],
            status=self._coerce_status(selected["status"]),
            area_m2=round(selected_area_m2, 2),
            area_ha=round(selected_area_m2 / 10_000.0, 4),
            geometry=NormalizedMultiPolygonGeoJson.model_validate(selected["geometry"]),
        )

        rows, total_matching = self._zone_repo.analyze_proximity(
            session,
            project_id=auth.project_id,
            zone_id=zone_id,
            radius_m=payload.radius_m,
            limit=payload.limit,
            comparison_zone_id=payload.comparison_zone_id,
        )

        results: list[ProximityComparisonResult] = []
        for row in rows:
            if not row["is_valid"]:
                warnings.append(
                    f"Comparison zone '{row['zone_name']}' has PostGIS validity warning: "
                    f"{row['valid_reason'] or 'invalid topology'}."
                )
            rel = self._coerce_proximity_relationship(row["relationship"])
            dist_m = (
                0.0
                if rel in {"INTERSECTING", "TOUCHING"}
                else round(float(row["distance_m"]), 2)
            )
            results.append(
                ProximityComparisonResult(
                    zone_id=row["zone_id"],
                    zone_name=row["zone_name"],
                    zone_status=self._coerce_status(row["zone_status"]),
                    relationship=rel,
                    distance_m=dist_m,
                    distance_km=round(dist_m / 1000.0, 4),
                    geometry=NormalizedMultiPolygonGeoJson.model_validate(row["geometry"]),
                    shortest_line_geojson=row["shortest_line_geojson"],
                )
            )

        buffer_payload: ProximityBufferGeometry | None = None
        if payload.include_buffer:
            raw_buffer = self._zone_repo.generate_temporary_buffer(
                session,
                project_id=auth.project_id,
                zone_id=zone_id,
                radius_m=payload.radius_m,
            )
            if raw_buffer is not None:
                if not raw_buffer["is_valid"]:
                    warnings.append(
                        f"Generated buffer reported a PostGIS validity note: "
                        f"{raw_buffer['valid_reason'] or 'topology check'}."
                    )
                buf_area_m2 = float(raw_buffer["area_m2"])
                buffer_payload = ProximityBufferGeometry(
                    radius_m=round(payload.radius_m, 2),
                    radius_km=round(payload.radius_m / 1000.0, 4),
                    area_m2=round(buf_area_m2, 2),
                    area_ha=round(buf_area_m2 / 10_000.0, 4),
                    geometry=NormalizedMultiPolygonGeoJson.model_validate(raw_buffer["geometry"]),
                    persisted=False,
                )

        if total_matching > len(results):
            warnings.append(
                f"Showing {len(results)} of {total_matching} matching nearby zones "
                f"(limit={payload.limit})."
            )

        return ProximityAnalysisResponse(
            selected_zone=selected_summary,
            radius_m=round(payload.radius_m, 2),
            radius_km=round(payload.radius_m / 1000.0, 4),
            total_matching=total_matching,
            returned_count=len(results),
            buffer=buffer_payload,
            warnings=warnings,
            advisory_note=GIS_ADVISORY_NOTE,
            results=results,
        )
