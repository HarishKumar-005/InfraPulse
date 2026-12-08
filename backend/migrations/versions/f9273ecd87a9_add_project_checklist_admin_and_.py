"""add_project_checklist_admin_and_snapshots

Revision ID: f9273ecd87a9
Revises: 04cdab598373
Create Date: 2026-12-08 20:32:13.424551
"""
from __future__ import annotations

import uuid
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

BASELINE_SEED_IDS: dict[tuple[str, str], uuid.UUID] = {
    ("ROAD_CUTTING", "TRENCH_MARKOUT"): uuid.uuid5(
        uuid.NAMESPACE_DNS, "infrapulse.evidence_req.ROAD_CUTTING.TRENCH_MARKOUT"
    ),
    ("ROAD_CUTTING", "ACTIVE_EXCAVATION_SAFETY"): uuid.uuid5(
        uuid.NAMESPACE_DNS,
        "infrapulse.evidence_req.ROAD_CUTTING.ACTIVE_EXCAVATION_SAFETY",
    ),
    ("ROAD_CUTTING", "TRENCH_COMPLETION"): uuid.uuid5(
        uuid.NAMESPACE_DNS, "infrapulse.evidence_req.ROAD_CUTTING.TRENCH_COMPLETION"
    ),
    ("UNDERGROUND_CABLE_INSTALLATION", "TRENCH_BEDDING"): uuid.uuid5(
        uuid.NAMESPACE_DNS,
        "infrapulse.evidence_req.UNDERGROUND_CABLE_INSTALLATION.TRENCH_BEDDING",
    ),
    ("UNDERGROUND_CABLE_INSTALLATION", "CONDUIT_PLACEMENT"): uuid.uuid5(
        uuid.NAMESPACE_DNS,
        "infrapulse.evidence_req.UNDERGROUND_CABLE_INSTALLATION.CONDUIT_PLACEMENT",
    ),
    ("UNDERGROUND_CABLE_INSTALLATION", "WARNING_TAPE_LAYER"): uuid.uuid5(
        uuid.NAMESPACE_DNS,
        "infrapulse.evidence_req.UNDERGROUND_CABLE_INSTALLATION.WARNING_TAPE_LAYER",
    ),
}

_NEW_BASELINE_SPECS: tuple[tuple[str, str, str, str, str, int], ...] = (
    (
        "ROAD_CUTTING",
        "TRENCH_MARKOUT",
        "Pre-Cut Corridor Markout",
        "Confirms painted/chalked trench alignment, utilities clearance markings, and baseline pavement edges prior to cutting.",
        "Capture from 3-5 m along the corridor axis showing the full painted cut outline, curb landmarks, and surface condition before saw cutting.",
        1,
    ),
    (
        "ROAD_CUTTING",
        "ACTIVE_EXCAVATION_SAFETY",
        "Active Excavation & Shoring Safety",
        "Verifies trench shoring or benching, spoil-pile setback clearance, and active pedestrian/traffic perimeter barriers.",
        "Stand safely outside the barricade and capture an angled view showing trench walls/supports, spoil pile set back >= 1 m, and safety fencing.",
        2,
    ),
    (
        "ROAD_CUTTING",
        "TRENCH_COMPLETION",
        "Completed Trench Depth & Geometry",
        "Documents finished trench depth, clean vertical sidewalls, and cleared subgrade ready for bedding.",
        "Photograph down into the excavated trench with a visible depth gauge or measuring staff confirming target cut depth and clean floor.",
        3,
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "TRENCH_BEDDING",
        "Compacted Sand & Bedding Layer",
        "Confirms uniform compacted protective sand or aggregate bedding at the bottom of the trench prior to conduit lay.",
        "Shoot vertically into the open trench floor showing smooth, level compacted bedding free of sharp rocks or standing water.",
        1,
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "CONDUIT_PLACEMENT",
        "Conduit Placement & Coupler Alignment",
        "Verifies conduit spacing, joint couplers, bend radius, and secure cable seating across the trench span.",
        "Capture along the trench axis showing parallel conduits, spacers, couplers, and seated cables before initial cover backfill.",
        2,
    ),
    (
        "UNDERGROUND_CABLE_INSTALLATION",
        "WARNING_TAPE_LAYER",
        "Buried Warning Tape Layer",
        "Confirms continuous high-visibility underground utility warning tape installed above the protected conduit run.",
        "Stand at trench shoulder after initial cover fill and capture bright continuous warning tape centered directly above the conduit alignment.",
        3,
    ),
)

_RESTORATION_ENRICHMENTS: tuple[tuple[str, str, str], ...] = (
    (
        "BEFORE_RESTORATION",
        "Documents pre-restoration trench backfill compaction and surface boundary condition prior to paving.",
        "Capture the prepared work area and curb/pavement tie-in edges cleanly before asphalt or concrete restoration begins.",
    ),
    (
        "COMPLETED_SURFACE",
        "Verifies finished surface patch flushness, joint sealing, and compaction across the restored span.",
        "Shoot directly across the newly paved/restored patch at close-to-medium range showing surface flushness and sealed perimeter joints.",
    ),
    (
        "FINAL_WIDE_VIEW",
        "Confirms full corridor reinstatement, cleared debris, and restored traffic lane markings.",
        "Stand back for a wide-angle view showing the entire work zone open, swept clean, and tied cleanly into surrounding roadway.",
    ),
)

