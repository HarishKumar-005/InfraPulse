"""AuditEvent ORM model (append-only application audit trail)."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Uuid, event, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.project import Project
    from app.models.user import User


class AuditEventImmutableError(RuntimeError):
    """Raised when application code attempts to mutate or delete an AuditEvent."""


class AuditEvent(UUIDPrimaryKeyMixin, Base):
    """Append-only application audit record with timezone-aware UTC timestamp.

    Application repositories and services must only INSERT rows into this table;
    update and delete operations are prohibited by ORM hooks, session guards, and DB trigger.
    """

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_events_project_id", "project_id"),
        Index("ix_audit_events_actor_user_id", "actor_user_id"),
        Index("ix_audit_events_action", "action"),
        Index("ix_audit_events_occurred_at", "occurred_at"),
        Index("ix_audit_events_project_occurred_id", "project_id", "occurred_at", "id"),
    )

    project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=True,
    )
    actor_role_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )

    project: Mapped[Project | None] = relationship()
    actor: Mapped[User | None] = relationship(foreign_keys=[actor_user_id])


@event.listens_for(AuditEvent, "before_update")
def _prevent_audit_event_orm_update(mapper: Any, connection: Any, target: AuditEvent) -> None:
    raise AuditEventImmutableError("AuditEvent records are append-only and cannot be updated.")


@event.listens_for(AuditEvent, "before_delete")
def _prevent_audit_event_orm_delete(mapper: Any, connection: Any, target: AuditEvent) -> None:
    raise AuditEventImmutableError("AuditEvent records are append-only and cannot be deleted.")


@event.listens_for(Session, "do_orm_execute")
def _prevent_bulk_audit_mutation(orm_execute_state: ORMExecuteState) -> None:
    if not (orm_execute_state.is_update or orm_execute_state.is_delete):
        return
    statement = orm_execute_state.statement
    table = getattr(statement, "table", None)
    if table is not None and getattr(table, "name", None) == "audit_events":
        if orm_execute_state.is_update:
            raise AuditEventImmutableError(
                "Bulk UPDATE operations on AuditEvent are prohibited."
            )
        if not orm_execute_state.session.info.get("allow_test_audit_cleanup"):
            raise AuditEventImmutableError(
                "Bulk DELETE operations on AuditEvent are prohibited."
            )
