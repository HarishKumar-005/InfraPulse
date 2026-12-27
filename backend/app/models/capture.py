"""One scoped challenge and at most one linked evidence assessment."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UUIDPrimaryKeyMixin


class CaptureSession(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "capture_sessions"
    __table_args__ = (
        CheckConstraint("expires_at > issued_at", name="expiry"),
        CheckConstraint(
            "status IN ('ISSUED','RECEIVED','VERIFYING','VERIFIED',"
            "'REVIEW_REQUIRED','REJECTED','EXPIRED','CANCELLED')",
            name="state",
        ),
        CheckConstraint(
            "(evidence_id IS NOT NULL) = (status IN ('VERIFIED','REVIEW_REQUIRED'))", name="receipt"
        ),
    )
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    work_package_id: Mapped[UUID] = mapped_column(
        ForeignKey("work_packages.id", ondelete="CASCADE"), index=True
    )
    requirement_id: Mapped[UUID] = mapped_column(ForeignKey("evidence_requirements.id"))
    evidence_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("evidence.id", ondelete="CASCADE"), unique=True
    )
    zone_mode: Mapped[str] = mapped_column(String(8))
    zone_id: Mapped[UUID]
    zone_digest: Mapped[str] = mapped_column(String(64))
    challenge_hash: Mapped[str] = mapped_column(String(64), unique=True)
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20))
    policy: Mapped[dict[str, Any]] = mapped_column(JSON)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempt: Mapped[UUID | None]
    request_hash: Mapped[str | None] = mapped_column(String(43))
    incoming_sha256: Mapped[str | None] = mapped_column(String(64))
    verdict: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    assessment: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    timing: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(String(64))
