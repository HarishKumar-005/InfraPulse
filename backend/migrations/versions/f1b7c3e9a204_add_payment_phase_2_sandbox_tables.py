"""Add Payment Phase 2 Increment 1 sandbox-only execution tables.

Revision ID: f1b7c3e9a204
Revises: c4a9d2e6f183
Create Date: 2026-12-25 12:00:00.000000
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "f1b7c3e9a204"
down_revision: str | None = "c4a9d2e6f183"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "contractor_provider_onboardings",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("contractor_id", sa.Uuid(), nullable=False),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("external_onboarding_ref", sa.String(length=128), nullable=False),
        sa.Column("hosted_session_ref", sa.String(length=256), nullable=True),
        sa.Column("onboarding_status", sa.String(length=32), nullable=False),
        sa.Column("provider_status_code", sa.String(length=64), nullable=True),
        sa.Column("consent_reference", sa.String(length=120), nullable=True),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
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
            "onboarding_status IN ('NOT_STARTED','SESSION_CREATED','PENDING_VERIFICATION','VERIFIED','REJECTED','EXPIRED')",
            name=op.f("ck_contractor_provider_onboardings_cpo_valid_status"),
        ),
        sa.CheckConstraint(
            "is_sandbox IS true",
            name=op.f("ck_contractor_provider_onboardings_cpo_sandbox_only_inc1"),
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"],
            ["contractors.id"],
            name=op.f("fk_contractor_provider_onboardings_contractor_id_contractors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["initiated_by"],
            ["users.id"],
            name=op.f("fk_contractor_provider_onboardings_initiated_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_contractor_provider_onboardings_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_contractor_provider_onboardings")),
        sa.UniqueConstraint(
            "external_onboarding_ref",
            name=op.f("uq_contractor_provider_onboardings_external_onboarding_ref"),
        ),
    )
    op.create_index(
        "ix_cpo_project_contractor",
        "contractor_provider_onboardings",
        ["project_id", "contractor_id"],
        unique=False,
    )
    op.create_index(
        "uq_cpo_active_proj_contractor_provider",
        "contractor_provider_onboardings",
        ["project_id", "contractor_id", "provider_id"],
        unique=True,
        postgresql_where=sa.text(
            "onboarding_status IN ('SESSION_CREATED','PENDING_VERIFICATION','VERIFIED')"
        ),
    )

    op.create_table(
        "payment_instructions",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("milestone_id", sa.Uuid(), nullable=False),
        sa.Column("contractor_id", sa.Uuid(), nullable=False),
        sa.Column("onboarding_id", sa.Uuid(), nullable=False),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("payload_sha256", sa.String(length=64), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=False),
        sa.Column("execution_status", sa.String(length=32), nullable=False),
        sa.Column("provider_instruction_ref", sa.String(length=128), nullable=True),
        sa.Column("provider_status_raw", sa.String(length=64), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("is_sandbox", sa.Boolean(), nullable=False),
        sa.Column("initiated_by", sa.Uuid(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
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
        sa.CheckConstraint("amount > 0", name=op.f("ck_payment_instructions_pi_positive_amount")),
        sa.CheckConstraint(
            "currency_code = 'INR'", name=op.f("ck_payment_instructions_pi_currency_inr_only")
        ),
        sa.CheckConstraint(
            "version >= 1", name=op.f("ck_payment_instructions_pi_positive_version")
        ),
        sa.CheckConstraint(
            "is_sandbox IS true", name=op.f("ck_payment_instructions_pi_sandbox_only_inc1")
        ),
        sa.CheckConstraint(
            "execution_status IN ('INSTRUCTION_CREATED','SUBMITTED_TO_PROVIDER','PROCESSING','PROVIDER_CONFIRMED_SUCCESS','FAILED','CANCELLED','REVERSED','RECONCILIATION_REQUIRED')",
            name=op.f("ck_payment_instructions_pi_valid_execution_status"),
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"],
            ["contractors.id"],
            name=op.f("fk_payment_instructions_contractor_id_contractors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["initiated_by"],
            ["users.id"],
            name=op.f("fk_payment_instructions_initiated_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id"],
            ["payment_milestones.id"],
            name=op.f("fk_payment_instructions_milestone_id_payment_milestones"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["onboarding_id"],
            ["contractor_provider_onboardings.id"],
            name=op.f("fk_payment_instructions_onboarding_id_contractor_provider_onboardings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_instructions_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_instructions")),
        sa.UniqueConstraint("project_id", "idempotency_key", name="uq_pi_project_idempotency"),
    )
    op.create_index("ix_pi_milestone_id", "payment_instructions", ["milestone_id"], unique=False)
    op.create_index(
        "ix_pi_provider_ref",
        "payment_instructions",
        ["provider_id", "provider_instruction_ref"],
        unique=False,
    )
    op.create_index(
        "ix_pi_project_status",
        "payment_instructions",
        ["project_id", "execution_status"],
        unique=False,
    )

    op.create_table(
        "payment_execution_events",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("instruction_id", sa.Uuid(), nullable=True),
        sa.Column("onboarding_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_role_code", sa.String(length=64), nullable=True),
        sa.Column("provider_id", sa.String(length=64), nullable=True),
        sa.Column("provider_ref", sa.String(length=128), nullable=True),
        sa.Column("amount_snapshot", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "currency_code IS NULL OR currency_code = 'INR'",
            name=op.f("ck_payment_execution_events_pee_inr_only"),
        ),
        sa.CheckConstraint(
            "amount_snapshot IS NULL OR amount_snapshot > 0",
            name=op.f("ck_payment_execution_events_pee_positive_amt"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_payment_execution_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["instruction_id"],
            ["payment_instructions.id"],
            name=op.f("fk_payment_execution_events_instruction_id_payment_instructions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["onboarding_id"],
            ["contractor_provider_onboardings.id"],
            name=op.f("fk_payment_execution_events_onboarding_id_contractor_provider_onboardings"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_execution_events_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_execution_events")),
    )
    op.create_index(
        "ix_pee_project_occurred",
        "payment_execution_events",
        ["project_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        "ix_pee_instruction_occurred",
        "payment_execution_events",
        ["instruction_id", "occurred_at"],
        unique=False,
    )

    op.create_table(
        "payment_webhook_receipts",
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("provider_event_id", sa.String(length=128), nullable=False),
        sa.Column("instruction_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("body_sha256", sa.String(length=64), nullable=False),
        sa.Column("signature_verified", sa.Boolean(), nullable=False),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_status", sa.String(length=40), nullable=False),
        sa.Column("redacted_payload_json", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "processing_status IN ('RECEIVED','PROCESSED','IGNORED_DUPLICATE','IGNORED_OUT_OF_ORDER','UNRECOGNIZED_EVENT','FAILED_RETRYABLE','REJECTED_INVALID_SIGNATURE','REJECTED_EXPIRED_TIMESTAMP')",
            name=op.f("ck_payment_webhook_receipts_pwr_valid_status"),
        ),
        sa.CheckConstraint(
            "retry_count >= 0", name=op.f("ck_payment_webhook_receipts_pwr_non_neg_retries")
        ),
        sa.ForeignKeyConstraint(
            ["instruction_id"],
            ["payment_instructions.id"],
            name=op.f("fk_payment_webhook_receipts_instruction_id_payment_instructions"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_webhook_receipts")),
        sa.UniqueConstraint("provider_id", "provider_event_id", name="uq_pwr_provider_event"),
    )
    op.create_index(
        "ix_pwr_instruction_id", "payment_webhook_receipts", ["instruction_id"], unique=False
    )

    op.create_table(
        "payment_reconciliation_records",
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("report_batch_id", sa.String(length=120), nullable=False),
        sa.Column("provider_id", sa.String(length=64), nullable=False),
        sa.Column("provider_transaction_ref", sa.String(length=128), nullable=True),
        sa.Column("instruction_id", sa.Uuid(), nullable=True),
        sa.Column("milestone_id", sa.Uuid(), nullable=True),
        sa.Column("expected_amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("provider_amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=True),
        sa.Column("provider_status", sa.String(length=64), nullable=True),
        sa.Column("reconciliation_status", sa.String(length=40), nullable=False),
        sa.Column("exception_reason", sa.Text(), nullable=True),
        sa.Column(
            "matched_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("reviewed_by", sa.Uuid(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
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
            "reconciliation_status IN ('MATCHED','MISSING_PROVIDER_RECORD','DUPLICATE_PROVIDER_RECORD','AMOUNT_MISMATCH','CURRENCY_MISMATCH','UNKNOWN_REFERENCE','FAILED_OR_REVERSED','PENDING_PROVIDER','SETTLEMENT_UNREFLECTED')",
            name=op.f("ck_payment_reconciliation_records_prr_valid_status"),
        ),
        sa.CheckConstraint(
            "is_sandbox IS true",
            name=op.f("ck_payment_reconciliation_records_prr_sandbox_only_inc1"),
        ),
        sa.ForeignKeyConstraint(
            ["instruction_id"],
            ["payment_instructions.id"],
            name=op.f("fk_payment_reconciliation_records_instruction_id_payment_instructions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id"],
            ["payment_milestones.id"],
            name=op.f("fk_payment_reconciliation_records_milestone_id_payment_milestones"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_reconciliation_records_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["reviewed_by"],
            ["users.id"],
            name=op.f("fk_payment_reconciliation_records_reviewed_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_reconciliation_records")),
    )
    op.create_index(
        "ix_prr_project_batch",
        "payment_reconciliation_records",
        ["project_id", "report_batch_id"],
        unique=False,
    )
    op.create_index(
        "ix_prr_provider_txn",
        "payment_reconciliation_records",
        ["provider_id", "provider_transaction_ref"],
        unique=False,
    )
    op.create_index(
        "ix_prr_instruction_id", "payment_reconciliation_records", ["instruction_id"], unique=False
    )

    # Append-only ENABLE ALWAYS triggers on payment_execution_events
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_payment_execution_event_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'payment_execution_events is append-only and cannot be modified or deleted'
                USING ERRCODE = '42501';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_payment_exec_events_immutable
        BEFORE UPDATE OR DELETE ON public.payment_execution_events
        FOR EACH ROW
        EXECUTE FUNCTION public.prevent_payment_execution_event_mutation();
        """
    )
    op.execute(
        """
        ALTER TABLE public.payment_execution_events
        ENABLE ALWAYS TRIGGER trg_payment_exec_events_immutable;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_payment_exec_events_no_truncate
        BEFORE TRUNCATE ON public.payment_execution_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.prevent_payment_execution_event_mutation();
        """
    )
    op.execute(
        """
        ALTER TABLE public.payment_execution_events
        ENABLE ALWAYS TRIGGER trg_payment_exec_events_no_truncate;
        """
    )

    # Least-privilege runtime grants
    op.execute(
        "REVOKE ALL PRIVILEGES ON TABLE public.contractor_provider_onboardings, public.payment_instructions, public.payment_execution_events, public.payment_webhook_receipts, public.payment_reconciliation_records FROM PUBLIC, infrapulse_runtime;"
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE ON TABLE public.contractor_provider_onboardings, public.payment_instructions, public.payment_webhook_receipts, public.payment_reconciliation_records TO infrapulse_runtime;"
    )
    op.execute(
        "GRANT SELECT, INSERT ON TABLE public.payment_execution_events TO infrapulse_runtime;"
    )


