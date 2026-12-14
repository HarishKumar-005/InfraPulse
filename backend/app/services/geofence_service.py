"""Advisory PostGIS geofence verification service for InfraPulse evidence photos."""
from __future__ import annotations

import logging
import math
import uuid
from typing import Any, cast

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.v1.error_handlers import AppError
from app.core.config import Settings
from app.core.permissions import ProjectAuthContext
from app.db.base import utc_now
from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.work_package import WorkPackage
from app.repositories.audit_repository import AuditRepository
from app.repositories.geofence_repository import GeofenceRepository, WorkZoneGeometryContext
from app.repositories.project_repository import ProjectRepository
from app.schemas.evidence import (
    EvidenceGeofenceCheckRead,
    EvidenceGeofenceEvaluationResponse,
    GeofenceStatus,
    GeofenceTriggerSource,
    LocationProvenance,
)
from app.services.authorization_service import AuthorizationService
from app.services.zone_resolver_service import coerce_zone_mode

logger = logging.getLogger(__name__)


class GeofenceService:
    """Evaluates Geo-02 evidence location readings against assigned WorkZone MultiPolygons.

    Advisory quality-control aid only:
    - Never trusts client-supplied work-zone IDs.
    - Never logs raw coordinates.
    - Never auto-accepts or auto-rejects inspections.
    """

    def __init__(
        self,
        *,
        geofence_repo: GeofenceRepository | None = None,
        project_repo: ProjectRepository | None = None,
        audit_repo: AuditRepository | None = None,
        authz_service: AuthorizationService | None = None,
    ) -> None:
        self._geofence_repo = geofence_repo or GeofenceRepository()
        self._project_repo = project_repo or ProjectRepository()
        self._audit_repo = audit_repo or AuditRepository()
        self._authz_service = authz_service or AuthorizationService()

    @classmethod
    def to_geofence_dto(
        cls,
        check: EvidenceGeofenceCheck | None,
        *,
        current_zone_context: WorkZoneGeometryContext | None = None,
    ) -> EvidenceGeofenceCheckRead | None:
        if check is None:
            return None

        is_stale = False
        stale_reason: str | None = None
        check_zone_id = check.effective_zone_id
        check_zone_mode = coerce_zone_mode(check.assigned_zone_mode)
        if current_zone_context is not None:
            if (
                check_zone_id != current_zone_context.work_zone_id
                or check_zone_mode != current_zone_context.zone_mode
            ):
                is_stale = True
                stale_reason = (
                    "Assigned work zone has changed since this geofence check ran; "
                    "historical result is preserved. Re-evaluate to check the current zone."
                )
            elif (
                check.geofence_status
                in {"WITHIN_ZONE", "OUTSIDE_ZONE", "BOUNDARY_UNCERTAIN", "LOW_ACCURACY"}
                and check.zone_geometry_sha256 is not None
                and current_zone_context.geometry_sha256 != check.zone_geometry_sha256
            ):
                is_stale = True
                stale_reason = (
                    "Assigned work-zone geometry has changed since this geofence check ran; "
                    "historical result is preserved. Re-evaluate to check the current boundary."
                )
            elif (
                check.geofence_status == "ZONE_UNAVAILABLE"
                and current_zone_context.is_usable_polygon
            ):
                is_stale = True
                stale_reason = (
                    "Assigned work-zone geometry is now valid and available; "
                    "re-evaluate to verify against the current boundary."
                )

        zone_name = (
            current_zone_context.zone_name
            if (
                current_zone_context is not None
                and check_zone_id == current_zone_context.work_zone_id
                and check_zone_mode == current_zone_context.zone_mode
            )
            else check.effective_zone_name
        )
        return EvidenceGeofenceCheckRead(
            id=check.id,
            evidence_id=check.evidence_id,
            assigned_zone_mode=check_zone_mode,
            work_zone_id=check_zone_id,
            work_zone_name=zone_name,
            evaluation_sequence=check.evaluation_sequence,
            geofence_status=cast(GeofenceStatus, check.geofence_status),
            location_provenance=(
                cast(LocationProvenance, check.location_provenance)
                if check.location_provenance is not None
                else None
            ),
            reported_accuracy_m=check.reported_accuracy_m,
            max_accuracy_threshold_m=check.max_accuracy_threshold_m,
            distance_to_boundary_m=check.distance_to_boundary_m,
            is_point_within_geometry=check.is_point_within_geometry,
            zone_geometry_sha256=check.zone_geometry_sha256,
            trigger_source=cast(GeofenceTriggerSource, check.trigger_source),
            evaluated_by_user_id=check.evaluated_by_user_id,
            evaluated_at=check.evaluated_at,
            reason=check.reason,
            is_advisory=True,
            is_stale=is_stale,
            stale_reason=stale_reason,
        )

    @staticmethod
    def _is_valid_wgs84_coords(lat: float | None, lon: float | None) -> bool:
        if lat is None or lon is None:
            return False
        if not (math.isfinite(lat) and math.isfinite(lon)):
            return False
        return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0

    @staticmethod
    def _is_valid_accuracy(acc: float | None) -> bool:
        if acc is None:
            return False
        return math.isfinite(acc) and 0.0 < acc <= 100_000.0

    def _compute_classification(
        self,
        session: Session,
        *,
        evidence: Evidence,
        wp: WorkPackage,
        max_accuracy_threshold_m: float,
    ) -> tuple[
        GeofenceStatus,
        uuid.UUID | None,
        str | None,
        float | None,
        float | None,
        bool | None,
        str | None,
        Any,
        str,
    ]:
        """Classify location metadata against the package's originally assigned PostGIS zone."""
        loc = evidence.location
        zone_mode = coerce_zone_mode(wp.assigned_zone_mode)
        effective_zone_id = wp.effective_zone_id
        zone_ctx = self._geofence_repo.get_zone_geometry_context(
            session,
            work_zone_id=effective_zone_id,
            project_id=wp.project_id,
            zone_mode=zone_mode,
        )
        zone_id = zone_ctx.work_zone_id if zone_ctx is not None else None
        zone_updated = zone_ctx.zone_updated_at if zone_ctx is not None else None

        if loc is None:
            return (
                "NOT_CHECKED",
                zone_id,
                None,
                None,
                None,
                None,
                None,
                zone_updated,
                "No device location metadata was provided for this photograph (legacy upload).",
            )

        provenance = loc.location_provenance
        if loc.location_status in {"INVALID", "STALE"}:
            return (
                "INVALID_LOCATION",
                zone_id,
                provenance,
                None,
                None,
                None,
                None,
                zone_updated,
                (
                    f"Device location reading was marked '{loc.location_status}' "
                    "and cannot be verified."
                ),
            )

        if provenance == "NONE" or (loc.latitude is None and loc.longitude is None):
            if provenance in {"CAPTURE_TIME_DEVICE_FIX", "SUBMISSION_TIME_DEVICE_FIX"}:
                return (
                    "INVALID_LOCATION",
                    zone_id,
                    provenance,
                    None,
                    None,
                    None,
                    None,
                    zone_updated,
                    "Location metadata claimed a device fix without usable coordinates.",
                )
            return (
                "NOT_CHECKED",
                zone_id,
                provenance,
                None,
                None,
                None,
                None,
                zone_updated,
                f"No usable GPS fix was recorded ({loc.location_status}); geofence check skipped.",
            )

        if not self._is_valid_wgs84_coords(loc.latitude, loc.longitude):
            return (
                "INVALID_LOCATION",
                zone_id,
                provenance,
                None,
                None,
                None,
                None,
                zone_updated,
                "Stored location coordinates are non-finite or outside WGS84 bounds.",
            )

        if not self._is_valid_accuracy(loc.accuracy_m):
            return (
                "INVALID_LOCATION",
                zone_id,
                provenance,
                None,
                None,
                None,
                None,
                zone_updated,
                "Reported GPS accuracy is missing, non-positive, or out of valid range.",
            )

        assert loc.latitude is not None
        assert loc.longitude is not None
        assert loc.accuracy_m is not None
        accuracy_m = float(loc.accuracy_m)

        if zone_ctx is None or not zone_ctx.is_usable_polygon:
            return (
                "ZONE_UNAVAILABLE",
                zone_id,
                provenance,
                accuracy_m,
                None,
                None,
                None,
                zone_updated,
                (
                    "Assigned work-zone geometry is missing or invalid in PostGIS "
                    "and cannot be evaluated."
                ),
            )

        measurement = self._geofence_repo.measure_point_against_work_zone(
            session,
            work_zone_id=effective_zone_id,
            project_id=wp.project_id,
            longitude=float(loc.longitude),
            latitude=float(loc.latitude),
            zone_mode=zone_mode,
        )
        if measurement is None or not measurement.zone_context.is_usable_polygon:
            return (
                "ZONE_UNAVAILABLE",
                zone_id,
                provenance,
                accuracy_m,
                None,
                None,
                None,
                zone_updated,
                (
                    "Assigned work-zone geometry is missing or invalid in PostGIS "
                    "and cannot be evaluated."
                ),
            )

        raw_distance = measurement.distance_to_boundary_m
        is_covered = measurement.is_covered
        if raw_distance is None or is_covered is None:
            return (
                "ZONE_UNAVAILABLE",
                zone_id,
                provenance,
                accuracy_m,
                None,
                None,
                None,
                zone_updated,
                "Assigned work-zone geometry could not be evaluated spatially.",
            )

        distance_rounded = round(raw_distance, 3)
        m_ctx = measurement.zone_context
        provenance_note = (
            " (submission-time reading; original capture location not established)"
            if provenance == "SUBMISSION_TIME_DEVICE_FIX"
            else ""
        )

        if accuracy_m > max_accuracy_threshold_m:
            return (
                "LOW_ACCURACY",
                m_ctx.work_zone_id,
                provenance,
                accuracy_m,
                distance_rounded,
                is_covered,
                m_ctx.geometry_sha256,
                m_ctx.zone_updated_at,
                (
                    f"Reported GPS accuracy (±{accuracy_m:.1f} m) exceeds the "
                    f"{max_accuracy_threshold_m:.1f} m reliability threshold; measured distance "
                    f"to zone boundary is {distance_rounded:.2f} m{provenance_note}."
                ),
            )

        if is_covered:
            if raw_distance <= accuracy_m:
                return (
                    "BOUNDARY_UNCERTAIN",
                    m_ctx.work_zone_id,
                    provenance,
                    accuracy_m,
                    distance_rounded,
                    True,
                    m_ctx.geometry_sha256,
                    m_ctx.zone_updated_at,
                    (
                        f"Reported point lies inside '{m_ctx.zone_name}', but boundary distance "
                        f"({distance_rounded:.2f} m) is within reported GPS accuracy radius "
                        f"(±{accuracy_m:.1f} m){provenance_note}."
                    ),
                )
            return (
                "WITHIN_ZONE",
                m_ctx.work_zone_id,
                provenance,
                accuracy_m,
                distance_rounded,
                True,
                m_ctx.geometry_sha256,
                m_ctx.zone_updated_at,
                (
                    f"Reported point lies inside '{m_ctx.zone_name}' and clears the nearest "
                    f"boundary by {distance_rounded:.2f} m (exceeds GPS accuracy radius "
                    f"±{accuracy_m:.1f} m){provenance_note}."
                ),
            )

        if raw_distance <= accuracy_m:
            return (
                "BOUNDARY_UNCERTAIN",
                m_ctx.work_zone_id,
                provenance,
                accuracy_m,
                distance_rounded,
                False,
                m_ctx.geometry_sha256,
                m_ctx.zone_updated_at,
                (
                    f"Reported point lies outside '{m_ctx.zone_name}', but distance to the zone "
                    f"({distance_rounded:.2f} m) is within reported GPS accuracy radius "
                    f"(±{accuracy_m:.1f} m){provenance_note}."
                ),
            )
        return (
            "OUTSIDE_ZONE",
            m_ctx.work_zone_id,
            provenance,
            accuracy_m,
            distance_rounded,
            False,
            m_ctx.geometry_sha256,
            m_ctx.zone_updated_at,
            (
                f"Reported point lies {distance_rounded:.2f} m outside '{m_ctx.zone_name}' "
                f"(exceeds GPS accuracy radius ±{accuracy_m:.1f} m){provenance_note}."
            ),
        )

    def evaluate_for_evidence(
        self,
        session: Session,
        *,
        evidence: Evidence,
        wp: WorkPackage,
        auth: ProjectAuthContext,
        settings: Settings,
        trigger_source: GeofenceTriggerSource,
        request_id: str | None = None,
    ) -> EvidenceGeofenceCheck | None:
        """Execute PostGIS geofence evaluation and append result + safe audit event.

        Never allows an evaluation failure to corrupt an already-committed Evidence upload.
        """
        max_acc = float(settings.GEOFENCE_MAX_ACCURACY_M)
        now = utc_now()
        zone_mode = coerce_zone_mode(wp.assigned_zone_mode)
        effective_wp_zone_id = wp.effective_zone_id
        try:
            (
                gf_status,
                zone_id,
                provenance,
                accuracy_m,
                distance_m,
                is_within,
                zone_sha,
                zone_updated,
                reason,
            ) = self._compute_classification(
                session,
                evidence=evidence,
                wp=wp,
                max_accuracy_threshold_m=max_acc,
            )
            seq = self._geofence_repo.get_next_sequence(session, evidence_id=evidence.id)
            check = self._geofence_repo.create_check(
                session,
                evidence_id=evidence.id,
                assigned_zone_mode=zone_mode,
                work_zone_id=zone_id if zone_mode == "DYNAMIC" else None,
                static_zone_id=zone_id if zone_mode == "STATIC" else None,
                evaluation_sequence=seq,
                geofence_status=gf_status,
                location_provenance=provenance,
                reported_accuracy_m=accuracy_m,
                max_accuracy_threshold_m=max_acc,
                distance_to_boundary_m=distance_m,
                is_point_within_geometry=is_within,
                zone_geometry_sha256=zone_sha,
                zone_updated_at_evaluated=zone_updated,
                trigger_source=trigger_source,
                evaluated_by_user_id=auth.user_id,
                evaluated_at=now,
                reason=reason,
            )
            self._audit_repo.create_event(
                session,
                project_id=wp.project_id,
                actor_user_id=auth.user_id,
                actor_role_code=auth.role_code.value,
                action="EVIDENCE_GEOFENCE_EVALUATED",
                entity_type="evidence",
                entity_id=str(evidence.id),
                request_id=request_id,
                details={
                    "geofence_check_id": str(check.id),
                    "evidence_id": str(evidence.id),
                    "work_package_id": str(wp.id),
                    "assigned_zone_mode": zone_mode,
                    "work_zone_id": str(zone_id) if zone_id is not None else None,
                    "evaluation_sequence": seq,
                    "geofence_status": gf_status,
                    "location_provenance": provenance,
                    "distance_to_boundary_m": distance_m,
                    "is_point_within_geometry": is_within,
                    "zone_geometry_sha256": zone_sha,
                    "trigger_source": trigger_source,
                    "is_advisory": True,
                },
            )
            session.commit()
            return check
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            logger.error(
                "PostGIS geofence evaluation failed for evidence_id=%s error_type=%s",
                evidence.id,
                type(exc).__name__,
            )
            try:
                seq = self._geofence_repo.get_next_sequence(session, evidence_id=evidence.id)
                fallback = self._geofence_repo.create_check(
                    session,
                    evidence_id=evidence.id,
                    assigned_zone_mode=zone_mode,
                    work_zone_id=effective_wp_zone_id if zone_mode == "DYNAMIC" else None,
                    static_zone_id=effective_wp_zone_id if zone_mode == "STATIC" else None,
                    evaluation_sequence=seq,
                    geofence_status="CHECK_FAILED",
                    location_provenance=(
                        evidence.location.location_provenance
                        if evidence.location is not None
                        else None
                    ),
                    reported_accuracy_m=None,
                    max_accuracy_threshold_m=max_acc,
                    distance_to_boundary_m=None,
                    is_point_within_geometry=None,
                    zone_geometry_sha256=None,
                    zone_updated_at_evaluated=None,
                    trigger_source=trigger_source,
                    evaluated_by_user_id=auth.user_id,
                    evaluated_at=utc_now(),
                    reason=(
                        "Unexpected PostGIS evaluation error; upload remains preserved. "
                        "Retry geofence evaluation."
                    ),
                )
                self._audit_repo.create_event(
                    session,
                    project_id=wp.project_id,
                    actor_user_id=auth.user_id,
                    actor_role_code=auth.role_code.value,
                    action="EVIDENCE_GEOFENCE_EVALUATION_FAILED",
                    entity_type="evidence",
                    entity_id=str(evidence.id),
                    request_id=request_id,
                    details={
                        "geofence_check_id": str(fallback.id),
                        "evidence_id": str(evidence.id),
                        "work_package_id": str(wp.id),
                        "assigned_zone_mode": zone_mode,
                        "work_zone_id": str(effective_wp_zone_id),
                        "evaluation_sequence": seq,
                        "geofence_status": "CHECK_FAILED",
                        "trigger_source": trigger_source,
                        "error_type": type(exc).__name__,
                        "is_advisory": True,
                    },
                )
                session.commit()
                return fallback
            except Exception as fallback_exc:  # noqa: BLE001
                session.rollback()
                logger.error(
                    "Unable to persist CHECK_FAILED fallback for evidence_id=%s error_type=%s",
                    evidence.id,
                    type(fallback_exc).__name__,
                )
                return None

    def _load_authorized_evidence(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        for_update: bool = False,
    ) -> tuple[Evidence, WorkPackage]:
        stmt = (
            select(Evidence)
            .join(WorkPackage, Evidence.work_package_id == WorkPackage.id)
            .options(
                joinedload(Evidence.work_package),
                joinedload(Evidence.location),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.work_zone),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.static_zone),
            )
            .where(
                Evidence.id == evidence_id,
                WorkPackage.project_id == auth.project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=Evidence)
        ev = session.scalars(stmt).unique().first()
        if ev is None or ev.work_package is None:
            raise AppError(
                code="EVIDENCE_NOT_FOUND",
                message="Evidence record was not found in this project.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        wp = ev.work_package
        self._authz_service.enforce_contractor_scope(
            auth,
            resource_project_id=wp.project_id,
            resource_contractor_id=wp.contractor_id,
            resource_assigned_engineer_id=wp.assigned_engineer_id,
            require_engineer_assignment=True,
        )
        return ev, wp

    def get_geofence_history(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
    ) -> EvidenceGeofenceEvaluationResponse:
        ev, wp = self._load_authorized_evidence(session, auth=auth, evidence_id=evidence_id)
        zone_mode = coerce_zone_mode(wp.assigned_zone_mode)
        effective_zone_id = wp.effective_zone_id
        zone_ctx = self._geofence_repo.get_zone_geometry_context(
            session,
            work_zone_id=effective_zone_id,
            project_id=wp.project_id,
            zone_mode=zone_mode,
        )
        checks = self._geofence_repo.list_checks_for_evidence(session, evidence_id=ev.id)
        history_dtos = [
            dto
            for chk in checks
            if (dto := self.to_geofence_dto(chk, current_zone_context=zone_ctx)) is not None
        ]
        latest = history_dtos[-1] if history_dtos else None
        return EvidenceGeofenceEvaluationResponse(
            evidence_id=ev.id,
            work_package_id=wp.id,
            assigned_zone_mode=zone_mode,
            assigned_work_zone_id=effective_zone_id,
            assigned_work_zone_name=zone_ctx.zone_name if zone_ctx is not None else None,
            latest_check=latest,
            history=history_dtos,
        )

    def re_evaluate_evidence(
        self,
        session: Session,
        *,
        auth: ProjectAuthContext,
        evidence_id: uuid.UUID,
        settings: Settings,
        request_id: str | None = None,
    ) -> EvidenceGeofenceEvaluationResponse:
        project = self._project_repo.get_by_id(session, auth.project_id, for_share=True)
        if project is None:
            raise AppError(
                code="PROJECT_NOT_FOUND",
                message="Project was not found.",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        if project.status == "ARCHIVED":
            raise AppError(
                code="PROJECT_ARCHIVED",
                message="Archived projects are read-only; geofence re-evaluation is disabled.",
                status_code=status.HTTP_409_CONFLICT,
            )

        ev, wp = self._load_authorized_evidence(
            session,
            auth=auth,
            evidence_id=evidence_id,
            for_update=True,
        )
        self.evaluate_for_evidence(
            session,
            evidence=ev,
            wp=wp,
            auth=auth,
            settings=settings,
            trigger_source="RE_EVALUATION",
            request_id=request_id,
        )
        return self.get_geofence_history(session, auth=auth, evidence_id=ev.id)