# revision identifiers, used by Alembic.
revision: str = 'f9273ecd87a9'
down_revision: str | Sequence[str] | None = '04cdab598373'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    op.add_column('evidence_requirements', sa.Column('project_id', sa.Uuid(), nullable=True))
    op.add_column('evidence_requirements', sa.Column('description', sa.Text(), nullable=True))
    op.add_column('evidence_requirements', sa.Column('photo_guidance', sa.Text(), nullable=True))
    op.drop_constraint(op.f('uq_evidence_requirement_code'), 'evidence_requirements', type_='unique')
    op.create_index('ix_evidence_requirements_project_id', 'evidence_requirements', ['project_id'], unique=False)
    op.create_index('uq_evidence_requirements_global_code', 'evidence_requirements', ['activity_type_id', 'code'], unique=True, postgresql_where=sa.text('project_id IS NULL'))
    op.create_index('uq_evidence_requirements_project_code', 'evidence_requirements', ['project_id', 'activity_type_id', 'code'], unique=True, postgresql_where=sa.text('project_id IS NOT NULL'))
    op.create_foreign_key(op.f('fk_evidence_requirements_project_id_projects'), 'evidence_requirements', 'projects', ['project_id'], ['id'], ondelete='CASCADE')
    op.add_column('evidence_submissions', sa.Column('checklist_snapshot_json', postgresql.JSONB(astext_type=sa.Text()), nullable=True))

    conn = op.get_bind()
    global_acts = {
        row[0]: row[1]
        for row in conn.execute(
            sa.text("SELECT code, id FROM activity_types WHERE project_id IS NULL")
        ).all()
    }

    req_tbl = sa.table(
        "evidence_requirements",
        sa.column("id", sa.Uuid()),
        sa.column("project_id", sa.Uuid()),
        sa.column("activity_type_id", sa.Uuid()),
        sa.column("code", sa.String()),
        sa.column("label", sa.String()),
        sa.column("description", sa.Text()),
        sa.column("photo_guidance", sa.Text()),
        sa.column("is_required", sa.Boolean()),
        sa.column("display_order", sa.Integer()),
        sa.column("is_active", sa.Boolean()),
    )

    insert_rows = []
    for act_code, req_code, label, desc, guidance, order in _NEW_BASELINE_SPECS:
        act_id = global_acts.get(act_code)
        if act_id is None:
            continue
        insert_rows.append(
            {
                "id": BASELINE_SEED_IDS[(act_code, req_code)],
                "project_id": None,
                "activity_type_id": act_id,
                "code": req_code,
                "label": label,
                "description": desc,
                "photo_guidance": guidance,
                "is_required": True,
                "display_order": order,
                "is_active": True,
            }
        )
    if insert_rows:
        op.execute(
            postgresql.insert(req_tbl)
            .values(insert_rows)
            .on_conflict_do_nothing(
                index_elements=["activity_type_id", "code"],
                index_where=sa.text("project_id IS NULL"),
            )
        )

    restore_id = global_acts.get("ROAD_RESTORATION")
    if restore_id is not None:
        for req_code, desc, guidance in _RESTORATION_ENRICHMENTS:
            conn.execute(
                sa.text(
                    "UPDATE evidence_requirements "
                    "SET description = COALESCE(description, :desc), "
                    "    photo_guidance = COALESCE(photo_guidance, :guidance) "
                    "WHERE project_id IS NULL AND activity_type_id = :aid AND code = :code"
                ),
                {"desc": desc, "guidance": guidance, "aid": restore_id, "code": req_code},
            )
    # ### end Alembic commands ###


def downgrade() -> None:
    # ### commands auto generated by Alembic - please adjust! ###
    seed_ids = [str(uid) for uid in BASELINE_SEED_IDS.values()]
    conn = op.get_bind()
    conn.execute(sa.text("DELETE FROM evidence_requirements WHERE project_id IS NOT NULL"))
    conn.execute(
        sa.text("DELETE FROM evidence_requirements WHERE id::text = ANY(:ids)"),
        {"ids": seed_ids},
    )
    op.drop_column('evidence_submissions', 'checklist_snapshot_json')
    op.drop_constraint(op.f('fk_evidence_requirements_project_id_projects'), 'evidence_requirements', type_='foreignkey')
    op.drop_index('uq_evidence_requirements_project_code', table_name='evidence_requirements', postgresql_where=sa.text('project_id IS NOT NULL'))
    op.drop_index('uq_evidence_requirements_global_code', table_name='evidence_requirements', postgresql_where=sa.text('project_id IS NULL'))
    op.drop_index('ix_evidence_requirements_project_id', table_name='evidence_requirements')
    op.create_unique_constraint(op.f('uq_evidence_requirement_code'), 'evidence_requirements', ['activity_type_id', 'code'], postgresql_nulls_not_distinct=False)
    op.drop_column('evidence_requirements', 'photo_guidance')
    op.drop_column('evidence_requirements', 'description')
    op.drop_column('evidence_requirements', 'project_id')
    # ### end Alembic commands ###