def downgrade() -> None:
    bind = op.get_bind()
    for tbl in (
        "payment_reconciliation_records",
        "payment_webhook_receipts",
        "payment_execution_events",
        "payment_instructions",
        "contractor_provider_onboardings",
    ):
        count = bind.execute(sa.text(f"SELECT count(*) FROM public.{tbl}")).scalar() or 0
        if count > 0:
            raise RuntimeError(
                f"Cannot downgrade migration 'f1b7c3e9a204': {count} row(s) remain in {tbl}."
            )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_payment_exec_events_no_truncate ON public.payment_execution_events;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_payment_exec_events_immutable ON public.payment_execution_events;"
    )
    op.execute("DROP FUNCTION IF EXISTS public.prevent_payment_execution_event_mutation();")
    op.drop_index("ix_prr_instruction_id", table_name="payment_reconciliation_records")
    op.drop_index("ix_prr_provider_txn", table_name="payment_reconciliation_records")
    op.drop_index("ix_prr_project_batch", table_name="payment_reconciliation_records")
    op.drop_table("payment_reconciliation_records")
    op.drop_index("ix_pwr_instruction_id", table_name="payment_webhook_receipts")
    op.drop_table("payment_webhook_receipts")
    op.drop_index("ix_pee_instruction_occurred", table_name="payment_execution_events")
    op.drop_index("ix_pee_project_occurred", table_name="payment_execution_events")
    op.drop_table("payment_execution_events")
    op.drop_index("ix_pi_project_status", table_name="payment_instructions")
    op.drop_index("ix_pi_provider_ref", table_name="payment_instructions")
    op.drop_index("ix_pi_milestone_id", table_name="payment_instructions")
    op.drop_table("payment_instructions")
    op.drop_index(
        "uq_cpo_active_proj_contractor_provider", table_name="contractor_provider_onboardings"
    )
    op.drop_index("ix_cpo_project_contractor", table_name="contractor_provider_onboardings")
    op.drop_table("contractor_provider_onboardings")
