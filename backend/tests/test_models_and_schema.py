"""Model metadata and PostgreSQL/PostGIS schema verification tests (Phase 1 / Week 1 / Day 3)."""
from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from geoalchemy2 import Geometry
from sqlalchemy import DateTime, Uuid, create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DataError, IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import resolve_database_url
from app.models import AuditEvent

EXPECTED_TABLES = frozenset(
    {
        "roles",
        "platform_roles",
        "users",
        "auth_refresh_sessions",
        "user_platform_roles",
        "user_project_roles",
        "contractors",
        "project_contractors",
        "project_invitations",
        "projects",
        "work_zones",
        "static_zones",
        "activity_types",
        "activity_compatibility",
        "work_packages",
        "task_dependencies",
        "reservations",
        "evidence_requirements",
        "evidence_submissions",
        "evidence",
        "evidence_locations",
        "evidence_geofence_checks",
        "capture_sessions",
        "ai_findings",
        "human_decisions",
        "audit_events",
        "payment_milestones",
        "payment_milestone_work_packages",
        "payment_authorization_events",
        "contractor_provider_onboardings",
        "payment_instructions",
        "payment_execution_outbox",
        "payment_execution_events",
        "payment_webhook_receipts",
        "payment_reconciliation_records",
    }
)


def _host_database_url() -> str:
    return resolve_database_url()


@pytest.fixture()
def db_conn() -> Generator[Connection]:
    """Open a PostgreSQL connection wrapped in a transaction that always rolls back."""
    engine = create_engine(_host_database_url(), pool_pre_ping=True, future=True)
    with engine.connect() as conn:
        tx = conn.begin()
        try:
            yield conn
        finally:
            tx.rollback()
            engine.dispose()


def test_all_17_tables_registered_in_shared_metadata() -> None:
    assert set(Base.metadata.tables.keys()) == EXPECTED_TABLES


def test_all_tables_use_uuid_primary_keys_and_utc_datetimes() -> None:
    for table_name in EXPECTED_TABLES:
        table = Base.metadata.tables[table_name]
        pk_cols = list(table.primary_key.columns)
        assert len(pk_cols) == 1, f"{table_name} should have single-column PK"
        assert isinstance(pk_cols[0].type, Uuid), f"{table_name}.id must be UUID"

        for col in table.columns:
            if isinstance(col.type, DateTime):
                assert col.type.timezone is True, f"{table_name}.{col.name} must be timezone-aware"


def test_geometry_columns_and_explicit_gist_indexes_metadata() -> None:
    wz = Base.metadata.tables["work_zones"]
    res = Base.metadata.tables["reservations"]
    ev_loc = Base.metadata.tables["evidence_locations"]

    wz_geom = wz.c.geometry.type
    assert isinstance(wz_geom, Geometry)
    assert wz_geom.geometry_type == "MULTIPOLYGON"
    assert wz_geom.srid == 4326

    res_geom = res.c.reserved_geometry.type
    assert isinstance(res_geom, Geometry)
    assert res_geom.geometry_type == "MULTIPOLYGON"
    assert res_geom.srid == 4326

    ev_loc_geom = ev_loc.c.location_point.type
    assert isinstance(ev_loc_geom, Geometry)
    assert ev_loc_geom.geometry_type == "POINT"
    assert ev_loc_geom.srid == 4326

    wz_gist = [
        idx for idx in wz.indexes if idx.dialect_options["postgresql"].get("using") == "gist"
    ]
    assert [idx.name for idx in wz_gist] == ["ix_work_zones_geometry_gist"]

    res_gist = [
        idx for idx in res.indexes if idx.dialect_options["postgresql"].get("using") == "gist"
    ]
    assert [idx.name for idx in res_gist] == ["ix_reservations_geometry_gist"]

    ev_loc_gist = [
        idx for idx in ev_loc.indexes if idx.dialect_options["postgresql"].get("using") == "gist"
    ]
    assert [idx.name for idx in ev_loc_gist] == ["ix_evidence_locations_point_gist"]


def test_ai_findings_human_decisions_and_audit_events_are_separate() -> None:
    ai_table = Base.metadata.tables["ai_findings"]
    hd_table = Base.metadata.tables["human_decisions"]
    audit_table = Base.metadata.tables["audit_events"]

    assert ai_table is not hd_table
    assert hd_table is not audit_table
    assert all(fk.column.table.name != "human_decisions" for fk in ai_table.foreign_keys)
    assert all(fk.column.table.name != "ai_findings" for fk in hd_table.foreign_keys)
    assert {
        "project_id",
        "actor_user_id",
        "actor_role_code",
        "action",
        "entity_type",
        "entity_id",
        "occurred_at",
        "request_id",
        "details_json",
    }.issubset(set(audit_table.columns.keys()))

    assert not hasattr(AuditEvent, "update")
    assert not hasattr(AuditEvent, "delete")


