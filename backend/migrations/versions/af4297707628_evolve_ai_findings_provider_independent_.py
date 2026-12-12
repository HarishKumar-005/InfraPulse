"""evolve_ai_findings_provider_independent_columns

Revision ID: af4297707628
Revises: 1d3d5454f0cd
Create Date: 2026-12-10 15:14:57.725804
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'af4297707628'
down_revision: str | Sequence[str] | None = '1d3d5454f0cd'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('ai_findings', sa.Column('provider_id', sa.String(length=128), nullable=True))
    op.add_column('ai_findings', sa.Column('policy_version', sa.String(length=64), nullable=True))
    op.add_column('ai_findings', sa.Column('prompt_version', sa.String(length=64), nullable=True))
    op.add_column('ai_findings', sa.Column('evaluation_sequence', sa.Integer(), nullable=True))
    op.add_column('ai_findings', sa.Column('request_id', sa.String(length=128), nullable=True))
    op.add_column('ai_findings', sa.Column('evidence_sha256', sa.String(length=64), nullable=True))
    op.add_column(
        'ai_findings',
        sa.Column('criterion_findings_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column('ai_findings', sa.Column('latency_ms', sa.Integer(), nullable=True))
    op.add_column(
        'ai_findings',
        sa.Column('usage_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.create_check_constraint(
        op.f('ck_ai_findings_positive_ai_finding_evaluation_sequence'),
        'ai_findings',
        'evaluation_sequence IS NULL OR evaluation_sequence >= 1',
    )
    op.create_check_constraint(
        op.f('ck_ai_findings_non_negative_ai_finding_latency_ms'),
        'ai_findings',
        'latency_ms IS NULL OR latency_ms >= 0',
    )
    op.create_check_constraint(
        op.f('ck_ai_findings_valid_ai_finding_evidence_sha256_length'),
        'ai_findings',
        'evidence_sha256 IS NULL OR char_length(evidence_sha256) = 64',
    )
    op.create_index(
        'ix_ai_findings_evidence_seq',
        'ai_findings',
        ['evidence_id', 'evaluation_sequence'],
        unique=False,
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
    op.drop_index('ix_ai_findings_evidence_seq', table_name='ai_findings')
    op.drop_constraint(
        op.f('ck_ai_findings_valid_ai_finding_evidence_sha256_length'),
        'ai_findings',
        type_='check',
    )
    op.drop_constraint(
        op.f('ck_ai_findings_non_negative_ai_finding_latency_ms'),
        'ai_findings',
        type_='check',
    )
    op.drop_constraint(
        op.f('ck_ai_findings_positive_ai_finding_evaluation_sequence'),
        'ai_findings',
        type_='check',
    )
    op.drop_column('ai_findings', 'usage_json')
    op.drop_column('ai_findings', 'latency_ms')
    op.drop_column('ai_findings', 'criterion_findings_json')
    op.drop_column('ai_findings', 'evidence_sha256')
    op.drop_column('ai_findings', 'request_id')
    op.drop_column('ai_findings', 'evaluation_sequence')
    op.drop_column('ai_findings', 'prompt_version')
    op.drop_column('ai_findings', 'policy_version')
    op.drop_column('ai_findings', 'provider_id')
