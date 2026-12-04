"""Contractor organisation ORM model."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.project_contractor import ProjectContractor
    from app.models.user_project_role import UserProjectRole
    from app.models.work_package import WorkPackage


class Contractor(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Contractor organisation participating in infrastructure projects."""

    __tablename__ = "contractors"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'INACTIVE')",
            name="valid_contractor_status",
        ),
        Index("uq_contractors_name_lower", text("lower(name)"), unique=True),
    )

    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ACTIVE",
        server_default="ACTIVE",
    )
    contact_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String(40), nullable=True)

    user_project_roles: Mapped[list[UserProjectRole]] = relationship(
        back_populates="contractor",
    )
    project_contractors: Mapped[list[ProjectContractor]] = relationship(
        back_populates="contractor",
    )
    work_packages: Mapped[list[WorkPackage]] = relationship(
        back_populates="contractor",
    )
