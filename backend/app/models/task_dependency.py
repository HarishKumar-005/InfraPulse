"""TaskDependency ORM model."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.user import User
    from app.models.work_package import WorkPackage


class TaskDependency(UUIDPrimaryKeyMixin, Base):
    """Directed predecessor -> successor dependency edge.

    Self-edges and duplicate edges are blocked at DB level; multi-hop cycle
    acyclicity is validated by the backend dependency service.
    """

    __tablename__ = "task_dependencies"
    __table_args__ = (
        CheckConstraint(
            "predecessor_work_package_id <> successor_work_package_id",
            name="no_self_dependency",
        ),
        UniqueConstraint(
            "predecessor_work_package_id",
            "successor_work_package_id",
            name="uq_task_dependency_edge",
        ),
        Index("ix_task_dependencies_predecessor_id", "predecessor_work_package_id"),
        Index("ix_task_dependencies_successor_id", "successor_work_package_id"),
    )

    predecessor_work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    successor_work_package_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("work_packages.id", ondelete="CASCADE"),
        nullable=False,
    )
    is_mandatory: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        server_default=func.now(),
    )

    predecessor: Mapped[WorkPackage] = relationship(
        foreign_keys=[predecessor_work_package_id],
        back_populates="successor_links",
    )
    successor: Mapped[WorkPackage] = relationship(
        foreign_keys=[successor_work_package_id],
        back_populates="predecessor_links",
    )
    creator: Mapped[User] = relationship(foreign_keys=[created_by])
