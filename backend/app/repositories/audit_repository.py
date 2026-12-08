"""Append-only persistence and read-only query repository for AuditEvent records."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.audit_sanitizer import validate_audit_details
from app.models.audit_event import AuditEvent


class AuditRepository:
    """Insert and read-only query repository for immutable application audit events."""

    def create_event(
        self,
        session: Session,
        *,
        action: str,
        entity_type: str,
        entity_id: str | None = None,
        actor_user_id: uuid.UUID | None = None,
        actor_role_code: str | None = None,
        project_id: uuid.UUID | None = None,
        request_id: str | None = None,
        occurred_at: datetime | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        clean_action = action.strip()
        clean_entity_type = entity_type.strip()
        if not clean_action:
            raise ValueError("Audit action must not be blank.")
        if not clean_entity_type:
            raise ValueError("Audit entity_type must not be blank.")
        clean_details = validate_audit_details(details)
        event = AuditEvent(
            project_id=project_id,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            action=clean_action,
            entity_type=clean_entity_type,
            entity_id=entity_id,
            request_id=request_id,
            details_json=clean_details,
        )
        if occurred_at is not None:
            event.occurred_at = occurred_at
        session.add(event)
        session.flush()
        return event

    @staticmethod
    def _work_package_filter(work_package_id: uuid.UUID) -> ColumnElement[bool]:
        wp_str = str(work_package_id)
        return or_(
            (AuditEvent.entity_type == "work_package") & (AuditEvent.entity_id == wp_str),
            AuditEvent.details_json["work_package_id"].astext == wp_str,
            AuditEvent.details_json["predecessor_work_package_id"].astext == wp_str,
            AuditEvent.details_json["successor_work_package_id"].astext == wp_str,
        )

    @staticmethod
    def _submission_filter(submission_id: uuid.UUID) -> ColumnElement[bool]:
        sub_str = str(submission_id)
        return or_(
            (AuditEvent.entity_type == "evidence_submission") & (AuditEvent.entity_id == sub_str),
            AuditEvent.details_json["submission_id"].astext == sub_str,
            AuditEvent.details_json["previous_submission_id"].astext == sub_str,
            AuditEvent.details_json["new_submission_id"].astext == sub_str,
        )

    def list_project_events(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        work_package_id: uuid.UUID | None = None,
        action: str | None = None,
        actor_id: uuid.UUID | None = None,
        submission_id: uuid.UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditEvent], int]:
        """Return deterministically ordered project audit events and total match count."""
        filters: list[ColumnElement[bool]] = [AuditEvent.project_id == project_id]
        if action is not None:
            filters.append(AuditEvent.action == action)
        if actor_id is not None:
            filters.append(AuditEvent.actor_user_id == actor_id)
        if start_date is not None:
            filters.append(AuditEvent.occurred_at >= start_date)
        if end_date is not None:
            filters.append(AuditEvent.occurred_at <= end_date)
        if work_package_id is not None:
            filters.append(self._work_package_filter(work_package_id))
        if submission_id is not None:
            filters.append(self._submission_filter(submission_id))

        total = int(
            session.scalar(select(func.count(AuditEvent.id)).where(*filters)) or 0
        )
        rows = list(
            session.scalars(
                select(AuditEvent)
                .options(joinedload(AuditEvent.actor))
                .where(*filters)
                .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def list_distinct_project_actions(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> list[str]:
        """Return sorted distinct audit actions recorded inside project_id."""
        rows = session.scalars(
            select(AuditEvent.action)
            .where(AuditEvent.project_id == project_id)
            .distinct()
            .order_by(AuditEvent.action.asc())
        ).all()
        return [str(row) for row in rows]

    def list_work_package_inspection_events(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        work_package_id: uuid.UUID,
        allowed_actions: tuple[str, ...],
    ) -> list[AuditEvent]:
        """Return chronological inspection/execution audit records strictly for one package."""
        rows = list(
            session.scalars(
                select(AuditEvent)
                .options(joinedload(AuditEvent.actor))
                .where(
                    AuditEvent.project_id == project_id,
                    AuditEvent.action.in_(allowed_actions),
                    self._work_package_filter(work_package_id),
                )
                .order_by(AuditEvent.occurred_at.asc(), AuditEvent.id.asc())
            ).all()
        )
        return rows

    def list_platform_events(
        self,
        session: Session,
        *,
        scope: str = "ALL",
        project_id: uuid.UUID | None = None,
        action: str | None = None,
        actor_id: uuid.UUID | None = None,
        start_date: datetime | None = None,
        end_date: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditEvent], int]:
        """Return sanitized system-level and installation-wide audit events for Platform Admins."""
        filters: list[ColumnElement[bool]] = []
        if scope == "PLATFORM_ONLY":
            filters.append(AuditEvent.project_id.is_(None))
        elif project_id is not None:
            filters.append(AuditEvent.project_id == project_id)

        if action is not None:
            filters.append(AuditEvent.action == action)
        if actor_id is not None:
            filters.append(AuditEvent.actor_user_id == actor_id)
        if start_date is not None:
            filters.append(AuditEvent.occurred_at >= start_date)
        if end_date is not None:
            filters.append(AuditEvent.occurred_at <= end_date)

        total = int(
            session.scalar(select(func.count(AuditEvent.id)).where(*filters)) or 0
        )
        rows = list(
            session.scalars(
                select(AuditEvent)
                .options(joinedload(AuditEvent.actor))
                .where(*filters)
                .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        return rows, total

    def list_distinct_platform_actions(self, session: Session) -> list[str]:
        """Return sorted distinct audit action names across the installation."""
        rows = session.scalars(
            select(AuditEvent.action).distinct().order_by(AuditEvent.action.asc())
        ).all()
        return [str(row) for row in rows]
