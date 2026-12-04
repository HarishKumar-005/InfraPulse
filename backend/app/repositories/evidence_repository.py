"""Persistence repository for EvidenceRequirement, EvidenceSubmission, and Evidence."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.evidence import Evidence
from app.models.evidence_requirement import EvidenceRequirement
from app.models.evidence_submission import EvidenceSubmission
from app.models.human_decision import HumanDecision
from app.models.work_package import WorkPackage


class EvidenceRepository:
    """Database persistence and project/activity-scoped queries for evidence records."""

    def list_active_requirements_for_activity(
        self,
        session: Session,
        *,
        activity_type_id: uuid.UUID,
    ) -> list[EvidenceRequirement]:
        stmt = (
            select(EvidenceRequirement)
            .where(
                EvidenceRequirement.activity_type_id == activity_type_id,
                EvidenceRequirement.is_active.is_(True),
            )
            .order_by(EvidenceRequirement.display_order.asc(), EvidenceRequirement.code.asc())
        )
        return list(session.scalars(stmt))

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

    def list_stored_evidence_for_submission(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        submission_id: uuid.UUID,
    ) -> list[Evidence]:
        stmt = (
            select(Evidence)
            .where(
                Evidence.work_package_id == work_package_id,
                Evidence.submission_id == submission_id,
                Evidence.status == "STORED",
            )
            .order_by(Evidence.uploaded_at.asc(), Evidence.id.asc())
        )
        return list(session.scalars(stmt))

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
