"""Persistence repository for Project lookups, summaries, and lifecycle operations."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.project_contractor import ProjectContractor
from app.models.project_invitation import ProjectInvitation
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
        stmt = (
            select(func.count(Reservation.id))
            .join(WorkPackage, WorkPackage.id == Reservation.work_package_id)
            .where(
                Reservation.project_id == project_id,
                Reservation.status == "CONFIRMED",
                WorkPackage.status.not_in(("ACCEPTED", "CANCELLED")),
            )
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

    def list_all_for_platform(
        self,
        session: Session,
        *,
        status_filter: str | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[tuple[Project, int, int, int, int]], int]:
        """List all projects across the installation with admin/member/contractor/invite counts."""
        base = select(Project.id)
        if status_filter is not None:
            base = base.where(Project.status == status_filter)
        if search and search.strip():
            pattern = f"%{search.strip().lower()}%"
            base = base.where(
                func.lower(Project.name).like(pattern)
                | func.lower(func.coalesce(Project.description, "")).like(pattern)
            )
        total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)

        admins_subq = (
            select(
                UserProjectRole.project_id.label("project_id"),
                func.count(UserProjectRole.id).label("admin_count"),
            )
            .join(Role, Role.id == UserProjectRole.role_id)
            .where(
                UserProjectRole.is_active.is_(True),
                Role.code == "PROJECT_ADMINISTRATOR",
            )
            .group_by(UserProjectRole.project_id)
            .subquery()
        )
        contractors_subq = (
            select(
                ProjectContractor.project_id.label("project_id"),
                func.count(ProjectContractor.id).label("contractor_count"),
            )
            .where(ProjectContractor.is_active.is_(True))
            .group_by(ProjectContractor.project_id)
            .subquery()
        )
        members_subq = (
            select(
                UserProjectRole.project_id.label("project_id"),
                func.count(UserProjectRole.id).label("member_count"),
            )
            .where(UserProjectRole.is_active.is_(True))
            .group_by(UserProjectRole.project_id)
            .subquery()
        )
        invites_subq = (
            select(
                ProjectInvitation.project_id.label("project_id"),
                func.count(ProjectInvitation.id).label("pending_invites"),
            )
            .where(ProjectInvitation.status == "PENDING")
            .group_by(ProjectInvitation.project_id)
            .subquery()
        )

        stmt = (
            select(
                Project,
                func.coalesce(admins_subq.c.admin_count, 0),
                func.coalesce(contractors_subq.c.contractor_count, 0),
                func.coalesce(members_subq.c.member_count, 0),
                func.coalesce(invites_subq.c.pending_invites, 0),
            )
            .outerjoin(admins_subq, admins_subq.c.project_id == Project.id)
            .outerjoin(contractors_subq, contractors_subq.c.project_id == Project.id)
            .outerjoin(members_subq, members_subq.c.project_id == Project.id)
            .outerjoin(invites_subq, invites_subq.c.project_id == Project.id)
        )
        if status_filter is not None:
            stmt = stmt.where(Project.status == status_filter)
        if search and search.strip():
            pattern = f"%{search.strip().lower()}%"
            stmt = stmt.where(
                func.lower(Project.name).like(pattern)
                | func.lower(func.coalesce(Project.description, "")).like(pattern)
            )

        stmt = (
            stmt.order_by(Project.created_at.desc(), Project.name.asc())
            .limit(limit)
            .offset(offset)
        )
        rows = [
            (row[0], int(row[1]), int(row[2]), int(row[3]), int(row[4]))
            for row in session.execute(stmt).all()
        ]
        return rows, total
