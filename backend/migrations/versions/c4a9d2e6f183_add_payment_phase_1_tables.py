"""add_payment_phase_1_tables

Revision ID: c4a9d2e6f183
Revises: 8f3c1e7a2b94
Create Date: 2026-12-25 16:05:00.000000

Additive Migration B for Payment Phase 1 (Increment 2):
- Creates ``payment_milestones``, ``payment_milestone_work_packages``, and
  ``payment_authorization_events`` with INR-only monetary checks, maker-checker
  separation, mandatory active-link uniqueness, and ON DELETE RESTRICT FKs.
- Installs ENABLE ALWAYS append-only immutability and truncate triggers on
  ``payment_authorization_events`` (SQLSTATE 42501).
- Grants least-privilege privileges to ``infrapulse_runtime`` when present:
  SELECT/INSERT/UPDATE on milestones & associations, SELECT/INSERT only on
  authorization events (no DELETE/TRUNCATE).
- Preserves ``spatial_ref_sys`` and all historical migrations untouched.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c4a9d2e6f183"
down_revision: str | Sequence[str] | None = "8f3c1e7a2b94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "payment_milestones",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("project_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("contractor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("milestone_code", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("contract_reference", sa.String(length=120), nullable=True),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("currency_code", sa.CHAR(length=3), nullable=True),
        sa.Column(
            "status",
            sa.String(length=32),
            server_default="PENDING",
            nullable=False,
        ),
        sa.Column(
            "hold_reason_codes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "hold_details_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "manual_hold_active",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("manual_hold_reason", sa.Text(), nullable=True),
        sa.Column("manual_hold_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("manual_hold_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "contractual_conditions_met",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("contractual_verified_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("contractual_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("contractual_verification_notes", sa.Text(), nullable=True),
        sa.Column("last_evaluated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requested_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("request_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("request_payload_hash", sa.CHAR(length=64), nullable=True),
        sa.Column("authorized_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("authorized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("authorize_idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("authorize_payload_hash", sa.CHAR(length=64), nullable=True),
        sa.Column(
            "geofence_warning_acknowledged",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "geofence_warning_acknowledged_by", sa.Uuid(as_uuid=True), nullable=True
        ),
        sa.Column(
            "geofence_warning_acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
        sa.Column("cancelled_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name=op.f("ck_payment_milestones_valid_pm_status"),
        ),
        sa.CheckConstraint(
            "amount IS NULL OR amount > 0",
            name=op.f("ck_payment_milestones_positive_pm_amount"),
        ),
        sa.CheckConstraint(
            "currency_code IS NULL OR currency_code = 'INR'",
            name=op.f("ck_payment_milestones_pm_currency_inr_only"),
        ),
        sa.CheckConstraint(
            "(amount IS NULL AND currency_code IS NULL) "
            "OR (amount IS NOT NULL AND currency_code IS NOT NULL)",
            name=op.f("ck_payment_milestones_pm_amount_currency_paired"),
        ),
        sa.CheckConstraint(
            "authorized_by IS NULL OR requested_by IS NULL OR authorized_by <> requested_by",
            name=op.f("ck_payment_milestones_pm_maker_checker_distinct"),
        ),
        sa.CheckConstraint(
            "version >= 1",
            name=op.f("ck_payment_milestones_pm_positive_version"),
        ),
        sa.CheckConstraint(
            "status <> 'CANCELLED' "
            "OR (cancellation_reason IS NOT NULL AND length(btrim(cancellation_reason)) > 0)",
            name=op.f("ck_payment_milestones_pm_cancelled_reason_required"),
        ),
        sa.CheckConstraint(
            "(manual_hold_active IS false AND manual_hold_reason IS NULL "
            "AND manual_hold_by IS NULL AND manual_hold_at IS NULL) "
            "OR (manual_hold_active IS true AND manual_hold_reason IS NOT NULL "
            "AND length(btrim(manual_hold_reason)) > 0 "
            "AND manual_hold_by IS NOT NULL AND manual_hold_at IS NOT NULL)",
            name=op.f("ck_payment_milestones_pm_manual_hold_consistency"),
        ),
        sa.CheckConstraint(
            "(geofence_warning_acknowledged IS false "
            "AND geofence_warning_acknowledged_by IS NULL "
            "AND geofence_warning_acknowledged_at IS NULL) "
            "OR (geofence_warning_acknowledged IS true "
            "AND geofence_warning_acknowledged_by IS NOT NULL "
            "AND geofence_warning_acknowledged_at IS NOT NULL)",
            name=op.f("ck_payment_milestones_pm_geofence_ack_consistency"),
        ),
        sa.ForeignKeyConstraint(
            ["authorized_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_authorized_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["cancelled_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_cancelled_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"],
            ["contractors.id"],
            name=op.f("fk_payment_milestones_contractor_id_contractors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["contractual_verified_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_contractual_verified_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["geofence_warning_acknowledged_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_geofence_warning_acknowledged_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["manual_hold_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_manual_hold_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_milestones_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by"],
            ["users.id"],
            name=op.f("fk_payment_milestones_requested_by_users"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_milestones")),
    )
    op.create_index(
        "ix_payment_milestones_project_id",
        "payment_milestones",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_milestones_contractor_id",
        "payment_milestones",
        ["contractor_id"],
        unique=False,
    )
    op.create_index(
        "ix_payment_milestones_status",
        "payment_milestones",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_payment_milestones_project_status",
        "payment_milestones",
        ["project_id", "status"],
        unique=False,
    )
    op.create_index(
        "uq_payment_milestones_project_code_lower",
        "payment_milestones",
        ["project_id", sa.text("lower(milestone_code)")],
        unique=True,
    )
    op.create_index(
        "uq_payment_milestones_project_req_idem",
        "payment_milestones",
        ["project_id", "request_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("request_idempotency_key IS NOT NULL"),
    )
    op.create_index(
        "uq_payment_milestones_project_auth_idem",
        "payment_milestones",
        ["project_id", "authorize_idempotency_key"],
        unique=True,
        postgresql_where=sa.text("authorize_idempotency_key IS NOT NULL"),
    )

    op.create_table(
        "payment_milestone_work_packages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("milestone_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("project_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("contractor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("work_package_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "is_mandatory",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("accepted_decision_id_snapshot", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column(
            "accepted_submission_id_snapshot", sa.Uuid(as_uuid=True), nullable=True
        ),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "is_mandatory IS true",
            name=op.f("ck_payment_milestone_work_packages_pmwp_mandatory_only"),
        ),
        sa.ForeignKeyConstraint(
            ["accepted_decision_id_snapshot"],
            ["human_decisions.id"],
            name="fk_pmwp_acc_decision",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["accepted_submission_id_snapshot"],
            ["evidence_submissions.id"],
            name="fk_pmwp_acc_submission",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["contractor_id"],
            ["contractors.id"],
            name=op.f("fk_payment_milestone_work_packages_contractor_id_contractors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_payment_milestone_work_packages_created_by_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id"],
            ["payment_milestones.id"],
            name="fk_pmwp_milestone",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_milestone_work_packages_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["work_package_id"],
            ["work_packages.id"],
            name="fk_pmwp_work_package",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_milestone_work_packages")),
        sa.UniqueConstraint(
            "milestone_id",
            "work_package_id",
            name="uq_pmwp_milestone_wp",
        ),
    )
    op.create_index(
        "uq_pmwp_active_work_package",
        "payment_milestone_work_packages",
        ["work_package_id"],
        unique=True,
        postgresql_where=sa.text("is_active IS true"),
    )
    op.create_index(
        "ix_pmwp_milestone_id",
        "payment_milestone_work_packages",
        ["milestone_id"],
        unique=False,
    )
    op.create_index(
        "ix_pmwp_project_id",
        "payment_milestone_work_packages",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_pmwp_contractor_id",
        "payment_milestone_work_packages",
        ["contractor_id"],
        unique=False,
    )
    op.create_index(
        "ix_pmwp_work_package_id",
        "payment_milestone_work_packages",
        ["work_package_id"],
        unique=False,
    )

    op.create_table(
        "payment_authorization_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("milestone_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("project_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("actor_role_code", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("amount_snapshot", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("currency_code_snapshot", sa.CHAR(length=3), nullable=True),
        sa.Column("contract_reference_snapshot", sa.String(length=120), nullable=True),
        sa.Column(
            "hold_reason_codes_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("previous_manual_hold_active", sa.Boolean(), nullable=True),
        sa.Column("new_manual_hold_active", sa.Boolean(), nullable=True),
        sa.Column(
            "geofence_warning_acknowledged",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "geofence_warning_acknowledged_by", sa.Uuid(as_uuid=True), nullable=True
        ),
        sa.Column(
            "geofence_warning_acknowledged_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "geofence_advisory_summary_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.CheckConstraint(
            "event_type IN ("
            "'MILESTONE_CREATED', 'MILESTONE_UPDATED', "
            "'WORK_PACKAGE_LINKED', 'WORK_PACKAGE_UNLINKED', "
            "'CONTRACTUAL_VERIFIED', 'ELIGIBILITY_EVALUATED', "
            "'PAYMENT_MANUAL_HOLD_APPLIED', 'PAYMENT_MANUAL_HOLD_CLEARED', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZATION_BLOCKED_HELD', "
            "'MILESTONE_AUTHORIZED', 'MILESTONE_CANCELLED'"
            ")",
            name=op.f("ck_payment_authorization_events_valid_pae_event_type"),
        ),
        sa.CheckConstraint(
            "new_status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name=op.f("ck_payment_authorization_events_pae_valid_new_status"),
        ),
        sa.CheckConstraint(
            "previous_status IS NULL OR previous_status IN ('PENDING', 'HELD', 'ELIGIBLE', "
            "'AUTHORIZATION_REQUESTED', 'AUTHORIZED', 'CANCELLED')",
            name=op.f("ck_payment_authorization_events_pae_valid_prev_status"),
        ),
        sa.CheckConstraint(
            "amount_snapshot IS NULL OR amount_snapshot > 0",
            name=op.f("ck_payment_authorization_events_pae_positive_amount"),
        ),
        sa.CheckConstraint(
            "currency_code_snapshot IS NULL OR currency_code_snapshot = 'INR'",
            name=op.f("ck_payment_authorization_events_pae_currency_inr_only"),
        ),
        sa.CheckConstraint(
            "(amount_snapshot IS NULL AND currency_code_snapshot IS NULL) "
            "OR (amount_snapshot IS NOT NULL AND currency_code_snapshot IS NOT NULL)",
            name=op.f("ck_payment_authorization_events_pae_amt_curr_paired"),
        ),
        sa.CheckConstraint(
            "(geofence_warning_acknowledged IS false "
            "AND geofence_warning_acknowledged_by IS NULL "
            "AND geofence_warning_acknowledged_at IS NULL) "
            "OR (geofence_warning_acknowledged IS true "
            "AND geofence_warning_acknowledged_by IS NOT NULL "
            "AND geofence_warning_acknowledged_at IS NOT NULL)",
            name=op.f("ck_payment_authorization_events_pae_geofence_ack_valid"),
        ),
        sa.CheckConstraint(
            "event_type NOT IN ('PAYMENT_MANUAL_HOLD_APPLIED', "
            "'PAYMENT_MANUAL_HOLD_CLEARED', 'MILESTONE_CANCELLED') "
            "OR (notes IS NOT NULL AND length(btrim(notes)) > 0)",
            name=op.f("ck_payment_authorization_events_pae_reason_req_hold_cancel"),
        ),
        sa.CheckConstraint(
            "(event_type <> 'PAYMENT_MANUAL_HOLD_APPLIED' "
            "OR (previous_manual_hold_active IS false AND new_manual_hold_active IS true)) "
            "AND (event_type <> 'PAYMENT_MANUAL_HOLD_CLEARED' "
            "OR (previous_manual_hold_active IS true AND new_manual_hold_active IS false))",
            name=op.f("ck_payment_authorization_events_pae_hold_transition_flags"),
        ),
        sa.ForeignKeyConstraint(
            ["actor_user_id"],
            ["users.id"],
            name=op.f("fk_payment_authorization_events_actor_user_id_users"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["geofence_warning_acknowledged_by"],
            ["users.id"],
            name="fk_pae_geofence_ack_by",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["milestone_id"],
            ["payment_milestones.id"],
            name=op.f("fk_payment_authorization_events_milestone_id_payment_milestones"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_payment_authorization_events_project_id_projects"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_payment_authorization_events")),
    )
    op.create_index(
        "ix_pae_milestone_id",
        "payment_authorization_events",
        ["milestone_id"],
        unique=False,
    )
    op.create_index(
        "ix_pae_project_id",
        "payment_authorization_events",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_pae_milestone_occurred",
        "payment_authorization_events",
        ["milestone_id", "occurred_at", "id"],
        unique=False,
    )
    op.create_index(
        "ix_pae_event_type",
        "payment_authorization_events",
        ["event_type"],
        unique=False,
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_payment_auth_events_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION
                    'payment_authorization_events is append-only; UPDATE operations are prohibited'
                    USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION
                    'payment_authorization_events is append-only; DELETE operations are prohibited'
                    USING ERRCODE = '42501';
            END IF;
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_payment_auth_events_truncate()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION
                'payment_authorization_events is append-only; TRUNCATE operations are prohibited'
                USING ERRCODE = '42501';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_payment_auth_events_immutable
        BEFORE UPDATE OR DELETE ON public.payment_authorization_events
        FOR EACH ROW
        EXECUTE FUNCTION public.prevent_payment_auth_events_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_payment_auth_events_no_truncate
        BEFORE TRUNCATE ON public.payment_authorization_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION public.prevent_payment_auth_events_truncate();
        """
    )
    op.execute(
        "ALTER TABLE public.payment_authorization_events "
        "ENABLE ALWAYS TRIGGER trg_payment_auth_events_immutable;"
    )
    op.execute(
        "ALTER TABLE public.payment_authorization_events "
        "ENABLE ALWAYS TRIGGER trg_payment_auth_events_no_truncate;"
    )

    op.execute(
        """
        DO $$
        BEGIN
            REVOKE ALL PRIVILEGES ON TABLE public.payment_milestones FROM PUBLIC;
            REVOKE ALL PRIVILEGES ON TABLE public.payment_milestone_work_packages FROM PUBLIC;
            REVOKE ALL PRIVILEGES ON TABLE public.payment_authorization_events FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                REVOKE ALL PRIVILEGES ON TABLE public.payment_milestones FROM infrapulse_runtime;
                GRANT SELECT, INSERT, UPDATE ON TABLE public.payment_milestones
                    TO infrapulse_runtime;
                REVOKE ALL PRIVILEGES ON TABLE public.payment_milestone_work_packages
                    FROM infrapulse_runtime;
                GRANT SELECT, INSERT, UPDATE ON TABLE public.payment_milestone_work_packages
                    TO infrapulse_runtime;
                REVOKE ALL PRIVILEGES ON TABLE public.payment_authorization_events
                    FROM infrapulse_runtime;
                GRANT SELECT, INSERT ON TABLE public.payment_authorization_events
                    TO infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    bind = op.get_bind()
    for tbl in (
        "payment_authorization_events",
        "payment_milestone_work_packages",
        "payment_milestones",
    ):
        row_count = int(
            bind.execute(sa.text(f"SELECT COUNT(*) FROM public.{tbl}")).scalar_one()
        )
        if row_count > 0:
            raise RuntimeError(
                "Cannot downgrade migration 'c4a9d2e6f183': "
                f"{row_count} row(s) still exist in public.{tbl}."
            )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_payment_auth_events_no_truncate "
        "ON public.payment_authorization_events;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_payment_auth_events_immutable "
        "ON public.payment_authorization_events;"
    )
    op.execute("DROP FUNCTION IF EXISTS public.prevent_payment_auth_events_truncate();")
    op.execute("DROP FUNCTION IF EXISTS public.prevent_payment_auth_events_mutation();")

    op.drop_index("ix_pae_event_type", table_name="payment_authorization_events")
    op.drop_index("ix_pae_milestone_occurred", table_name="payment_authorization_events")
    op.drop_index("ix_pae_project_id", table_name="payment_authorization_events")
    op.drop_index("ix_pae_milestone_id", table_name="payment_authorization_events")
    op.drop_table("payment_authorization_events")

    op.drop_index("ix_pmwp_work_package_id", table_name="payment_milestone_work_packages")
    op.drop_index("ix_pmwp_contractor_id", table_name="payment_milestone_work_packages")
    op.drop_index("ix_pmwp_project_id", table_name="payment_milestone_work_packages")
    op.drop_index("ix_pmwp_milestone_id", table_name="payment_milestone_work_packages")
    op.drop_index(
        "uq_pmwp_active_work_package", table_name="payment_milestone_work_packages"
    )
    op.drop_table("payment_milestone_work_packages")

    op.drop_index(
        "uq_payment_milestones_project_auth_idem", table_name="payment_milestones"
    )
    op.drop_index(
        "uq_payment_milestones_project_req_idem", table_name="payment_milestones"
    )
    op.drop_index(
        "uq_payment_milestones_project_code_lower", table_name="payment_milestones"
    )
    op.drop_index("ix_payment_milestones_project_status", table_name="payment_milestones")
    op.drop_index("ix_payment_milestones_status", table_name="payment_milestones")
    op.drop_index("ix_payment_milestones_contractor_id", table_name="payment_milestones")
    op.drop_index("ix_payment_milestones_project_id", table_name="payment_milestones")
    op.drop_table("payment_milestones")
