"""Role ORM model."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user_project_role import UserProjectRole


class Role(UUIDPrimaryKeyMixin, Base):
    """Authorised InfraPulse role catalogue."""

    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint(
            "code IN ('PROJECT_ADMINISTRATOR', 'CONTRACTOR_SUPERVISOR', "
            "'FIELD_ENGINEER', 'QUALITY_INSPECTOR', 'FINANCE_APPROVER')",
            name="valid_role_code",
        ),
    )

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    user_project_roles: Mapped[list[UserProjectRole]] = relationship(
        back_populates="role",
    )
