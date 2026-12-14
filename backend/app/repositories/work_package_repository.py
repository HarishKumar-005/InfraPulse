"""Persistence repository for WorkPackage records."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.static_zone import StaticZone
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
        activity_type_id: uuid.UUID,
        title: str,
        description: str | None,
        status: str,
        planned_start_at: datetime,
        planned_end_at: datetime,
        created_by: uuid.UUID,
        assigned_zone_mode: str = "DYNAMIC",
        work_zone_id: uuid.UUID | None = None,
        static_zone_id: uuid.UUID | None = None,
        assigned_engineer_id: uuid.UUID | None = None,
    ) -> WorkPackage:
        package = WorkPackage(
            project_id=project_id,
            contractor_id=contractor_id,
            assigned_zone_mode=assigned_zone_mode,
            work_zone_id=work_zone_id if assigned_zone_mode == "DYNAMIC" else None,
            static_zone_id=static_zone_id if assigned_zone_mode == "STATIC" else None,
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
                joinedload(WorkPackage.static_zone),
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
                joinedload(WorkPackage.static_zone),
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
        zone_mode: str = "DYNAMIC",
    ) -> set[uuid.UUID]:
        """Return distinct active/non-archived zone IDs with REQUESTED packages in ``zone_mode``."""
        zone_id_expr = (
            WorkPackage.static_zone_id if zone_mode == "STATIC" else WorkPackage.work_zone_id
        )
        stmt = (
            select(zone_id_expr)
            .outerjoin(WorkZone, WorkPackage.work_zone_id == WorkZone.id)
            .outerjoin(StaticZone, WorkPackage.static_zone_id == StaticZone.id)
            .where(
                WorkPackage.project_id == project_id,
                WorkPackage.assigned_zone_mode == zone_mode,
                WorkPackage.status == "REQUESTED",
                or_(
                    WorkZone.status != "ARCHIVED",
                    StaticZone.is_active.is_(True),
                ),
            )
            .distinct()
        )
        rows = session.scalars(stmt).all()
        return {row for row in rows if row is not None}

    def list_open_cross_mode_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        target_mode: str,
    ) -> list[WorkPackage]:
        """Return non-terminal packages whose assigned_zone_mode differs from target_mode."""
        stmt = (
            select(WorkPackage)
            .options(
                joinedload(WorkPackage.work_zone),
                joinedload(WorkPackage.static_zone),
            )
            .where(
                WorkPackage.project_id == project_id,
                WorkPackage.assigned_zone_mode != target_mode,
                WorkPackage.status.not_in(("ACCEPTED", "CANCELLED")),
            )
            .order_by(WorkPackage.created_at.asc(), WorkPackage.id.asc())
        )
        return list(session.scalars(stmt).unique())
