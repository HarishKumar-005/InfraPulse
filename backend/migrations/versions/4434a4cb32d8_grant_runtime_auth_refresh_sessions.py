"""grant_runtime_auth_refresh_sessions

Revision ID: 4434a4cb32d8
Revises: 51a6456075ac
Create Date: 2026-12-19 00:33:45.529516
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '4434a4cb32d8'
down_revision: str | Sequence[str] | None = '51a6456075ac'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLE public.auth_refresh_sessions
                TO infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                REVOKE SELECT, INSERT, UPDATE, DELETE
                ON TABLE public.auth_refresh_sessions
                FROM infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )
