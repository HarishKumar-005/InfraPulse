"""Append-only persistence repository for AuditEvent records."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_event import AuditEvent


class AuditRepository:
    """Insert-only repository for immutable application audit events."""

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
        details: dict[str, Any] | None = None,
    ) -> AuditEvent:
        event = AuditEvent(
            project_id=project_id,
            actor_user_id=actor_user_id,
            actor_role_code=actor_role_code,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            request_id=request_id,
            details_json=details or {},
        )
        session.add(event)
        session.flush()
        return event
