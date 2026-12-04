"""Persistence repository for project–contractor participation associations."""
from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.contractor import Contractor
from app.models.project_contractor import ProjectContractor
from app.models.user_project_role import UserProjectRole
from app.models.work_package import WorkPackage


class ProjectContractorRepository:
    """Database persistence operations for ProjectContractor associations."""

    def get_by_project_and_contractor(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        for_update: bool = False,
    ) -> ProjectContractor | None:
        stmt = (
            select(ProjectContractor)
            .options(
                joinedload(ProjectContractor.contractor),
                joinedload(ProjectContractor.added_by_user),
            )
            .where(
                ProjectContractor.project_id == project_id,
                ProjectContractor.contractor_id == contractor_id,
            )
        )
        if for_update:
            stmt = stmt.with_for_update(of=ProjectContractor)
        return session.scalar(stmt)

    def list_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        include_inactive: bool = True,
        contractor_id_filter: uuid.UUID | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[ProjectContractor], int]:
        base = select(ProjectContractor).where(ProjectContractor.project_id == project_id)
        if not include_inactive:
            base = base.where(ProjectContractor.is_active.is_(True))
        if contractor_id_filter is not None:
            base = base.where(ProjectContractor.contractor_id == contractor_id_filter)

        total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)

        items_stmt = (
            base.join(ProjectContractor.contractor)
            .options(
                joinedload(ProjectContractor.contractor),
                joinedload(ProjectContractor.added_by_user),
            )
            .order_by(
                ProjectContractor.is_active.desc(),
                Contractor.name.asc(),
                ProjectContractor.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        )
        return list(session.scalars(items_stmt)), total

    def list_active_contractors_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        limit: int = 200,
    ) -> list[Contractor]:
        """List globally active contractors actively associated with project_id."""
        stmt = (
            select(Contractor)
            .join(ProjectContractor, ProjectContractor.contractor_id == Contractor.id)
            .where(
                ProjectContractor.project_id == project_id,
                ProjectContractor.is_active.is_(True),
                Contractor.status == "ACTIVE",
            )
            .order_by(Contractor.name.asc())
            .limit(limit)
        )
        return list(session.scalars(stmt))

    def count_active_work_packages(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
    ) -> int:
        stmt = select(func.count(WorkPackage.id)).where(
            WorkPackage.project_id == project_id,
            WorkPackage.contractor_id == contractor_id,
            WorkPackage.status.not_in(("ACCEPTED", "CANCELLED")),
        )
        return int(session.scalar(stmt) or 0)

    def has_other_project_references(
        self,
        session: Session,
        *,
        contractor_id: uuid.UUID,
        exclude_project_id: uuid.UUID,
    ) -> bool:
        """Return True if contractor has any presence outside exclude_project_id."""
        pc_other = session.scalar(
            select(ProjectContractor.id)
            .where(
                ProjectContractor.contractor_id == contractor_id,
                ProjectContractor.project_id != exclude_project_id,
            )
            .limit(1)
        )
        if pc_other is not None:
            return True

        wp_other = session.scalar(
            select(WorkPackage.id)
            .where(
                WorkPackage.contractor_id == contractor_id,
                WorkPackage.project_id != exclude_project_id,
            )
            .limit(1)
        )
        if wp_other is not None:
            return True

        upr_other = session.scalar(
            select(UserProjectRole.id)
            .where(
                UserProjectRole.contractor_id == contractor_id,
                UserProjectRole.project_id != exclude_project_id,
            )
            .limit(1)
        )
        return upr_other is not None

    def create(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        contractor_id: uuid.UUID,
        added_by_user_id: uuid.UUID | None,
    ) -> ProjectContractor:
        assoc = ProjectContractor(
            project_id=project_id,
            contractor_id=contractor_id,
            is_active=True,
            added_by_user_id=added_by_user_id,
            deactivated_at=None,
            deactivated_by_user_id=None,
        )
        session.add(assoc)
        session.flush()
        return assoc
