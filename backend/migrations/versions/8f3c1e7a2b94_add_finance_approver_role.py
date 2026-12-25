"""add_finance_approver_role

Revision ID: 8f3c1e7a2b94
Revises: 2d9ef637df79
Create Date: 2026-12-25 15:25:00.000000
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "8f3c1e7a2b94"
down_revision: str | Sequence[str] | None = "2d9ef637df79"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FINANCE_APPROVER_ROLE_ID = uuid.uuid5(
    uuid.NAMESPACE_DNS,
    "infrapulse.role.FINANCE_APPROVER",
)

_PREVIOUS_ROLE_CHECK = (
    "code IN ('PROJECT_ADMINISTRATOR', 'CONTRACTOR_SUPERVISOR', "
    "'FIELD_ENGINEER', 'QUALITY_INSPECTOR')"
)
_NEW_ROLE_CHECK = (
    "code IN ('PROJECT_ADMINISTRATOR', 'CONTRACTOR_SUPERVISOR', "
    "'FIELD_ENGINEER', 'QUALITY_INSPECTOR', 'FINANCE_APPROVER')"
)


def upgrade() -> None:
    op.drop_constraint(op.f("ck_roles_valid_role_code"), "roles", type_="check")
    op.create_check_constraint(
        "valid_role_code",
        "roles",
        _NEW_ROLE_CHECK,
    )
    op.execute(
        sa.text(
            "INSERT INTO public.roles (id, code, name, description) "
            "VALUES (:id, :code, :name, :description) "
            "ON CONFLICT (code) DO NOTHING"
        ).bindparams(
            id=FINANCE_APPROVER_ROLE_ID,
            code="FINANCE_APPROVER",
            name="Finance Approver",
            description=(
                "Project-scoped financial authorization reviewer "
                "(non-custodial, separate from QA and contractors)."
            ),
        )
    )


def downgrade() -> None:
    bind = op.get_bind()
    ref_count = bind.execute(
        sa.text(
            "SELECT COUNT(*) FROM public.user_project_roles upr "
            "JOIN public.roles r ON r.id = upr.role_id "
            "WHERE r.code = 'FINANCE_APPROVER'"
        )
    ).scalar_one()
    if int(ref_count) > 0:
        raise RuntimeError(
            "Cannot downgrade migration '8f3c1e7a2b94': "
            f"{ref_count} user_project_roles row(s) still reference FINANCE_APPROVER."
        )

    op.execute(sa.text("DELETE FROM public.roles WHERE code = 'FINANCE_APPROVER'"))
    op.drop_constraint(op.f("ck_roles_valid_role_code"), "roles", type_="check")
    op.create_check_constraint(
        "valid_role_code",
        "roles",
        _PREVIOUS_ROLE_CHECK,
    )
