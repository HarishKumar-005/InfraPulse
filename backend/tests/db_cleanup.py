"""Isolated disposable-test-database setup and fail-closed audit teardown helpers.

This module lives strictly under ``backend/tests/`` and is never imported by
application runtime code. All privileged cleanup actions validate both in Python
and via PostgreSQL ``current_database()`` that the target is the dedicated
disposable test database (ending in ``_test``) and never the development database.
"""
from __future__ import annotations

import os
import re
import socket
import uuid
from collections.abc import Sequence
from pathlib import Path

import psycopg
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy import URL, create_engine, text

_DB_NAME_RE = re.compile(r"^[a-z_][a-z0-9_]{1,62}$")
_REPO_ROOT = Path(__file__).resolve().parents[2]
_ALEMBIC_INI = _REPO_ROOT / "backend" / "alembic.ini"


def load_test_env_map() -> dict[str, str]:
    """Read merged ``.env`` and process environment values for test configuration."""
    dotenv_path = _REPO_ROOT / ".env"
    file_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
    merged: dict[str, str] = {}
    for key, val in file_vals.items():
        if val is not None:
            merged[key] = str(val)
    for key, val in os.environ.items():
        merged[key] = val
    return merged


def _resolve_db_host(env_map: dict[str, str]) -> str:
    candidate = (env_map.get("APP_DB_HOST") or "localhost").strip()
    if candidate == "db":
        try:
            socket.getaddrinfo("db", None)
        except OSError:
            return "localhost"
    return candidate


def resolve_test_db_name(env_map: dict[str, str] | None = None) -> str:
    """Return validated isolated test database name; fail closed if invalid."""
    cfg = env_map if env_map is not None else load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    test_db = (cfg.get("TEST_DB_NAME") or "infrapulse_test").strip()
    if not _DB_NAME_RE.match(test_db) or not test_db.endswith("_test") or test_db == dev_db:
        raise RuntimeError(
            f"Refusing test execution: TEST_DB_NAME='{test_db}' must end with '_test' "
            f"and differ from POSTGRES_DB='{dev_db}'."
        )
    return test_db


def assert_isolated_test_database(
    conn: psycopg.Connection[tuple[object, ...]] | object,
    *,
    expected_test_db: str,
    dev_db: str,
) -> None:
    """Verify PostgreSQL ``current_database()`` strictly matches the disposable test DB."""
    if hasattr(conn, "execute"):
        # Works identically for psycopg connections and SQLAlchemy connections.
        result = conn.execute(text("SELECT current_database()"))  # type: ignore[call-overload]
        current_db = result.scalar() if hasattr(result, "scalar") else result.fetchone()[0]
    else:
        raise RuntimeError("Unsupported connection type for test database verification.")

    if (
        not isinstance(current_db, str)
        or current_db != expected_test_db
        or current_db == dev_db
        or current_db == "infrapulse"
        or not current_db.endswith("_test")
    ):
        raise RuntimeError(
            f"FAIL-CLOSED: Refusing privileged test cleanup on database '{current_db}' "
            f"(expected isolated '{expected_test_db}', dev='{dev_db}')."
        )


def assert_current_connection_is_test_db(
    conn: psycopg.Connection[tuple[object, ...]] | object,
) -> str:
    """Fail closed unless ``conn`` is connected to the isolated ``_test`` database."""
    cfg = load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    expected_test_db = resolve_test_db_name(cfg)
    assert_isolated_test_database(conn, expected_test_db=expected_test_db, dev_db=dev_db)
    return expected_test_db


def build_test_admin_url(env_map: dict[str, str] | None = None) -> URL:
    """Construct a PostgreSQL URL for ``TEST_ADMIN_DB_USER`` targeting ``TEST_DB_NAME`` only."""
    cfg = env_map if env_map is not None else load_test_env_map()
    test_db = resolve_test_db_name(cfg)
    admin_user = cfg.get("TEST_ADMIN_DB_USER", "").strip()
    admin_password = cfg.get("TEST_ADMIN_DB_PASSWORD", "")
    if not admin_user or not admin_password:
        raise RuntimeError(
            "TEST_ADMIN_DB_USER and TEST_ADMIN_DB_PASSWORD must be configured in .env for "
            "isolated test teardown."
        )
    return URL.create(
        "postgresql+psycopg",
        username=admin_user,
        password=admin_password,
        host=_resolve_db_host(cfg),
        port=int(cfg.get("APP_DB_PORT", "5432")),
        database=test_db,
    )


