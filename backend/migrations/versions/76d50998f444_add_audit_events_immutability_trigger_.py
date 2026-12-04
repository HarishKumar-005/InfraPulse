"""add_audit_events_immutability_trigger_and_index

Revision ID: 76d50998f444
Revises: 25bf27307a0e
Create Date: 2026-12-04 20:09:08.850368
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "76d50998f444"
down_revision: str | Sequence[str] | None = "25bf27307a0e"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_audit_events_project_occurred_id",
        "audit_events",
        ["project_id", "occurred_at", "id"],
        unique=False,
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_audit_events_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'audit_events is append-only; UPDATE operations are prohibited'
                    USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'DELETE' THEN
                IF current_setting('infrapulse.allow_test_audit_cleanup', true) = 'on' THEN
                    RETURN OLD;
                END IF;
                RAISE EXCEPTION 'audit_events is append-only; DELETE operations are prohibited'
                    USING ERRCODE = '42501';
            END IF;
            RETURN NULL;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_events_immutable
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW
        EXECUTE FUNCTION prevent_audit_events_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;")
    op.execute("DROP FUNCTION IF EXISTS prevent_audit_events_mutation();")
    op.drop_index("ix_audit_events_project_occurred_id", table_name="audit_events")
