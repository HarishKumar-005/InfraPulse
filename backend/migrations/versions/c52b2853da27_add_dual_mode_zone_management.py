"""add_dual_mode_zone_management

Revision ID: c52b2853da27
Revises: d707e4385b03
Create Date: 2026-12-14 13:31:20.068884

Downgrade Note:
    Restoring NOT NULL on work_packages.work_zone_id and reservations.work_zone_id
    requires zero STATIC-mode rows in those tables.
"""
from __future__ import annotations

from collections.abc import Sequence

import geoalchemy2
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'c52b2853da27'
down_revision: str | Sequence[str] | None = 'd707e4385b03'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'static_zones',
        sa.Column('project_id', sa.Uuid(), nullable=False),
        sa.Column('zone_code', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('pincode', sa.String(length=16), nullable=True),
        sa.Column('locality_name', sa.String(length=200), nullable=True),
        sa.Column(
            'boundary_source',
            sa.String(length=120),
            server_default='ADMIN_REGISTERED',
            nullable=False,
        ),
        sa.Column('is_demo_placeholder', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column(
            'geometry',
            geoalchemy2.types.Geometry(
                geometry_type='MULTIPOLYGON',
                srid=4326,
                dimension=2,
                spatial_index=False,
                from_text='ST_GeomFromEWKT',
                name='geometry',
                nullable=False,
            ),
            nullable=False,
        ),
        sa.Column('geometry_sha256', sa.String(length=64), nullable=False),
        sa.Column('created_by', sa.Uuid(), nullable=False),
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column(
            'created_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.Column(
            'updated_at',
            sa.DateTime(timezone=True),
            server_default=sa.text('now()'),
            nullable=False,
        ),
        sa.CheckConstraint(
            "GeometryType(geometry) = 'MULTIPOLYGON'",
            name=op.f('ck_static_zones_static_zone_geometry_multipolygon'),
        ),
        sa.CheckConstraint(
            'NOT ST_IsEmpty(geometry)',
            name=op.f('ck_static_zones_static_zone_geometry_non_empty'),
        ),
        sa.CheckConstraint(
            'ST_IsValid(geometry)',
            name=op.f('ck_static_zones_static_zone_geometry_valid'),
        ),
        sa.CheckConstraint(
            'ST_SRID(geometry) = 4326',
            name=op.f('ck_static_zones_static_zone_geometry_srid_4326'),
        ),
        sa.CheckConstraint(
            'char_length(geometry_sha256) = 64',
            name=op.f('ck_static_zones_valid_static_zone_geometry_sha256'),
        ),
        sa.ForeignKeyConstraint(
            ['created_by'],
            ['users.id'],
            name=op.f('fk_static_zones_created_by_users'),
            ondelete='RESTRICT',
        ),
        sa.ForeignKeyConstraint(
            ['project_id'],
            ['projects.id'],
            name=op.f('fk_static_zones_project_id_projects'),
            ondelete='RESTRICT',
        ),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_static_zones')),
    )
    op.create_index(
        'ix_static_zones_geometry_gist',
        'static_zones',
        ['geometry'],
        unique=False,
        postgresql_using='gist',
    )
    op.create_index('ix_static_zones_is_active', 'static_zones', ['is_active'], unique=False)
    op.create_index('ix_static_zones_project_id', 'static_zones', ['project_id'], unique=False)
    op.create_index(
        'uq_static_zones_project_code_lower',
        'static_zones',
        ['project_id', sa.literal_column('lower(zone_code)')],
        unique=True,
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.prevent_static_zone_boundary_mutation()
        RETURNS TRIGGER AS $$
        BEGIN
            IF NEW.project_id IS DISTINCT FROM OLD.project_id
                OR NEW.zone_code IS DISTINCT FROM OLD.zone_code
                OR NEW.boundary_source IS DISTINCT FROM OLD.boundary_source
                OR NEW.is_demo_placeholder IS DISTINCT FROM OLD.is_demo_placeholder
                OR NEW.created_by IS DISTINCT FROM OLD.created_by
                OR NEW.geometry IS DISTINCT FROM OLD.geometry
                OR NEW.geometry_sha256 IS DISTINCT FROM OLD.geometry_sha256 THEN
                RAISE EXCEPTION 'static_zones geometry and immutable metadata cannot be modified after registration'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_static_zones_immutable_boundary
        BEFORE UPDATE ON public.static_zones
        FOR EACH ROW
        EXECUTE FUNCTION public.prevent_static_zone_boundary_mutation();
        ALTER TABLE public.static_zones
        ENABLE ALWAYS TRIGGER trg_static_zones_immutable_boundary;
        """
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_runtime') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE
                ON TABLE public.static_zones
                TO infrapulse_runtime;
            END IF;
        END
        $$;
        """
    )

    op.add_column(
        'projects',
        sa.Column('zone_mode', sa.String(length=16), server_default='DYNAMIC', nullable=False),
    )
    op.create_index('ix_projects_zone_mode', 'projects', ['zone_mode'], unique=False)
    op.create_check_constraint(
        'valid_project_zone_mode',
        'projects',
        "zone_mode IN ('DYNAMIC', 'STATIC')",
    )

    op.add_column(
        'work_packages',
        sa.Column(
            'assigned_zone_mode',
            sa.String(length=16),
            server_default='DYNAMIC',
            nullable=False,
        ),
    )
    op.add_column('work_packages', sa.Column('static_zone_id', sa.Uuid(), nullable=True))
    op.alter_column('work_packages', 'work_zone_id', existing_type=sa.UUID(), nullable=True)
    op.create_index(
        'ix_work_packages_static_zone_id',
        'work_packages',
        ['static_zone_id'],
        unique=False,
    )
    op.create_foreign_key(
        op.f('fk_work_packages_static_zone_id_static_zones'),
        'work_packages',
        'static_zones',
        ['static_zone_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    op.create_check_constraint(
        'valid_work_package_assigned_zone_mode',
        'work_packages',
        "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
    )
    op.create_check_constraint(
        'exclusive_work_package_zone_reference',
        'work_packages',
        "(assigned_zone_mode = 'DYNAMIC' AND work_zone_id IS NOT NULL AND static_zone_id IS NULL) "
        "OR (assigned_zone_mode = 'STATIC' AND static_zone_id IS NOT NULL AND work_zone_id IS NULL)",
    )

    op.add_column(
        'reservations',
        sa.Column(
            'assigned_zone_mode',
            sa.String(length=16),
            server_default='DYNAMIC',
            nullable=False,
        ),
    )
    op.add_column('reservations', sa.Column('static_zone_id', sa.Uuid(), nullable=True))
    op.alter_column('reservations', 'work_zone_id', existing_type=sa.UUID(), nullable=True)
    op.create_index(
        'ix_reservations_static_zone_id',
        'reservations',
        ['static_zone_id'],
        unique=False,
    )
    op.create_foreign_key(
        op.f('fk_reservations_static_zone_id_static_zones'),
        'reservations',
        'static_zones',
        ['static_zone_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    op.create_check_constraint(
        'valid_reservation_assigned_zone_mode',
        'reservations',
        "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
    )
    op.create_check_constraint(
        'exclusive_reservation_zone_reference',
        'reservations',
        "(assigned_zone_mode = 'DYNAMIC' AND work_zone_id IS NOT NULL AND static_zone_id IS NULL) "
        "OR (assigned_zone_mode = 'STATIC' AND static_zone_id IS NOT NULL AND work_zone_id IS NULL)",
    )

    op.add_column(
        'evidence_geofence_checks',
        sa.Column(
            'assigned_zone_mode',
            sa.String(length=16),
            server_default='DYNAMIC',
            nullable=False,
        ),
    )
    op.add_column(
        'evidence_geofence_checks',
        sa.Column('static_zone_id', sa.Uuid(), nullable=True),
    )
    op.create_index(
        'ix_evidence_geofence_checks_static_zone_id',
        'evidence_geofence_checks',
        ['static_zone_id'],
        unique=False,
    )
    op.create_foreign_key(
        op.f('fk_evidence_geofence_checks_static_zone_id_static_zones'),
        'evidence_geofence_checks',
        'static_zones',
        ['static_zone_id'],
        ['id'],
        ondelete='RESTRICT',
    )
    op.create_check_constraint(
        'valid_geofence_assigned_zone_mode',
        'evidence_geofence_checks',
        "assigned_zone_mode IN ('DYNAMIC', 'STATIC')",
    )
    op.create_check_constraint(
        'valid_geofence_zone_reference',
        'evidence_geofence_checks',
        "NOT (work_zone_id IS NOT NULL AND static_zone_id IS NOT NULL) "
        "AND ("
        "(assigned_zone_mode = 'DYNAMIC' AND static_zone_id IS NULL) "
        "OR (assigned_zone_mode = 'STATIC' AND work_zone_id IS NULL)"
        ") "
        "AND ("
        "(work_zone_id IS NOT NULL OR static_zone_id IS NOT NULL) "
        "OR geofence_status IN ('ZONE_UNAVAILABLE', 'NOT_CHECKED', 'INVALID_LOCATION', 'CHECK_FAILED')"
        ")",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f('ck_evidence_geofence_checks_valid_geofence_zone_reference'),
        'evidence_geofence_checks',
        type_='check',
    )
    op.drop_constraint(
        op.f('ck_evidence_geofence_checks_valid_geofence_assigned_zone_mode'),
        'evidence_geofence_checks',
        type_='check',
    )
    op.drop_constraint(
        op.f('fk_evidence_geofence_checks_static_zone_id_static_zones'),
        'evidence_geofence_checks',
        type_='foreignkey',
    )
    op.drop_index(
        'ix_evidence_geofence_checks_static_zone_id',
        table_name='evidence_geofence_checks',
    )
    op.drop_column('evidence_geofence_checks', 'static_zone_id')
    op.drop_column('evidence_geofence_checks', 'assigned_zone_mode')

    op.drop_constraint(
        op.f('ck_reservations_exclusive_reservation_zone_reference'),
        'reservations',
        type_='check',
    )
    op.drop_constraint(
        op.f('ck_reservations_valid_reservation_assigned_zone_mode'),
        'reservations',
        type_='check',
    )
    op.drop_constraint(
        op.f('fk_reservations_static_zone_id_static_zones'),
        'reservations',
        type_='foreignkey',
    )
    op.drop_index('ix_reservations_static_zone_id', table_name='reservations')
    op.alter_column('reservations', 'work_zone_id', existing_type=sa.UUID(), nullable=False)
    op.drop_column('reservations', 'static_zone_id')
    op.drop_column('reservations', 'assigned_zone_mode')

    op.drop_constraint(
        op.f('ck_work_packages_exclusive_work_package_zone_reference'),
        'work_packages',
        type_='check',
    )
    op.drop_constraint(
        op.f('ck_work_packages_valid_work_package_assigned_zone_mode'),
        'work_packages',
        type_='check',
    )
    op.drop_constraint(
        op.f('fk_work_packages_static_zone_id_static_zones'),
        'work_packages',
        type_='foreignkey',
    )
    op.drop_index('ix_work_packages_static_zone_id', table_name='work_packages')
    op.alter_column('work_packages', 'work_zone_id', existing_type=sa.UUID(), nullable=False)
    op.drop_column('work_packages', 'static_zone_id')
    op.drop_column('work_packages', 'assigned_zone_mode')

    op.drop_constraint(
        op.f('ck_projects_valid_project_zone_mode'),
        'projects',
        type_='check',
    )
    op.drop_index('ix_projects_zone_mode', table_name='projects')
    op.drop_column('projects', 'zone_mode')

    op.execute(
        """
        DROP TRIGGER IF EXISTS trg_static_zones_immutable_boundary ON public.static_zones;
        DROP FUNCTION IF EXISTS public.prevent_static_zone_boundary_mutation();
        """
    )
    op.drop_index('uq_static_zones_project_code_lower', table_name='static_zones')
    op.drop_index('ix_static_zones_project_id', table_name='static_zones')
    op.drop_index('ix_static_zones_is_active', table_name='static_zones')
    op.drop_index('ix_static_zones_geometry_gist', table_name='static_zones', postgresql_using='gist')
    op.drop_table('static_zones')
