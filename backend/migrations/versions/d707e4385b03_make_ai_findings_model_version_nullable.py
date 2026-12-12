"""make ai_findings model_version nullable

Revision ID: d707e4385b03
Revises: af4297707628
Create Date: 2026-12-10 21:29:15.791499
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'd707e4385b03'
down_revision: str | Sequence[str] | None = 'af4297707628'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        'ai_findings',
        'model_version',
        existing_type=sa.String(length=64),
        nullable=True,
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLE public.ai_findings
                TO infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )


def downgrade() -> None:
    op.execute("UPDATE ai_findings SET model_version = 'unreported' WHERE model_version IS NULL")
    op.alter_column(
        'ai_findings',
        'model_version',
        existing_type=sa.String(length=64),
        nullable=False,
    )
