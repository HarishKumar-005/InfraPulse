"""Add Phase 2 durable outbox, webhook retry/dead-letter, and reconciliation state.

Revision ID: a9d4e2f7c105
Revises: f1b7c3e9a204
Create Date: 2026-12-25 12:40:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a9d4e2f7c105"
down_revision: str | None = "f1b7c3e9a204"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Distinct reconciliation tracking on payment_instructions
    op.add_column(
        "payment_instructions",
        sa.Column(
            "reconciliation_status",
            sa.String(length=32),
            nullable=False,
            server_default="UNRECONCILED",
        ),
    )
    op.add_column(
        "payment_instructions",
        sa.Column("reconciled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payment_instructions",
        sa.Column("last_reconciliation_batch_id", sa.String(length=120), nullable=True),
    )
    op.create_check_constraint(
        "pi_valid_reconciliation_status",
        "payment_instructions",
        "reconciliation_status IN ('UNRECONCILED','MATCHED','EXCEPTION','RECONCILIATION_REQUIRED')",
    )

    # 2. Durable async retry/dead-letter columns on payment_webhook_receipts
    op.drop_constraint(
        op.f("ck_payment_webhook_receipts_pwr_valid_status"),
        "payment_webhook_receipts",
        type_="check",
    )
    op.create_check_constraint(
        "pwr_valid_status",
        "payment_webhook_receipts",
        "processing_status IN ('RECEIVED','PROCESSED','IGNORED_DUPLICATE',"
        "'IGNORED_OUT_OF_ORDER','UNRECOGNIZED_EVENT','FAILED_RETRYABLE',"
        "'DEAD_LETTER','REJECTED_INVALID_SIGNATURE','REJECTED_EXPIRED_TIMESTAMP')",
    )
    op.add_column(
        "payment_webhook_receipts",
        sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
    )
    op.add_column(
        "payment_webhook_receipts",
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payment_webhook_receipts",
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "payment_webhook_receipts",
        sa.Column("locked_by", sa.String(length=120), nullable=True),
    )
    op.create_check_constraint(
        "pwr_pos_max_attempts",
        "payment_webhook_receipts",
        "max_attempts >= 1",
    )
    op.create_index(
        "ix_pwr_claimable",
        "payment_webhook_receipts",
        ["processing_status", "next_retry_at"],
        unique=False,
    )

    # 3. Transactional outbox table for durable instruction submission
    op.create_table(
        "payment_execution_outbox",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("instruction_id", sa.Uuid(), nullable=False),
        sa.Column("job_type", sa.String(length=48), nullable=False),
        sa.Column("job_status", sa.String(length=24), nullable=False),
        sa.Column("simulation_directive", sa.String(length=48), nullable=True),
        sa.Column("attempt_count", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("locked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("locked_by", sa.String(length=120), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("correlation_id", sa.String(length=128), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_sandbox", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "job_status IN ('PENDING','PROCESSING','RETRY_SCHEDULED','SUCCEEDED','DEAD_LETTER')",
            name=op.f("ck_payment_execution_outbox_peo_valid_status"),
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name=op.f("ck_payment_execution_outbox_peo_non_neg_attempts"),
        ),
        sa.CheckConstraint(
            "max_attempts >= 1",
            name=op.f("ck_payment_execution_outbox_peo_pos_max_attempts"),
        ),
        sa.CheckConstraint(
            "is_sandbox IS true",
            name=op.f("ck_payment_execution_outbox_peo_sandbox_only"),
        ),
        sa.ForeignKeyConstraint(
            ["instruction_id"],
            ["payment_instructions.id"],
            name=op.f("fk_payment_execution_outbox_instruction_id_payment_instructions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_execution_outbox_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_execution_outbox")),
        sa.UniqueConstraint("instruction_id", "job_type", name="uq_peo_instruction_job_type"),
    )
    op.create_index(
        "ix_peo_claimable",
        "payment_execution_outbox",
        ["job_status", "next_attempt_at"],
        unique=False,
    )
    op.create_index(
        "ix_peo_project_id",
        "payment_execution_outbox",
        ["project_id"],
        unique=False,
    )
    op.execute(
        "REVOKE ALL PRIVILEGES ON TABLE public.payment_execution_outbox "
        "FROM PUBLIC, infrapulse_runtime;"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.payment_execution_outbox "
        "TO infrapulse_runtime;"
    )


def downgrade() -> None:
    bind = op.get_bind()
    cnt = bind.execute(sa.text("SELECT count(*) FROM public.payment_execution_outbox")).scalar() or 0
    if cnt > 0:
        raise RuntimeError(
            f"Cannot downgrade migration 'a9d4e2f7c105': {cnt} row(s) remain in "
            "payment_execution_outbox."
        )
    op.drop_index("ix_peo_project_id", table_name="payment_execution_outbox")
    op.drop_index("ix_peo_claimable", table_name="payment_execution_outbox")
    op.drop_table("payment_execution_outbox")

    op.drop_index("ix_pwr_claimable", table_name="payment_webhook_receipts")
    op.drop_constraint(
        op.f("ck_payment_webhook_receipts_pwr_pos_max_attempts"),
        "payment_webhook_receipts",
        type_="check",
    )
    op.drop_column("payment_webhook_receipts", "locked_by")
    op.drop_column("payment_webhook_receipts", "locked_at")
    op.drop_column("payment_webhook_receipts", "next_retry_at")
    op.drop_column("payment_webhook_receipts", "max_attempts")
    op.drop_constraint(
        op.f("ck_payment_webhook_receipts_pwr_valid_status"),
        "payment_webhook_receipts",
        type_="check",
    )
    op.create_check_constraint(
        "pwr_valid_status",
        "payment_webhook_receipts",
        "processing_status IN ('RECEIVED','PROCESSED','IGNORED_DUPLICATE',"
        "'IGNORED_OUT_OF_ORDER','UNRECOGNIZED_EVENT','FAILED_RETRYABLE',"
        "'REJECTED_INVALID_SIGNATURE','REJECTED_EXPIRED_TIMESTAMP')",
    )

    op.drop_constraint(
        op.f("ck_payment_instructions_pi_valid_reconciliation_status"),
        "payment_instructions",
        type_="check",
    )
    op.drop_column("payment_instructions", "last_reconciliation_batch_id")
    op.drop_column("payment_instructions", "reconciled_at")
    op.drop_column("payment_instructions", "reconciliation_status")
