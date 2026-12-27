"""field_capture

Revision ID: b6fc47a92061
Revises: a9d4e2f7c105
Create Date: 2026-12-27 00:10:41.624616
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b6fc47a92061"
down_revision: str | Sequence[str] | None = "a9d4e2f7c105"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "capture_sessions",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("work_package_id", sa.Uuid(), nullable=False),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("zone_mode", sa.String(length=8), nullable=False),
        sa.Column("zone_id", sa.Uuid(), nullable=False),
        sa.Column("zone_digest", sa.String(length=64), nullable=False),
        sa.Column("challenge_hash", sa.String(length=64), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("policy", sa.JSON(), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempt", sa.Uuid(), nullable=True),
        sa.Column("request_hash", sa.String(length=43), nullable=True),
        sa.Column("incoming_sha256", sa.String(length=64), nullable=True),
        sa.Column("verdict", sa.JSON(), nullable=True),
        sa.Column("assessment", sa.JSON(), nullable=True),
        sa.Column("timing", sa.JSON(), nullable=True),
        sa.Column("reason", sa.String(length=64), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "(evidence_id IS NOT NULL) = (status IN ('VERIFIED','REVIEW_REQUIRED'))",
            name=op.f("ck_capture_sessions_receipt"),
        ),
        sa.CheckConstraint(
            "status IN ('ISSUED','RECEIVED','VERIFYING','VERIFIED','REVIEW_REQUIRED','REJECTED','EXPIRED','CANCELLED')",
            name=op.f("ck_capture_sessions_state"),
        ),
        sa.CheckConstraint("expires_at > issued_at", name=op.f("ck_capture_sessions_expiry")),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["evidence.id"],
            name=op.f("fk_capture_sessions_evidence_id_evidence"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"], ["projects.id"], name=op.f("fk_capture_sessions_project_id_projects")
        ),
        sa.ForeignKeyConstraint(
            ["requirement_id"],
            ["evidence_requirements.id"],
            name=op.f("fk_capture_sessions_requirement_id_evidence_requirements"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_capture_sessions_user_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["work_package_id"],
            ["work_packages.id"],
            name=op.f("fk_capture_sessions_work_package_id_work_packages"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_capture_sessions")),
        sa.UniqueConstraint("challenge_hash", name=op.f("uq_capture_sessions_challenge_hash")),
        sa.UniqueConstraint("evidence_id", name=op.f("uq_capture_sessions_evidence_id")),
    )
    op.create_index(
        op.f("ix_capture_sessions_expires_at"), "capture_sessions", ["expires_at"], unique=False
    )
    op.create_index(
        op.f("ix_capture_sessions_work_package_id"),
        "capture_sessions",
        ["work_package_id"],
        unique=False,
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON capture_sessions TO infrapulse_runtime")


def downgrade() -> None:
    op.drop_index(op.f("ix_capture_sessions_work_package_id"), table_name="capture_sessions")
    op.drop_index(op.f("ix_capture_sessions_expires_at"), table_name="capture_sessions")
    op.drop_table("capture_sessions")