def test_postgres_schema_reference_data_and_spatial_indexes(db_conn: Connection) -> None:
    tables = set(
        db_conn.execute(
            text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ).scalars()
    )
    assert EXPECTED_TABLES.issubset(tables)
    assert "alembic_version" in tables

    role_codes = set(db_conn.execute(text("SELECT code FROM roles")).scalars())
    assert role_codes == {
        "PROJECT_ADMINISTRATOR",
        "CONTRACTOR_SUPERVISOR",
        "FIELD_ENGINEER",
        "QUALITY_INSPECTOR",
        "FINANCE_APPROVER",
    }

    activity_codes = set(db_conn.execute(text("SELECT code FROM activity_types")).scalars())
    assert activity_codes == {
        "ROAD_CUTTING",
        "UNDERGROUND_CABLE_INSTALLATION",
        "ROAD_RESTORATION",
    }

    req_codes = set(
        db_conn.execute(
            text(
                "SELECT er.code FROM evidence_requirements er "
                "JOIN activity_types at ON at.id = er.activity_type_id "
                "WHERE at.code = 'ROAD_RESTORATION'"
            )
        ).scalars()
    )
    assert req_codes == {
        "BEFORE_RESTORATION",
        "COMPLETED_SURFACE",
        "FINAL_WIDE_VIEW",
    }

    geom_cols = db_conn.execute(
        text(
            "SELECT f_table_name, f_geometry_column, srid, type "
            "FROM geometry_columns "
            "WHERE f_table_name IN ('work_zones', 'reservations', 'evidence_locations') "
            "ORDER BY f_table_name"
        )
    ).all()
    assert geom_cols == [
        ("evidence_locations", "location_point", 4326, "POINT"),
        ("reservations", "reserved_geometry", 4326, "MULTIPOLYGON"),
        ("work_zones", "geometry", 4326, "MULTIPOLYGON"),
    ]

    gist_indexes = db_conn.execute(
        text(
            "SELECT tablename, indexname FROM pg_indexes "
            "WHERE tablename IN ('work_zones', 'reservations', 'evidence_locations') "
            "AND indexdef ILIKE '%USING gist%' "
            "ORDER BY tablename, indexname"
        )
    ).all()
    assert gist_indexes == [
        ("evidence_locations", "ix_evidence_locations_point_gist"),
        ("reservations", "ix_reservations_geometry_gist"),
        ("work_zones", "ix_work_zones_geometry_gist"),
    ]


