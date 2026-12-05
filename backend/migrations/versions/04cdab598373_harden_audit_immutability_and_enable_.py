"""harden_audit_immutability_and_enable_always

Revision ID: 04cdab598373
Revises: d062b40339ab
Create Date: 2026-12-04 23:25:27.516920

Security Policy Note on Downgrade:
    This revision replaces ``prevent_audit_events_mutation()`` to remove the
    legacy test-cleanup GUC exception unconditionally and switches both audit
    protection triggers to ``ENABLE ALWAYS`` (``tgenabled = 'A'``).
    ``downgrade()`` intentionally reverts ONLY the trigger firing mode back to
    default origin mode (``'O'``) and NEVER reintroduces the vulnerable GUC
    bypass. Any controlled administrative rollback beyond trigger firing mode
    requires an explicit DBA-reviewed SQL change procedure.
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "04cdab598373"
down_revision: str | Sequence[str] | None = "d062b40339ab"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_audit_events_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'audit_events is append-only; UPDATE operations are prohibited'
                    USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'DELETE' THEN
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
        CREATE OR REPLACE FUNCTION public.prevent_audit_events_truncate()
        RETURNS TRIGGER AS $$
        BEGIN
            RAISE EXCEPTION 'audit_events is append-only; TRUNCATE operations are prohibited'
                USING ERRCODE = '42501';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname = 'audit_events'
                  AND t.tgname = 'trg_audit_events_immutable'
                  AND NOT t.tgisinternal
            ) THEN
                CREATE TRIGGER trg_audit_events_immutable
                BEFORE UPDATE OR DELETE ON public.audit_events
                FOR EACH ROW
                EXECUTE FUNCTION public.prevent_audit_events_mutation();
            END IF;

            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger t
                JOIN pg_class c ON c.oid = t.tgrelid
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE n.nspname = 'public'
                  AND c.relname = 'audit_events'
                  AND t.tgname = 'trg_audit_events_no_truncate'
                  AND NOT t.tgisinternal
            ) THEN
                CREATE TRIGGER trg_audit_events_no_truncate
                BEFORE TRUNCATE ON public.audit_events
                FOR EACH STATEMENT
                EXECUTE FUNCTION public.prevent_audit_events_truncate();
            END IF;
        END
        $$;
        """
    )
    op.execute("ALTER TABLE public.audit_events ENABLE ALWAYS TRIGGER trg_audit_events_immutable;")
    op.execute("ALTER TABLE public.audit_events ENABLE ALWAYS TRIGGER trg_audit_events_no_truncate;")
    op.execute(
        """
        DO $$
        BEGIN
            REVOKE ALL PRIVILEGES ON TABLE public.audit_events FROM PUBLIC;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                REVOKE ALL PRIVILEGES ON TABLE public.audit_events FROM infrapulse_runtime;
                GRANT SELECT, INSERT ON TABLE public.audit_events TO infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    # Security invariant: never restore the legacy test-cleanup GUC bypass during downgrade.
    op.execute("ALTER TABLE public.audit_events ENABLE TRIGGER trg_audit_events_immutable;")
    op.execute("ALTER TABLE public.audit_events ENABLE TRIGGER trg_audit_events_no_truncate;")
