"""Persistence repository for ActivityType and ActivityCompatibility records."""
from __future__ import annotations

import uuid

from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.activity_compatibility import ActivityCompatibility
from app.models.activity_type import ActivityType


class ActivityRepository:
    """Database persistence operations for activities and symmetric project compatibility rules."""

    def list_effective_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        include_inactive: bool = False,
    ) -> list[ActivityType]:
        """Return global activities plus activities scoped exclusively to project_id."""
        stmt = select(ActivityType).where(
            or_(
                ActivityType.project_id.is_(None),
                ActivityType.project_id == project_id,
            )
        )
        if not include_inactive:
            stmt = stmt.where(ActivityType.is_active.is_(True))

        scope_order = case((ActivityType.project_id.is_(None), 0), else_=1)
        stmt = stmt.order_by(scope_order.asc(), ActivityType.code.asc(), ActivityType.id.asc())
        return list(session.scalars(stmt))

    def get_activity_in_project_scope(
        self,
        session: Session,
        *,
        activity_id: uuid.UUID,
        project_id: uuid.UUID,
    ) -> ActivityType | None:
        """Fetch an activity only if it is global or belongs to project_id."""
        stmt = select(ActivityType).where(
            ActivityType.id == activity_id,
            or_(
                ActivityType.project_id.is_(None),
                ActivityType.project_id == project_id,
            ),
        )
        return session.scalar(stmt)

    def list_compatibility_rules_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> list[ActivityCompatibility]:
        """List all configured compatibility rules belonging strictly to project_id."""
        stmt = (
            select(ActivityCompatibility)
            .options(
                joinedload(ActivityCompatibility.activity_a),
                joinedload(ActivityCompatibility.activity_b),
            )
            .where(ActivityCompatibility.project_id == project_id)
            .order_by(ActivityCompatibility.created_at.asc(), ActivityCompatibility.id.asc())
        )
        return list(session.scalars(stmt).unique())

    def get_compatibility_rule(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        canonical_activity_a_id: uuid.UUID,
        canonical_activity_b_id: uuid.UUID,
        for_update: bool = False,
    ) -> ActivityCompatibility | None:
        """Fetch a project compatibility rule by its canonicalized activity pair."""
        stmt = (
            select(ActivityCompatibility)
            .options(
                joinedload(ActivityCompatibility.activity_a),
                joinedload(ActivityCompatibility.activity_b),
            )
            .where(
                ActivityCompatibility.project_id == project_id,
                ActivityCompatibility.activity_a_id == canonical_activity_a_id,
                ActivityCompatibility.activity_b_id == canonical_activity_b_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=ActivityCompatibility)
        return session.scalar(stmt)

    def create_compatibility_rule(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        canonical_activity_a_id: uuid.UUID,
        canonical_activity_b_id: uuid.UUID,
        rule: str,
        reason: str | None,
        updated_by: uuid.UUID,
    ) -> ActivityCompatibility:
        """Insert a canonicalized compatibility rule row and flush to obtain defaults."""
        row = ActivityCompatibility(
            project_id=project_id,
            activity_a_id=canonical_activity_a_id,
            activity_b_id=canonical_activity_b_id,
            rule=rule,
            reason=reason,
            updated_by=updated_by,
        )
        session.add(row)
        session.flush()
        return row

    def delete_compatibility_rule(
        self,
        session: Session,
        row: ActivityCompatibility,
    ) -> None:
        """Delete a configured compatibility rule so the pair becomes unconfigured."""
        session.delete(row)
        session.flush()