def test_postgres_enforces_constraints_in_rolled_back_tx(db_conn: Connection) -> None:
    user_id = uuid.uuid4()
    contractor_id = uuid.uuid4()
    project_id = uuid.uuid4()
    zone_id = uuid.uuid4()
    wp1_id = uuid.uuid4()
    wp2_id = uuid.uuid4()
    sub_id = uuid.uuid4()
    ev_id = uuid.uuid4()
    now = datetime.now(UTC)

    db_conn.execute(
        text(
            "INSERT INTO users (id, email, password_hash, display_name) "
            "VALUES (:id, :email, 'hash', 'Tester')"
        ),
        {"id": user_id, "email": f"tester-{user_id}@example.com"},
    )
    db_conn.execute(
        text("INSERT INTO contractors (id, name) VALUES (:id, :name)"),
        {"id": contractor_id, "name": f"Contractor-{contractor_id}"},
    )
    db_conn.execute(
        text("INSERT INTO projects (id, name, created_by) VALUES (:id, 'Test Project', :u)"),
        {"id": project_id, "u": user_id},
    )

    act_ids = list(
        db_conn.execute(text("SELECT id FROM activity_types ORDER BY id LIMIT 2")).scalars()
    )
    req_id = db_conn.execute(text("SELECT id FROM evidence_requirements LIMIT 1")).scalar_one()

    # Reject self-intersecting geometry on work_zones
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO work_zones (id, project_id, name, status, geometry, created_by) "
                "VALUES (:id, :p, 'Invalid Zone', 'DRAFT', "
                "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 1, 1 0, 0 1, 0 0))', 4326)), :u)"
            ),
            {"id": uuid.uuid4(), "p": project_id, "u": user_id},
        )
    sp.rollback()

    # Reject wrong SRID on work_zones (PostGIS typmod rejects SRID mismatch with DataError)
    sp = db_conn.begin_nested()
    with pytest.raises(DataError):
        db_conn.execute(
            text(
                "INSERT INTO work_zones (id, project_id, name, status, geometry, created_by) "
                "VALUES (:id, :p, 'Wrong SRID', 'DRAFT', "
                "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 3857)), :u)"
            ),
            {"id": uuid.uuid4(), "p": project_id, "u": user_id},
        )
    sp.rollback()

    # Reject invalid work_zone status
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO work_zones (id, project_id, name, status, geometry, created_by) "
                "VALUES (:id, :p, 'Bad Status', 'APPROVED', "
                "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 4326)), :u)"
            ),
            {"id": uuid.uuid4(), "p": project_id, "u": user_id},
        )
    sp.rollback()

    # Insert valid work_zone and two work_packages
    db_conn.execute(
        text(
            "INSERT INTO work_zones (id, project_id, name, status, geometry, created_by) "
            "VALUES (:id, :p, 'Valid Zone', 'ACTIVE', "
            "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 4326)), :u)"
        ),
        {"id": zone_id, "p": project_id, "u": user_id},
    )
    for wp_id, title in [(wp1_id, "WP-1"), (wp2_id, "WP-2")]:
        db_conn.execute(
            text(
                "INSERT INTO work_packages (id, project_id, contractor_id, work_zone_id, "
                "activity_type_id, title, status, planned_start_at, planned_end_at, created_by) "
                "VALUES (:id, :p, :c, :z, :a, :t, 'DRAFT', :s, :e, :u)"
            ),
            {
                "id": wp_id,
                "p": project_id,
                "c": contractor_id,
                "z": zone_id,
                "a": act_ids[0],
                "t": title,
                "s": now,
                "e": now + timedelta(hours=2),
                "u": user_id,
            },
        )

    # Reject non-canonical (B > A) activity compatibility pair
    small_a, large_b = sorted(act_ids)
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO activity_compatibility "
                "(id, project_id, activity_a_id, activity_b_id, rule, updated_by) "
                "VALUES (:id, :p, :b, :a, 'INCOMPATIBLE', :u)"
            ),
            {"id": uuid.uuid4(), "p": project_id, "a": small_a, "b": large_b, "u": user_id},
        )
    sp.rollback()

    # Reject reservation with end_at <= start_at
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO reservations (id, project_id, work_package_id, work_zone_id, "
                "activity_type_id, reserved_geometry, start_at, end_at, status, created_by) "
                "VALUES (:id, :p, :wp, :z, :a, "
                "ST_Multi(ST_GeomFromText('POLYGON((0 0, 1 0, 1 1, 0 1, 0 0))', 4326)), "
                ":s, :e, 'CONFIRMED', :u)"
            ),
            {
                "id": uuid.uuid4(),
                "p": project_id,
                "wp": wp1_id,
                "z": zone_id,
                "a": act_ids[0],
                "s": now,
                "e": now,
                "u": user_id,
            },
        )
    sp.rollback()

    # Reject self-dependency and duplicate dependency edge
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO task_dependencies "
                "(id, predecessor_work_package_id, successor_work_package_id, created_by) "
                "VALUES (:id, :wp, :wp, :u)"
            ),
            {"id": uuid.uuid4(), "wp": wp1_id, "u": user_id},
        )
    sp.rollback()

    db_conn.execute(
        text(
            "INSERT INTO task_dependencies "
            "(id, predecessor_work_package_id, successor_work_package_id, created_by) "
            "VALUES (:id, :wp1, :wp2, :u)"
        ),
        {"id": uuid.uuid4(), "wp1": wp1_id, "wp2": wp2_id, "u": user_id},
    )
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO task_dependencies "
                "(id, predecessor_work_package_id, successor_work_package_id, created_by) "
                "VALUES (:id, :wp1, :wp2, :u)"
            ),
            {"id": uuid.uuid4(), "wp1": wp1_id, "wp2": wp2_id, "u": user_id},
        )
    sp.rollback()

    # Reject invalid AI status and invalid human decision
    db_conn.execute(
        text(
            "INSERT INTO evidence_submissions "
            "(id, work_package_id, submitted_by, submission_number) "
            "VALUES (:id, :wp, :u, 1)"
        ),
        {"id": sub_id, "wp": wp1_id, "u": user_id},
    )
    db_conn.execute(
        text(
            "INSERT INTO evidence (id, submission_id, work_package_id, requirement_id, "
            "object_key, original_filename, content_type, size_bytes, sha256, width, height, "
            "uploaded_by) "
            "VALUES (:id, :sub, :wp, :req, :key, 'photo.jpg', 'image/jpeg', 1024, :sha, "
            "800, 600, :u)"
        ),
        {
            "id": ev_id,
            "sub": sub_id,
            "wp": wp1_id,
            "req": req_id,
            "key": f"projects/{project_id}/test/{ev_id}/original.jpg",
            "sha": "a" * 64,
            "u": user_id,
        },
    )

    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO ai_findings (id, evidence_id, model_name, model_version, "
                "preprocessing_version, status) "
                "VALUES (:id, :ev, 'yolox', '1', '1', 'ACCEPTED')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id},
        )
    sp.rollback()

    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO human_decisions (id, work_package_id, inspector_id, decision) "
                "VALUES (:id, :wp, :u, 'AUTO_PASS')"
            ),
            {"id": uuid.uuid4(), "wp": wp1_id, "u": user_id},
        )
    sp.rollback()

    # Enforce evidence_locations geometry, bounds, provenance, and 1:1 uniqueness constraints
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_locations "
                "(id, evidence_id, location_point, latitude, longitude, accuracy_m, "
                "location_acquired_at, photo_captured_at, capture_method, "
                "location_provenance, location_status) "
                "VALUES (:id, :ev, ST_SetSRID(ST_MakePoint(80.27, 95.0), 4326), 95.0, 80.27, "
                "10.0, :now, :now, 'IN_APP_CAMERA', 'CAPTURE_TIME_DEVICE_FIX', 'ACQUIRED')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id, "now": now},
        )
    sp.rollback()

    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_locations "
                "(id, evidence_id, location_point, latitude, longitude, accuracy_m, "
                "location_acquired_at, photo_captured_at, capture_method, "
                "location_provenance, location_status) "
                "VALUES (:id, :ev, ST_SetSRID(ST_MakePoint(80.27, 13.08), 4326), 13.08, 80.27, "
                "10.0, :now, :now, 'EXISTING_PHOTO', 'CAPTURE_TIME_DEVICE_FIX', 'ACQUIRED')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id, "now": now},
        )
    sp.rollback()

    db_conn.execute(
        text(
            "INSERT INTO evidence_locations "
            "(id, evidence_id, location_point, latitude, longitude, accuracy_m, "
            "location_acquired_at, photo_captured_at, capture_method, "
            "location_provenance, location_status, timestamp_delta_ms) "
            "VALUES (:id, :ev, ST_SetSRID(ST_MakePoint(80.2707, 13.0827), 4326), 13.0827, 80.2707, "
            "12.5, :now, :now, 'IN_APP_CAMERA', 'CAPTURE_TIME_DEVICE_FIX', 'ACQUIRED', 0)"
        ),
        {"id": uuid.uuid4(), "ev": ev_id, "now": now},
    )
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_locations "
                "(id, evidence_id, capture_method, location_provenance, location_status) "
                "VALUES (:id, :ev, 'EXISTING_PHOTO', 'NONE', 'SKIPPED')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id},
        )
    sp.rollback()

    # Enforce evidence_geofence_checks status, sequence uniqueness, and non-negative distance
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_geofence_checks "
                "(id, evidence_id, work_zone_id, evaluation_sequence, geofence_status, "
                "max_accuracy_threshold_m, trigger_source, reason) "
                "VALUES (:id, :ev, :wz, 1, 'AUTO_PASS', 100.0, 'UPLOAD', 'bad status')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id, "wz": zone_id},
        )
    sp.rollback()

    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_geofence_checks "
                "(id, evidence_id, work_zone_id, evaluation_sequence, geofence_status, "
                "max_accuracy_threshold_m, distance_to_boundary_m, trigger_source, reason) "
                "VALUES (:id, :ev, :wz, 1, 'WITHIN_ZONE', 100.0, -5.0, 'UPLOAD', 'neg dist')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id, "wz": zone_id},
        )
    sp.rollback()

    db_conn.execute(
        text(
            "INSERT INTO evidence_geofence_checks "
            "(id, evidence_id, work_zone_id, evaluation_sequence, geofence_status, "
            "reported_accuracy_m, max_accuracy_threshold_m, distance_to_boundary_m, "
            "is_point_within_geometry, trigger_source, reason) "
            "VALUES (:id, :ev, :wz, 1, 'WITHIN_ZONE', 12.5, 100.0, 45.0, true, 'UPLOAD', 'ok')"
        ),
        {"id": uuid.uuid4(), "ev": ev_id, "wz": zone_id},
    )
    sp = db_conn.begin_nested()
    with pytest.raises(IntegrityError):
        db_conn.execute(
            text(
                "INSERT INTO evidence_geofence_checks "
                "(id, evidence_id, work_zone_id, evaluation_sequence, geofence_status, "
                "max_accuracy_threshold_m, trigger_source, reason) "
                "VALUES (:id, :ev, :wz, 1, 'OUTSIDE_ZONE', 100.0, 'RE_EVALUATION', 'dup seq')"
            ),
            {"id": uuid.uuid4(), "ev": ev_id, "wz": zone_id},
        )
    sp.rollback()
