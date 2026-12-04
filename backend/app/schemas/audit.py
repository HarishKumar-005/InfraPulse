"""Pydantic DTOs for read-only project Audit Trail retrieval."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class AuditEventRead(BaseModel):
    """Sanitized, read-only representation of an immutable AuditEvent record."""

    id: uuid.UUID
    project_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    actor_display_name: str | None
    actor_role_code: str | None
    action: str
    entity_type: str
    entity_id: str | None
    occurred_at: datetime
    request_id: str | None
    work_package_id: uuid.UUID | None = None
    submission_id: uuid.UUID | None = None
    human_decision_id: uuid.UUID | None = None
    previous_status: str | None = None
    new_status: str | None = None
    reason: str | None = None
    summary: str
    details: dict[str, Any]


class AuditEventListResponse(BaseModel):
    """Paginated, chronologically ordered project Audit Trail response."""

    items: list[AuditEventRead]
    total: int
    limit: int
    offset: int
    available_actions: list[str]
