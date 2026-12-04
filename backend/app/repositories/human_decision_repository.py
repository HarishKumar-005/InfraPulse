"""Persistence repository for HumanDecision Quality Inspector ledger rows."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models.human_decision import HumanDecision


class HumanDecisionRepository:
    """Database persistence and lookup queries for authoritative human_decisions."""

    def create_decision(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        submission_id: uuid.UUID,
        inspector_id: uuid.UUID,
        decision: str,
        comments: str | None,
        rework_reasons: list[str] | None,
        evidence_ids: list[str],
        decided_at: datetime,
    ) -> HumanDecision:
        row = HumanDecision(
            work_package_id=work_package_id,
            submission_id=submission_id,
            inspector_id=inspector_id,
            decision=decision,
            comments=comments,
            rework_reasons_json=rework_reasons if rework_reasons else None,
            evidence_ids_json=evidence_ids,
            decided_at=decided_at,
        )
        session.add(row)
        session.flush()
        return row

    def get_by_submission_id(
        self,
        session: Session,
        *,
        submission_id: uuid.UUID,
    ) -> HumanDecision | None:
        stmt = (
            select(HumanDecision)
            .options(joinedload(HumanDecision.inspector))
            .where(HumanDecision.submission_id == submission_id)
            .limit(1)
        )
        return session.scalar(stmt)

    def get_latest_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> HumanDecision | None:
        stmt = (
            select(HumanDecision)
            .options(joinedload(HumanDecision.inspector))
            .where(HumanDecision.work_package_id == work_package_id)
            .order_by(HumanDecision.decided_at.desc(), HumanDecision.id.desc())
            .limit(1)
        )
        return session.scalar(stmt)

    def list_for_work_package(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
    ) -> list[HumanDecision]:
        stmt = (
            select(HumanDecision)
            .options(joinedload(HumanDecision.inspector))
            .where(HumanDecision.work_package_id == work_package_id)
            .order_by(HumanDecision.decided_at.desc(), HumanDecision.id.desc())
        )
        return list(session.scalars(stmt))