def delete_test_audit_events(
    *,
    project_id: uuid.UUID | None = None,
    user_ids: Sequence[uuid.UUID] = (),
) -> int:
    """Clean up committed concurrency-test audit rows in the isolated test DB only."""
    if project_id is None and not user_ids:
        raise ValueError("Refusing audit teardown without explicit project_id or user_ids filter.")

    cfg = load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    expected_test_db = resolve_test_db_name(cfg)
    admin_url = build_test_admin_url(cfg)

    engine = create_engine(admin_url, pool_pre_ping=True, future=True)
    deleted_count = 0
    try:
        with engine.begin() as conn:
            assert_isolated_test_database(conn, expected_test_db=expected_test_db, dev_db=dev_db)
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            conn.execute(
                text("ALTER TABLE public.audit_events DISABLE TRIGGER trg_audit_events_immutable")
            )
            uid_list = [str(uid) for uid in user_ids]
            if project_id is not None and uid_list:
                res = conn.execute(
                    text(
                        "DELETE FROM public.audit_events "
                        "WHERE project_id = :pid OR actor_user_id::text = ANY(:uids)"
                    ),
                    {"pid": str(project_id), "uids": uid_list},
                )
            elif project_id is not None:
                res = conn.execute(
                    text("DELETE FROM public.audit_events WHERE project_id = :pid"),
                    {"pid": str(project_id)},
                )
            else:
                res = conn.execute(
                    text(
                        "DELETE FROM public.audit_events WHERE actor_user_id::text = ANY(:uids)"
                    ),
                    {"uids": uid_list},
                )
            deleted_count = int(res.rowcount or 0)
            conn.execute(
                text(
                    "ALTER TABLE public.audit_events "
                    "ENABLE ALWAYS TRIGGER trg_audit_events_immutable"
                )
            )
            trigger_states = conn.execute(
                text(
                    "SELECT t.tgname, t.tgenabled FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid "
                    "WHERE c.relname = 'audit_events' AND NOT t.tgisinternal"
                )
            ).fetchall()
            if any(state != "A" for _, state in trigger_states):
                raise RuntimeError(
                    f"Audit trigger state verification failed after cleanup: {trigger_states}"
                )
    finally:
        engine.dispose()
    return deleted_count


def delete_test_payment_records(*, project_id: uuid.UUID) -> int:
    """Clean up committed concurrency-test payment rows in the isolated test DB only."""
    cfg = load_test_env_map()
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    expected_test_db = resolve_test_db_name(cfg)
    admin_url = build_test_admin_url(cfg)

    engine = create_engine(admin_url, pool_pre_ping=True, future=True)
    deleted_total = 0
    try:
        with engine.begin() as conn:
            assert_isolated_test_database(conn, expected_test_db=expected_test_db, dev_db=dev_db)
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            conn.execute(
                text(
                    "ALTER TABLE public.payment_authorization_events "
                    "DISABLE TRIGGER trg_payment_auth_events_immutable"
                )
            )
            for tbl in (
                "payment_authorization_events",
                "payment_milestone_work_packages",
                "payment_milestones",
            ):
                res = conn.execute(
                    text(f"DELETE FROM public.{tbl} WHERE project_id = :pid"),
                    {"pid": str(project_id)},
                )
                deleted_total += int(res.rowcount or 0)
            conn.execute(
                text(
                    "ALTER TABLE public.payment_authorization_events "
                    "ENABLE ALWAYS TRIGGER trg_payment_auth_events_immutable"
                )
            )
            trigger_states = conn.execute(
                text(
                    "SELECT t.tgname, t.tgenabled FROM pg_trigger t "
                    "JOIN pg_class c ON c.oid = t.tgrelid "
                    "WHERE c.relname = 'payment_authorization_events' AND NOT t.tgisinternal"
                )
            ).fetchall()
            if any(state != "A" for _, state in trigger_states):
                raise RuntimeError(
                    "Payment event trigger state verification failed after cleanup: "
                    f"{trigger_states}"
                )
    finally:
        engine.dispose()
    return deleted_total


