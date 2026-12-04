"""Persistence repository for global shared Contractor entities."""
from __future__ import annotations

import uuid

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.models.contractor import Contractor
from app.models.project_contractor import ProjectContractor


class ContractorRepository:
    """Database persistence operations for global Contractor master records."""

    def get_by_id(self, session: Session, contractor_id: uuid.UUID) -> Contractor | None:
        return session.get(Contractor, contractor_id)

    def get_by_name_ci(self, session: Session, name: str) -> Contractor | None:
        normalized = name.strip().lower()
        stmt = select(Contractor).where(func.lower(Contractor.name) == normalized)
        return session.scalar(stmt)

    def list_active(self, session: Session, *, limit: int = 200) -> list[Contractor]:
        stmt = (
            select(Contractor)
            .where(Contractor.status == "ACTIVE")
            .order_by(Contractor.name.asc())
            .limit(limit)
        )
        return list(session.scalars(stmt))

    def list_available_for_project(
        self,
        session: Session,
        *,
        project_id: uuid.UUID,
        limit: int = 200,
    ) -> list[Contractor]:
        """List globally active contractors not actively associated with project_id."""
        active_link_exists = exists(
            select(ProjectContractor.id).where(
                ProjectContractor.project_id == project_id,
                ProjectContractor.contractor_id == Contractor.id,
                ProjectContractor.is_active.is_(True),
            )
        )
        stmt = (
            select(Contractor)
            .where(Contractor.status == "ACTIVE", ~active_link_exists)
            .order_by(Contractor.name.asc())
            .limit(limit)
        )
        return list(session.scalars(stmt))

    def create(
        self,
        session: Session,
        *,
        name: str,
        contact_name: str | None = None,
        contact_email: str | None = None,
        contact_phone: str | None = None,
    ) -> Contractor:
        contractor = Contractor(
            name=name,
            status="ACTIVE",
            contact_name=contact_name,
            contact_email=contact_email,
            contact_phone=contact_phone,
        )
        session.add(contractor)
        session.flush()
        return contractor
