"""Persistence repository for WorkPackage records."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.work_package import WorkPackage
from app.models.work_zone import WorkZone


class WorkPackageRepository:
    """Database persistence and project-scoped queries for WorkPackage entities."""

    def create(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        work_zone_id: uuid.UUID,
        activity_type_id: uuid.UUID,
        title: str,
        description: str | None,
        status: str,
        planned_start_at: datetime,
        planned_end_at: datetime,
        created_by: uuid.UUID,
        assigned_engineer_id: uuid.UUID | None = None,
    ) -> WorkPackage:
        package = WorkPackage(
            project_id=project_id,
            contractor_id=contractor_id,
            work_zone_id=work_zone_id,
            activity_type_id=activity_type_id,
            assigned_engineer_id=assigned_engineer_id,
            title=title,
            description=description,
            status=status,
            planned_start_at=planned_start_at,
            planned_end_at=planned_end_at,
            created_by=created_by,
        )
        session.add(package)
        session.flush()
        return package

    def get_by_id_in_project(
        self,
        session: Session,
        *,
        work_package_id: uuid.UUID,
        project_id: uuid.UUID,
        for_update: bool = False,
    ) -> WorkPackage | None:
        stmt = (
            select(WorkPackage)
            .options(
                joinedload(WorkPackage.contractor),
                joinedload(WorkPackage.work_zone),
                joinedload(WorkPackage.activity_type),
                joinedload(WorkPackage.assigned_engineer),
            )
            .where(
                WorkPackage.id == work_package_id,
                WorkPackage.project_id == project_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=WorkPackage)
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id_filter: uuid.UUID | None = None,
        assigned_engineer_id_filter: uuid.UUID | None = None,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[WorkPackage], int]:
        filters = [WorkPackage.project_id == project_id]
        if contractor_id_filter is not None:
            filters.append(WorkPackage.contractor_id == contractor_id_filter)
        if assigned_engineer_id_filter is not None:
            filters.append(WorkPackage.assigned_engineer_id == assigned_engineer_id_filter)
        if status_filter is not None:
            filters.append(WorkPackage.status == status_filter)

        total = int(
            session.scalar(select(func.count(WorkPackage.id)).where(*filters)) or 0
        )

        stmt = (
            select(WorkPackage)
            .options(
                joinedload(WorkPackage.contractor),
                joinedload(WorkPackage.work_zone),
                joinedload(WorkPackage.activity_type),
                joinedload(WorkPackage.assigned_engineer),
            )
            .where(*filters)
            .order_by(WorkPackage.created_at.desc(), WorkPackage.id.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = list(session.scalars(stmt).unique())
        return rows, total

    def list_requested_zone_ids_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
    ) -> set[uuid.UUID]:
        """Return distinct non-archived work_zone_id values with REQUESTED packages."""
        rows = session.scalars(
            select(WorkPackage.work_zone_id)
            .join(WorkZone, WorkPackage.work_zone_id == WorkZone.id)
            .where(
                WorkPackage.project_id == project_id,
                WorkPackage.status == "REQUESTED",
                WorkZone.status != "ARCHIVED",
            )
            .distinct()
        ).all()
        return set(rows)