def ensure_test_database_ready() -> str:
    """Ensure ``infrapulse_test`` exists, is migrated to Alembic head, and has runtime grants."""
    cfg = load_test_env_map()
    test_db = resolve_test_db_name(cfg)
    dev_db = (cfg.get("POSTGRES_DB") or "infrapulse").strip()
    admin_url = build_test_admin_url(cfg)

    alembic_cfg = Config(str(_ALEMBIC_INI))
    head_rev = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    needs_migration = False
    needs_grants = False
    probe_engine = create_engine(admin_url, pool_pre_ping=True, future=True)
    try:
        with probe_engine.begin() as conn:
            assert_isolated_test_database(conn, expected_test_db=test_db, dev_db=dev_db)
            conn.execute(text("SET LOCAL ROLE infrapulse_owner"))
            has_alembic = conn.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = 'alembic_version'"
                )
            ).scalar()
            if not has_alembic:
                needs_migration = True
            else:
                current_rev = conn.execute(
                    text("SELECT version_num FROM public.alembic_version")
                ).scalar()
                if current_rev != head_rev:
                    needs_migration = True
            has_audit = conn.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' AND table_name = 'audit_events'"
                )
            ).scalar()
            if has_audit:
                runtime_user = cfg.get("APP_DB_USER", "infrapulse_runtime").strip()
                can_del = conn.execute(
                    text(
                        "SELECT has_table_privilege(:role_name, 'public.audit_events', 'DELETE')"
                    ),
                    {"role_name": runtime_user},
                ).scalar()
                can_sel = conn.execute(
                    text(
                        "SELECT has_table_privilege(:role_name, 'public.users', 'SELECT')"
                    ),
                    {"role_name": runtime_user},
                ).scalar()
                if can_del or not can_sel:
                    needs_grants = True
            has_pae = conn.execute(
                text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_schema = 'public' "
                    "AND table_name = 'payment_authorization_events'"
                )
            ).scalar()
            if has_pae and not needs_grants:
                runtime_user = cfg.get("APP_DB_USER", "infrapulse_runtime").strip()
                pae_can_mut = conn.execute(
                    text(
                        "SELECT has_table_privilege("
                        ":role_name, 'public.payment_authorization_events', 'DELETE'"
                        ") OR has_table_privilege("
                        ":role_name, 'public.payment_authorization_events', 'UPDATE'"
                        ")"
                    ),
                    {"role_name": runtime_user},
                ).scalar()
                pm_can_del = conn.execute(
                    text(
                        "SELECT has_table_privilege("
                        ":role_name, 'public.payment_milestones', 'DELETE'"
                        ") OR has_table_privilege("
                        ":role_name, 'public.payment_milestone_work_packages', 'DELETE'"
                        ")"
                    ),
                    {"role_name": runtime_user},
                ).scalar()
                if pae_can_mut or pm_can_del:
                    needs_grants = True
    finally:
        probe_engine.dispose()

    if needs_migration:
        prev_alembic_db = os.environ.get("ALEMBIC_DB_NAME")
        os.environ["ALEMBIC_DB_NAME"] = test_db
        try:
            command.upgrade(alembic_cfg, "head")
        finally:
            if prev_alembic_db is None:
                os.environ.pop("ALEMBIC_DB_NAME", None)
            else:
                os.environ["ALEMBIC_DB_NAME"] = prev_alembic_db
        needs_grants = True

    if needs_grants:
        # Apply exact least-privilege ownership/grants inside infrapulse_test only.
        from scripts.provision_db_roles import apply_database_ownership_and_grants

        bootstrap_user = cfg.get("POSTGRES_USER", "").strip()
        bootstrap_pw = cfg.get("POSTGRES_PASSWORD", "")
        if not bootstrap_user or not bootstrap_pw:
            raise RuntimeError(
                "POSTGRES_USER and POSTGRES_PASSWORD must be available to synchronize grants on "
                f"{test_db}."
            )
        conninfo = (
            f"host={_resolve_db_host(cfg)} port={int(cfg.get('APP_DB_PORT', '5432'))} "
            f"dbname={test_db} user={bootstrap_user} password={bootstrap_pw}"
        )
        with psycopg.connect(conninfo, autocommit=False) as pg_conn:
            with pg_conn.cursor() as cur:
                db_name_row = cur.execute("SELECT current_database()").fetchone()
                actual_db = db_name_row[0] if db_name_row else None
                if actual_db != test_db or actual_db == dev_db:
                    raise RuntimeError(f"Unexpected DB during test grant setup: {actual_db}")
                apply_database_ownership_and_grants(
                    cur,
                    db_name=test_db,
                    runtime_role=cfg.get("APP_DB_USER", "infrapulse_runtime").strip(),
                    migrator_role=cfg.get("MIGRATOR_DB_USER", "infrapulse_migrator").strip(),
                    test_admin_role=cfg.get("TEST_ADMIN_DB_USER", "infrapulse_test_admin").strip(),
                    is_test_db=True,
                )
            pg_conn.commit()
    _ = sql  # Imported for static availability checks where needed.
    return test_db
