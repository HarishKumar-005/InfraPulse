"""add_ai_finding_routing_metadata_json

Revision ID: 2d9ef637df79
Revises: 4434a4cb32d8
Create Date: 2026-12-20 19:08:53.245691
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '2d9ef637df79'
down_revision: str | Sequence[str] | None = '4434a4cb32d8'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_findings",
        sa.Column(
            "routing_metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("ai_findings", "routing_metadata_json")
