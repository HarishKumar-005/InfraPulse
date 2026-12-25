"""Persistence repository for PaymentMilestone domain tables (zero AI queries)."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.evidence import Evidence
from app.models.evidence_geofence_check import EvidenceGeofenceCheck
from app.models.evidence_submission import EvidenceSubmission
from app.models.payment_authorization_event import PaymentAuthorizationEvent
from app.models.payment_milestone import PaymentMilestone
from app.models.payment_milestone_work_package import PaymentMilestoneWorkPackage
from app.models.work_package import WorkPackage


class PaymentMilestoneRepository:
    """Database persistence and project-scoped lookups for Payment Phase 1 tables."""

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> PaymentMilestone | None:
        stmt = (
            select(PaymentMilestone)
            .options(joinedload(PaymentMilestone.contractor))
            .where(
                PaymentMilestone.id == milestone_id,
                PaymentMilestone.project_id == project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=PaymentMilestone)
        return session.scalar(stmt)

    def get_by_code_ci(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        milestone_code: str,
    ) -> PaymentMilestone | None:
        stmt = select(PaymentMilestone).where(
            PaymentMilestone.project_id == project_id,
            func.lower(PaymentMilestone.milestone_code) == milestone_code.strip().lower(),
        )
        return session.scalar(stmt)

    def get_by_request_idempotency_key(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        idempotency_key: str,
    ) -> PaymentMilestone | None:
        stmt = select(PaymentMilestone).where(
            PaymentMilestone.project_id == project_id,
            PaymentMilestone.request_idempotency_key == idempotency_key,
        )
        return session.scalar(stmt)

    def get_by_authorize_idempotency_key(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        idempotency_key: str,
    ) -> PaymentMilestone | None:
        stmt = select(PaymentMilestone).where(
            PaymentMilestone.project_id == project_id,
            PaymentMilestone.authorize_idempotency_key == idempotency_key,
        )
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        status_filter: str | None = None,
        contractor_id_filter: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[PaymentMilestone], int]:
        filters = [PaymentMilestone.project_id == project_id]
        if status_filter is not None:
            filters.append(PaymentMilestone.status == status_filter)
        if contractor_id_filter is not None:
            filters.append(PaymentMilestone.contractor_id == contractor_id_filter)

        total = int(
            session.scalar(select(func.count(PaymentMilestone.id)).where(*filters)) or 0
        )
        stmt = (
            select(PaymentMilestone)
            .options(joinedload(PaymentMilestone.contractor))
            .where(*filters)
            .order_by(PaymentMilestone.created_at.desc(), PaymentMilestone.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(session.scalars(stmt).unique())
        return rows, total

    def count_active_bindings_by_milestone(
        self,
        session: Session,
        *,
        milestone_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, int]:
        if not milestone_ids:
            return {}
        stmt = (
            select(
                PaymentMilestoneWorkPackage.milestone_id,
                func.count(PaymentMilestoneWorkPackage.id),
            )
            .where(
                PaymentMilestoneWorkPackage.milestone_id.in_(milestone_ids),
                PaymentMilestoneWorkPackage.is_active.is_(True),
            )
            .group_by(PaymentMilestoneWorkPackage.milestone_id)
        )
        return {row[0]: int(row[1]) for row in session.execute(stmt).all()}

    def create_milestone(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        milestone_code: str,
        title: str,
        description: str | None,
        contract_reference: str | None,
        amount: Decimal | None,
        currency_code: str | None,
        created_by: uuid.UUID,
    ) -> PaymentMilestone:
        milestone = PaymentMilestone(
            project_id=project_id,
            contractor_id=contractor_id,
            milestone_code=milestone_code,
            title=title,
            description=description,
            contract_reference=contract_reference,
            amount=amount,
            currency_code=currency_code,
            status="PENDING",
            created_by=created_by,
        )
        session.add(milestone)
        session.flush()
        return milestone

    def list_bindings(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> list[PaymentMilestoneWorkPackage]:
        stmt = (
            select(PaymentMilestoneWorkPackage)
            .options(
                joinedload(PaymentMilestoneWorkPackage.work_package).joinedload(
                    WorkPackage.activity_type
                ),
            )
            .where(PaymentMilestoneWorkPackage.milestone_id == milestone_id)
        )
        if not include_inactive:
            stmt = stmt.where(PaymentMilestoneWorkPackage.is_active.is_(True))
        stmt = stmt.order_by(
            PaymentMilestoneWorkPackage.is_active.desc(),
            PaymentMilestoneWorkPackage.created_at.asc(),
            PaymentMilestoneWorkPackage.id.asc(),
        )
        return list(session.scalars(stmt).unique())

    def get_active_binding_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> PaymentMilestoneWorkPackage | None:
        stmt = select(PaymentMilestoneWorkPackage).where(
            PaymentMilestoneWorkPackage.work_package_id == work_package_id,
            PaymentMilestoneWorkPackage.is_active.is_(True),
        )
        return session.scalar(stmt)

    def get_binding_for_milestone_and_wp(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        work_package_id: uuid.UUID,
        for_update: bool = False,
    ) -> PaymentMilestoneWorkPackage | None:
        stmt = select(PaymentMilestoneWorkPackage).where(
            PaymentMilestoneWorkPackage.milestone_id == milestone_id,
            PaymentMilestoneWorkPackage.work_package_id == work_package_id,
        )
        if for_update:
            stmt = stmt.with_for_update(of=PaymentMilestoneWorkPackage)
        return session.scalar(stmt)

    def create_binding(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        work_package_id: uuid.UUID,
        created_by: uuid.UUID,
    ) -> PaymentMilestoneWorkPackage:
        binding = PaymentMilestoneWorkPackage(
            milestone_id=milestone_id,
            project_id=project_id,
            contractor_id=contractor_id,
            work_package_id=work_package_id,
            is_mandatory=True,
            is_active=True,
            created_by=created_by,
        )
        session.add(binding)
        session.flush()
        return binding

    def append_event(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        project_id: uuid.UUID,
        event_type: str,
        previous_status: str | None,
        new_status: str,
        actor_user_id: uuid.UUID,
        actor_role_code: str,
        occurred_at: datetime,
        amount_snapshot: Decimal | None,
        currency_code_snapshot: str | None,
        contract_reference_snapshot: str | None,
        hold_reason_codes: list[str],
        idempotency_key: str | None = None,
        previous_manual_hold_active: bool | None = None,
        new_manual_hold_active: bool | None = None,
        geofence_warning_acknowledged: bool = False,
        geofence_warning_acknowledged_by: uuid.UUID | None = None,
        geofence_warning_acknowledged_at: datetime | None = None,
        geofence_advisory_summary: dict[str, Any] | None = None,
        notes: str | None = None,
        request_id: str | None = None,
    ) -> PaymentAuthorizationEvent:
        ev = PaymentAuthorizationEvent(
            milestone_id=milestone_id,
            project_id=project_id,
            event_type=event_type,
            previous_status=previous_status,
            new_status=new_status,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            idempotency_key=idempotency_key,
            amount_snapshot=amount_snapshot,
            currency_code_snapshot=currency_code_snapshot,
            contract_reference_snapshot=contract_reference_snapshot,
            hold_reason_codes_json=list(hold_reason_codes),
            previous_manual_hold_active=previous_manual_hold_active,
            new_manual_hold_active=new_manual_hold_active,
            geofence_warning_acknowledged=geofence_warning_acknowledged,
            geofence_warning_acknowledged_by=geofence_warning_acknowledged_by,
            geofence_warning_acknowledged_at=geofence_warning_acknowledged_at,
            geofence_advisory_summary_json=dict(geofence_advisory_summary or {}),
            notes=notes,
            occurred_at=occurred_at,
            request_id=request_id,
        )
        session.add(ev)
        session.flush()
        return ev

    def list_events_for_milestone(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> list[PaymentAuthorizationEvent]:
        stmt = (
            select(PaymentAuthorizationEvent)
            .options(joinedload(PaymentAuthorizationEvent.actor))
            .where(
                PaymentAuthorizationEvent.milestone_id == milestone_id,
                PaymentAuthorizationEvent.project_id == project_id,
            )
            .order_by(
                PaymentAuthorizationEvent.occurred_at.asc(),
                PaymentAuthorizationEvent.id.asc(),
            )
        )
        return list(session.scalars(stmt).unique())

    def get_frozen_evidence_for_milestone(
        self,
        session: Session,
        *,
        milestone_id: uuid.UUID,
        project_id: uuid.UUID,
        evidence_id: uuid.UUID,
    ) -> Evidence | None:
        """Return Evidence only if linked to this milestone and in a frozen submission."""
        stmt = (
            select(Evidence)
            .join(EvidenceSubmission, Evidence.submission_id == EvidenceSubmission.id)
            .join(
                PaymentMilestoneWorkPackage,
                PaymentMilestoneWorkPackage.work_package_id == Evidence.work_package_id,
            )
            .options(
                joinedload(Evidence.work_package),
                joinedload(Evidence.submission),
                joinedload(Evidence.requirement),
                joinedload(Evidence.geofence_checks).joinedload(
                    EvidenceGeofenceCheck.work_zone
                ),
                joinedload(Evidence.geofence_checks).joinedload(
                    EvidenceGeofenceCheck.static_zone
                ),
            )
            .where(
                Evidence.id == evidence_id,
                Evidence.status == "STORED",
                EvidenceSubmission.status.in_(("SUBMITTED", "SUPERSEDED")),
                PaymentMilestoneWorkPackage.milestone_id == milestone_id,
                PaymentMilestoneWorkPackage.project_id == project_id,
            )
        )
        return session.scalars(stmt).unique().first()
