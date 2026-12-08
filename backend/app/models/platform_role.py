"""PlatformRole ORM model for system-level administration roles."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.user_platform_role import UserPlatformRole


class PlatformRole(UUIDPrimaryKeyMixin, Base):
    """Installation-wide administrative role catalogue, separate from project roles."""

    __tablename__ = "platform_roles"
    __table_args__ = (
        CheckConstraint(
            "code IN ('PLATFORM_ADMINISTRATOR')",
            name="valid_platform_role_code",
        ),
    )

    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    user_platform_roles: Mapped[list[UserPlatformRole]] = relationship(
        back_populates="platform_role",
    )
