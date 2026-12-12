"""Persistence repository for advisory AIFinding execution records."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.domain.vocabulary import AIExecutionStatus
from app.db.locks import LOCK_NAMESPACE_AI_SCREENING, acquire_evidence_advisory_lock
from app.models.ai_finding import AIFinding


class AIFindingRepository:
    """Manages advisory ai_findings records and concurrent sequence allocation."""

    def allocate_next_evaluation_sequence(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
    ) -> int:
        """Allocate a monotonically increasing sequence per evidence under an advisory lock."""
        acquire_evidence_advisory_lock(
            session,
            namespace=LOCK_NAMESPACE_AI_SCREENING,
            evidence_id=evidence_id,
        )
        max_seq = session.scalar(
            select(func.coalesce(func.max(AIFinding.evaluation_sequence), 0)).where(
                AIFinding.evidence_id == evidence_id
            )
        )
        return int(max_seq or 0) + 1

    def create_pending_finding(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        preprocessing_version: str,
        policy_version: str,
        prompt_version: str | None,
        evaluation_sequence: int,
        request_id: str,
        evidence_sha256: str | None,
        started_at: datetime,
    ) -> AIFinding:
        """Create a PENDING ai_findings row before invoking external provider I/O."""
        finding = AIFinding(
            evidence_id=evidence_id,
            provider_id=provider_id,
            model_name=model_name,
            model_version=None,
            preprocessing_version=preprocessing_version,
            policy_version=policy_version,
            prompt_version=prompt_version,
            status=AIExecutionStatus.PENDING.value,
            evaluation_sequence=evaluation_sequence,
            request_id=request_id,
            evidence_sha256=evidence_sha256,
            detections_json=None,
            criterion_findings_json=None,
            latency_ms=None,
            usage_json=None,
            error_code=None,
            error_message=None,
            started_at=started_at,
            completed_at=None,
        )
        session.add(finding)
        session.flush()
        return finding

    def get_by_id(
        self,
        session: Session,
        *,
        finding_id: uuid.UUID,
    ) -> AIFinding | None:
        stmt = select(AIFinding).where(AIFinding.id == finding_id)
        return session.scalar(stmt)

    def mark_completed(
        self,
        session: Session,
        *,
        finding_id: uuid.UUID,
        provider_id: str,
        model_name: str,
        model_version: str | None,
        policy_version: str,
        prompt_version: str | None,
        criterion_findings_json: list[dict[str, Any]],
        latency_ms: int | None,
        usage_json: dict[str, Any] | None,
        completed_at: datetime,
    ) -> AIFinding:
        """Transition a PENDING ai_findings row to COMPLETED with normalized findings."""
        finding = self.get_by_id(session, finding_id=finding_id)
        if finding is None:
            raise LookupError(f"AIFinding '{finding_id}' was not found.")
        finding.status = AIExecutionStatus.COMPLETED.value
        finding.provider_id = provider_id
        finding.model_name = model_name
        finding.model_version = model_version
        finding.policy_version = policy_version
        finding.prompt_version = prompt_version
        finding.criterion_findings_json = criterion_findings_json
        finding.latency_ms = latency_ms
        finding.usage_json = usage_json
        finding.error_code = None
        finding.error_message = None
        finding.completed_at = completed_at
        session.flush()
        return finding

    def mark_failed(
        self,
        session: Session,
        *,
        finding_id: uuid.UUID,
        error_code: str,
        error_message: str,
        completed_at: datetime,
    ) -> AIFinding:
        """Transition a PENDING ai_findings row to FAILED with sanitized failure details."""
        finding = self.get_by_id(session, finding_id=finding_id)
        if finding is None:
            raise LookupError(f"AIFinding '{finding_id}' was not found.")
        finding.status = AIExecutionStatus.FAILED.value
        finding.error_code = error_code[:64]
        finding.error_message = error_message[:500]
        finding.criterion_findings_json = None
        finding.completed_at = completed_at
        session.flush()
        return finding

    def list_for_evidence(
        self,
        session: Session,
        *,
        evidence_id: uuid.UUID,
    ) -> list[AIFinding]:
        """Return all screening executions for one evidence item in deterministic order."""
        stmt = (
            select(AIFinding)
            .where(AIFinding.evidence_id == evidence_id)
            .order_by(
                func.coalesce(AIFinding.evaluation_sequence, 0).asc(),
                AIFinding.created_at.asc(),
                AIFinding.id.asc(),
            )
        )
        return list(session.scalars(stmt))
