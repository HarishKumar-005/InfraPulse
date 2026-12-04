"""Persistence repository for Project lookups, summaries, and lifecycle operations."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.reservation import Reservation
from app.models.role import Role
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage


class ProjectRepository:
    """Database persistence operations for Project entities."""

    def get_by_id(
        self,
        session: Session,
        project_id: uuid.UUID,
        *,
        for_share: bool = False,
    ) -> Project | None:
        if for_share:
            stmt = (
                select(Project)
                .where(Project.id == project_id)
                .with_for_update(read=True)
            )
            return session.scalar(stmt)
        return session.get(Project, project_id)

    def get_by_name_ci(self, session: Session, name: str) -> Project | None:
        normalized = name.strip().lower()
        stmt = select(Project).where(func.lower(Project.name) == normalized)
        return session.scalar(stmt)

    def count_active_contractors(self, session: Session, *, project_id: uuid.UUID) -> int:
        stmt = select(func.count(ProjectContractor.id)).where(
            ProjectContractor.project_id == project_id,
            ProjectContractor.is_active.is_(True),
        )
        return int(session.scalar(stmt) or 0)

    def count_active_members(self, session: Session, *, project_id: uuid.UUID) -> int:
        stmt = select(func.count(UserProjectRole.id)).where(
            UserProjectRole.project_id == project_id,
            UserProjectRole.is_active.is_(True),
        )
        return int(session.scalar(stmt) or 0)

    def count_active_work_packages(self, session: Session, *, project_id: uuid.UUID) -> int:
        stmt = select(func.count(WorkPackage.id)).where(
            WorkPackage.project_id == project_id,
            WorkPackage.status.not_in(("ACCEPTED", "CANCELLED")),
        )
        return int(session.scalar(stmt) or 0)

    def count_confirmed_reservations(self, session: Session, *, project_id: uuid.UUID) -> int:
        stmt = select(func.count(Reservation.id)).where(
            Reservation.project_id == project_id,
            Reservation.status == "CONFIRMED",
        )
        return int(session.scalar(stmt) or 0)

    def list_for_user(
        self,
        session: Session,
        *,
        user_id: uuid.UUID,
        status_filter: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[tuple[Project, str, int]], int]:
        """List projects where the user has an active project membership."""
        base = (
            select(Project.id)
            .join(UserProjectRole, UserProjectRole.project_id == Project.id)
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.is_active.is_(True),
            )
        )
        if status_filter is not None:
            base = base.where(Project.status == status_filter)

        total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)

        active_contractors_subq = (
            select(
                ProjectContractor.project_id.label("project_id"),
                func.count(ProjectContractor.id).label("contractor_count"),
            )
            .where(ProjectContractor.is_active.is_(True))
            .group_by(ProjectContractor.project_id)
            .subquery()
        )

        stmt = (
            select(
                Project,
                Role.code,
                func.coalesce(active_contractors_subq.c.contractor_count, 0),
            )
            .join(UserProjectRole, UserProjectRole.project_id == Project.id)
            .join(Role, Role.id == UserProjectRole.role_id)
            .outerjoin(
                active_contractors_subq,
                active_contractors_subq.c.project_id == Project.id,
            )
            .where(
                UserProjectRole.user_id == user_id,
                UserProjectRole.is_active.is_(True),
            )
        )
        if status_filter is not None:
            stmt = stmt.where(Project.status == status_filter)

        stmt = (
            stmt.order_by(Project.created_at.desc(), Project.name.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = [(row[0], str(row[1]), int(row[2])) for row in session.execute(stmt).all()]
        return rows, total

    def create(
        self,
        session: Session,
        *,
        name: str,
        description: str | None,
        created_by: uuid.UUID,
    ) -> Project:
        project = Project(
            name=name,
            description=description,
            status="ACTIVE",
            created_by=created_by,
        )
        session.add(project)
        session.flush()
        return project
