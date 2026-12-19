"""Persistence repository for EvidenceRequirement, EvidenceSubmission, and Evidence."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_location import EvidenceLocation
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.work_package import WorkPackage


class EvidenceRepository:
    """Database persistence and project/activity-scoped queries for evidence records."""

    def list_global_requirements_for_activity(
        self,
        session: Session,
        *,
        activity_type_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> list[EvidenceRequirement]:
        stmt = select(EvidenceRequirement).where(
            EvidenceRequirement.project_id.is_(None),
            EvidenceRequirement.activity_type_id == activity_type_id,
        )
        if not include_inactive:
            stmt = stmt.where(EvidenceRequirement.is_active.is_(True))
        stmt = stmt.order_by(
            EvidenceRequirement.display_order.asc(),
            EvidenceRequirement.code.asc(),
            EvidenceRequirement.id.asc(),
        )
        return list(session.scalars(stmt))

    def list_project_requirements_for_activity(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        activity_type_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> list[EvidenceRequirement]:
        stmt = select(EvidenceRequirement).where(
            EvidenceRequirement.project_id == project_id,
            EvidenceRequirement.activity_type_id == activity_type_id,
        )
        if not include_inactive:
            stmt = stmt.where(EvidenceRequirement.is_active.is_(True))
        stmt = stmt.order_by(
            EvidenceRequirement.display_order.asc(),
            EvidenceRequirement.code.asc(),
            EvidenceRequirement.id.asc(),
        )
        return list(session.scalars(stmt))

    def resolve_effective_requirements(
        self,
        session: Session,
        *,
        project_id: uuid.UUID | None,
        activity_type_id: uuid.UUID,
    ) -> list[tuple[EvidenceRequirement, bool]]:
        """Resolve effective active requirements: global baseline + project additions/overrides.

        Returns tuples of ``(requirement, overrides_global)`` ordered by display order & code.
        """
        global_rows = self.list_global_requirements_for_activity(
            session,
            activity_type_id=activity_type_id,
            include_inactive=False,
        )
        if project_id is None:
            return [(row, False) for row in global_rows]

        project_rows = self.list_project_requirements_for_activity(
            session,
            project_id=project_id,
            activity_type_id=activity_type_id,
            include_inactive=True,
        )
        project_by_code = {row.code: row for row in project_rows}
        global_codes = {row.code for row in global_rows}

        effective: list[tuple[EvidenceRequirement, bool]] = []
        for g_row in global_rows:
            override = project_by_code.get(g_row.code)
            if override is not None:
                if override.is_active:
                    effective.append((override, True))
            else:
                effective.append((g_row, False))

        for p_row in project_rows:
            if p_row.code not in global_codes and p_row.is_active:
                effective.append((p_row, False))

        effective.sort(key=lambda pair: (pair[0].display_order, pair[0].code, str(pair[0].id)))
        return effective

    def list_active_requirements_for_activity(
        self,
        session: Session,
        *,
        activity_type_id: uuid.UUID,
        project_id: uuid.UUID | None = None,
    ) -> list[EvidenceRequirement]:
        return [
            req
            for req, _ in self.resolve_effective_requirements(
                session,
                project_id=project_id,
                activity_type_id=activity_type_id,
            )
        ]

    def get_requirement_by_code_in_scope(
        self,
        session: Session,
        *,
        project_id: uuid.UUID | None,
        activity_type_id: uuid.UUID,
        code: str,
    ) -> EvidenceRequirement | None:
        stmt = select(EvidenceRequirement).where(
            EvidenceRequirement.activity_type_id == activity_type_id,
            EvidenceRequirement.code == code,
        )
        if project_id is None:
            stmt = stmt.where(EvidenceRequirement.project_id.is_(None))
        else:
            stmt = stmt.where(EvidenceRequirement.project_id == project_id)
        return session.scalar(stmt)

    def create_requirement(
        self,
        session: Session,
        *,
        project_id: uuid.UUID | None,
        activity_type_id: uuid.UUID,
        code: str,
        label: str,
        description: str | None,
        photo_guidance: str | None,
        is_required: bool,
        display_order: int,
        is_active: bool = True,
    ) -> EvidenceRequirement:
        req = EvidenceRequirement(
            project_id=project_id,
            activity_type_id=activity_type_id,
            code=code,
            label=label,
            description=description,
            photo_guidance=photo_guidance,
            is_required=is_required,
            display_order=display_order,
            is_active=is_active,
        )
        session.add(req)
        session.flush()
        return req

    def get_requirement_by_id(
        self,
        session: Session,
        *,
        requirement_id: uuid.UUID,
    ) -> EvidenceRequirement | None:
        return session.get(EvidenceRequirement, requirement_id)

    def get_draft_submission_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        for_update: bool = False,
    ) -> EvidenceSubmission | None:
        stmt = (
            select(EvidenceSubmission)
            .where(
                EvidenceSubmission.work_package_id == work_package_id,
                EvidenceSubmission.status == "DRAFT",
            )
            .order_by(EvidenceSubmission.submission_number.desc())
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update(of=EvidenceSubmission)
        return session.scalar(stmt)

    def get_latest_submission_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        statuses: tuple[str, ...],
        for_update: bool = False,
    ) -> EvidenceSubmission | None:
        stmt = (
            select(EvidenceSubmission)
            .where(
                EvidenceSubmission.work_package_id == work_package_id,
                EvidenceSubmission.status.in_(statuses),
            )
            .order_by(
                EvidenceSubmission.submission_number.desc(),
                EvidenceSubmission.submitted_at.desc(),
                EvidenceSubmission.id.desc(),
            )
            .limit(1)
        )
        if for_update:
            stmt = stmt.with_for_update(of=EvidenceSubmission)
        return session.scalar(stmt)

    def create_draft_submission(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        actor_user_id: uuid.UUID,
        now: datetime,
        supersedes_submission_id: uuid.UUID | None = None,
    ) -> EvidenceSubmission:
        max_num = session.scalar(
            select(func.coalesce(func.max(EvidenceSubmission.submission_number), 0)).where(
                EvidenceSubmission.work_package_id == work_package_id
            )
        )
        submission = EvidenceSubmission(
            work_package_id=work_package_id,
            supersedes_submission_id=supersedes_submission_id,
            submitted_by=actor_user_id,
            submission_number=int(max_num or 0) + 1,
            status="DRAFT",
            submitted_at=now,
        )
        session.add(submission)
        session.flush()
        return submission

    def get_submission_by_id(
        self,
        session: Session,
        *,
        submission_id: uuid.UUID,
        work_package_id: uuid.UUID,
        for_update: bool = False,
    ) -> EvidenceSubmission | None:
        stmt = select(EvidenceSubmission).where(
            EvidenceSubmission.id == submission_id,
            EvidenceSubmission.work_package_id == work_package_id,
        )
        if for_update:
            stmt = stmt.with_for_update(of=EvidenceSubmission)
        return session.scalar(stmt)

    def list_submissions_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> list[EvidenceSubmission]:
        stmt = (
            select(EvidenceSubmission)
            .options(
                joinedload(EvidenceSubmission.submitter),
                joinedload(EvidenceSubmission.evidence_items).joinedload(Evidence.requirement),
                joinedload(EvidenceSubmission.evidence_items).joinedload(Evidence.location),
                joinedload(EvidenceSubmission.evidence_items)
                .joinedload(Evidence.geofence_checks)
                .joinedload(EvidenceGeofenceCheck.work_zone),
                joinedload(EvidenceSubmission.evidence_items)
                .joinedload(Evidence.geofence_checks)
                .joinedload(EvidenceGeofenceCheck.static_zone),
                joinedload(EvidenceSubmission.human_decision).joinedload(HumanDecision.inspector),
            )
            .where(EvidenceSubmission.work_package_id == work_package_id)
            .order_by(EvidenceSubmission.submission_number.asc(), EvidenceSubmission.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def create_evidence(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        submission_id: uuid.UUID,
        work_package_id: uuid.UUID,
        requirement_id: uuid.UUID,
        object_key: str,
        original_filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        width: int,
        height: int,
        uploaded_by: uuid.UUID,
        uploaded_at: datetime,
    ) -> Evidence:
        evidence = Evidence(
            id=evidence_id,
            submission_id=submission_id,
            work_package_id=work_package_id,
            requirement_id=requirement_id,
            object_key=object_key,
            original_filename=original_filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            width=width,
            height=height,
            uploaded_by=uploaded_by,
            uploaded_at=uploaded_at,
            status="STORED",
        )
        session.add(evidence)
        session.flush()
        return evidence

    def create_evidence_location(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        latitude: float | None,
        longitude: float | None,
        accuracy_m: float | None,
        location_acquired_at: datetime | None,
        photo_captured_at: datetime | None,
        capture_method: str,
        location_provenance: str,
        location_status: str,
        timestamp_delta_ms: int | None,
        status_detail: str | None,
    ) -> EvidenceLocation:
        location_point = (
            func.ST_SetSRID(func.ST_MakePoint(longitude, latitude), 4326)
            if latitude is not None and longitude is not None
            else None
        )
        location = EvidenceLocation(
            evidence_id=evidence_id,
            location_point=location_point,
            latitude=latitude,
            longitude=longitude,
            accuracy_m=accuracy_m,
            location_acquired_at=location_acquired_at,
            photo_captured_at=photo_captured_at,
            capture_method=capture_method,
            location_provenance=location_provenance,
            location_status=location_status,
            timestamp_delta_ms=timestamp_delta_ms,
            status_detail=status_detail,
        )
        session.add(location)
        session.flush()
        return location

    def list_stored_evidence_for_submission(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        submission_id: uuid.UUID,
    ) -> list[Evidence]:
        stmt = (
            select(Evidence)
            .options(
                joinedload(Evidence.requirement),
                joinedload(Evidence.location),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.work_zone),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.static_zone),
            )
            .where(
                Evidence.work_package_id == work_package_id,
                Evidence.submission_id == submission_id,
                Evidence.status == "STORED",
            )
            .order_by(Evidence.uploaded_at.asc(), Evidence.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def list_stored_evidence_for_work_package_ai(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> list[Evidence]:
        """Load all STORED evidence in a project work package with activity/requirement metadata."""
        stmt = (
            select(Evidence)
            .join(WorkPackage, Evidence.work_package_id == WorkPackage.id)
            .options(
                joinedload(Evidence.work_package).joinedload(WorkPackage.activity_type),
                joinedload(Evidence.requirement),
                joinedload(Evidence.submission),
            )
            .where(
                Evidence.work_package_id == work_package_id,
                WorkPackage.project_id == project_id,
                Evidence.status == "STORED",
            )
            .order_by(Evidence.uploaded_at.asc(), Evidence.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def get_evidence_in_project(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> Evidence | None:
        stmt = (
            select(Evidence)
            .join(WorkPackage, Evidence.work_package_id == WorkPackage.id)
            .options(joinedload(Evidence.work_package))
            .where(
                Evidence.id == evidence_id,
                WorkPackage.project_id == project_id,
            )
        )
        return session.scalar(stmt)

    def get_evidence_for_ai_preparation(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> Evidence | None:
        """Load project-scoped Evidence with activity and requirement metadata for AI prep."""
        stmt = (
            select(Evidence)
            .join(WorkPackage, Evidence.work_package_id == WorkPackage.id)
            .options(
                joinedload(Evidence.work_package).joinedload(WorkPackage.activity_type),
                joinedload(Evidence.requirement),
                joinedload(Evidence.submission),
            )
            .where(
                Evidence.id == evidence_id,
                WorkPackage.project_id == project_id,
            )
        )
        return session.scalar(stmt)

    def get_evidence_with_telemetry(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
    ) -> Evidence | None:
        stmt = (
            select(Evidence)
            .options(
                joinedload(Evidence.location),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.work_zone),
                joinedload(Evidence.geofence_checks).joinedload(EvidenceGeofenceCheck.static_zone),
            )
            .where(Evidence.id == evidence_id)
        )
        return session.scalars(stmt).unique().first()
