"""Idempotent PostgreSQL role, ownership, and least-privilege provisioning for InfraPulse.

Run manually by an operator or bootstrap step with cluster admin (POSTGRES_USER)
credentials from ``.env`` / environment variables. Never exposes passwords and never
runs inside the FastAPI application runtime.
"""
from __future__ import annotations

import argparse
import os
import re
import socket
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql
from sqlalchemy import URL

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{1,62}$")
OWNER_ROLE = "infrapulse_owner"
NON_AUDIT_PROTECTED_TABLES = frozenset({"audit_events", "alembic_version"})


def _load_env_map() -> dict[str, str]:
    repo_root = Path(__file__).resolve().parents[2]
    dotenv_path = repo_root / ".env"
    file_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
    merged: dict[str, str] = {}
    for k, v in file_vals.items():
        if v is not None:
            merged[k] = str(v)
    for k, v in os.environ.items():
        merged[k] = v
    return merged


def _require_ident(env_map: dict[str, str], key: str) -> str:
    value = env_map.get(key, "").strip()
    if not value or not IDENTIFIER_RE.match(value):
        raise ValueError(f"Environment variable '{key}' must be a valid lowercase SQL identifier.")
    return value


def _require_secret(env_map: dict[str, str], key: str) -> str:
    value = env_map.get(key, "").strip()
    if len(value) < 8:
        raise ValueError(f"Environment variable '{key}' must be set with at least 8 characters.")
    return value


def _resolve_host() -> str:
    try:
        socket.getaddrinfo("db", None)
        return "db"
    except OSError:
        return "localhost"


def _sqlalchemy_to_psycopg_conninfo(url: URL) -> str:
    host = url.host or "localhost"
    port = url.port or 5432
    db = url.database or "postgres"
    user = url.username or ""
    password = url.password or ""
    return f"host={host} port={port} dbname={db} user={user} password={password}"


def _ensure_role(
    cur: psycopg.Cursor[tuple[object, ...]],
    *,
    role_name: str,
    login: bool,
    password: str | None = None,
) -> str:
    exists = cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role_name,)).fetchone()
    attrs = (
        "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"
        if login
        else "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"
    )
    if exists is None:
        if login:
            assert password is not None
            stmt = sql.SQL("CREATE ROLE {} WITH {} PASSWORD {}").format(
                sql.Identifier(role_name),
                sql.SQL(attrs),
                sql.Literal(password),
            )
        else:
            stmt = sql.SQL("CREATE ROLE {} WITH {}").format(
                sql.Identifier(role_name),
                sql.SQL(attrs),
            )
        cur.execute(stmt)
        return "CREATED"

    if login:
        assert password is not None
        stmt = sql.SQL("ALTER ROLE {} WITH {} PASSWORD {}").format(
            sql.Identifier(role_name),
            sql.SQL(attrs),
            sql.Literal(password),
        )
    else:
        stmt = sql.SQL("ALTER ROLE {} WITH {}").format(
            sql.Identifier(role_name),
            sql.SQL(attrs),
        )
    cur.execute(stmt)
    return "UPDATED"


def _inventory_public_objects(
    cur: psycopg.Cursor[tuple[object, ...]],
) -> tuple[list[tuple[str, str]], list[tuple[str, str]], list[str]]:
    rel_rows = cur.execute(
        """
        SELECT c.relname, c.relkind::text,
               EXISTS(SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype = 'e') AS is_ext
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p', 'v', 'm', 'S')
        ORDER BY c.relkind::text, c.relname
        """
    ).fetchall()
    app_rels: list[tuple[str, str]] = []
    ext_rels: list[str] = []
    for relname, relkind, is_ext in rel_rows:
        if is_ext:
            ext_rels.append(str(relname))
        else:
            app_rels.append((str(relname), str(relkind)))

    func_rows = cur.execute(
        """
        SELECT p.proname, pg_get_function_identity_arguments(p.oid)
        FROM pg_proc p
        JOIN pg_namespace n ON n.oid = p.pronamespace
        WHERE n.nspname = 'public'
          AND NOT EXISTS(SELECT 1 FROM pg_depend d WHERE d.objid = p.oid AND d.deptype = 'e')
        ORDER BY p.proname
        """
    ).fetchall()
    app_funcs = [(str(name), str(args)) for name, args in func_rows]
    return app_rels, app_funcs, sorted(ext_rels)


def apply_database_ownership_and_grants(
    cur: psycopg.Cursor[tuple[object, ...]],
    *,
    db_name: str,
    runtime_role: str,
    migrator_role: str,
    test_admin_role: str,
    is_test_db: bool,
) -> dict[str, object]:
    """Transfer non-extension public objects to infrapulse_owner and enforce least privilege."""
    app_rels, app_funcs, ext_rels = _inventory_public_objects(cur)

    cur.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(db_name)))
    connect_roles = [OWNER_ROLE, migrator_role, runtime_role]
    if is_test_db:
        connect_roles.append(test_admin_role)
    for role in connect_roles:
        cur.execute(
            sql.SQL("GRANT CONNECT, TEMP ON DATABASE {} TO {}").format(
                sql.Identifier(db_name),
                sql.Identifier(role),
            )
        )
    if not is_test_db:
        cur.execute(
            sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(
                sql.Identifier(db_name),
                sql.Identifier(test_admin_role),
            )
        )

    cur.execute(sql.SQL("ALTER SCHEMA public OWNER TO {}").format(sql.Identifier(OWNER_ROLE)))
    cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
    for role in (runtime_role, migrator_role, test_admin_role):
        cur.execute(
            sql.SQL("REVOKE ALL ON SCHEMA public FROM {}").format(sql.Identifier(role))
        )
    cur.execute(
        sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(OWNER_ROLE))
    )
    for role in (runtime_role, migrator_role):
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(role)))
    if is_test_db:
        cur.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(test_admin_role))
        )

    for relname, relkind in app_rels:
        if relkind in ("r", "p"):
            cur.execute(
                sql.SQL("ALTER TABLE public.{} OWNER TO {}").format(
                    sql.Identifier(relname),
                    sql.Identifier(OWNER_ROLE),
                )
            )
        elif relkind == "v":
            cur.execute(
                sql.SQL("ALTER VIEW public.{} OWNER TO {}").format(
                    sql.Identifier(relname),
                    sql.Identifier(OWNER_ROLE),
                )
            )
        elif relkind == "m":
            cur.execute(
                sql.SQL("ALTER MATERIALIZED VIEW public.{} OWNER TO {}").format(
                    sql.Identifier(relname),
                    sql.Identifier(OWNER_ROLE),
                )
            )
        elif relkind == "S":
            cur.execute(
                sql.SQL("ALTER SEQUENCE public.{} OWNER TO {}").format(
                    sql.Identifier(relname),
                    sql.Identifier(OWNER_ROLE),
                )
            )

    for fn_name, fn_args in app_funcs:
        cur.execute(
            sql.SQL("ALTER FUNCTION public.{}({}) OWNER TO {}").format(
                sql.Identifier(fn_name),
                sql.SQL(fn_args),
                sql.Identifier(OWNER_ROLE),
            )
        )

    # Extension-owned objects stay owned by bootstrap admin; expose read/FK access safely.
    for ext_rel in ext_rels:
        cur.execute(
            sql.SQL(
                "REVOKE INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER "
                "ON TABLE public.{} FROM PUBLIC, {}"
            ).format(
                sql.Identifier(ext_rel),
                sql.Identifier(runtime_role),
            )
        )
        cur.execute(
            sql.SQL("GRANT SELECT ON TABLE public.{} TO {}, {}, {}").format(
                sql.Identifier(ext_rel),
                sql.Identifier(OWNER_ROLE),
                sql.Identifier(migrator_role),
                sql.Identifier(runtime_role),
            )
        )
        if ext_rel == "spatial_ref_sys":
            cur.execute(
                sql.SQL("GRANT REFERENCES ON TABLE public.{} TO {}").format(
                    sql.Identifier(ext_rel),
                    sql.Identifier(OWNER_ROLE),
                )
            )

    table_names = [name for name, kind in app_rels if kind in ("r", "p")]
    seq_names = [name for name, kind in app_rels if kind == "S"]

    for tbl in table_names:
        cur.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON TABLE public.{} FROM PUBLIC, {}, {}, {}").format(
                sql.Identifier(tbl),
                sql.Identifier(runtime_role),
                sql.Identifier(migrator_role),
                sql.Identifier(test_admin_role),
            )
        )
        cur.execute(
            sql.SQL("GRANT ALL PRIVILEGES ON TABLE public.{} TO {}").format(
                sql.Identifier(tbl),
                sql.Identifier(OWNER_ROLE),
            )
        )
        if tbl in ("audit_events", "payment_authorization_events", "payment_execution_events"):
            cur.execute(
                sql.SQL("GRANT SELECT, INSERT ON TABLE public.{} TO {}").format(
                    sql.Identifier(tbl),
                    sql.Identifier(runtime_role),
                )
            )
        elif tbl in (
            "payment_milestones",
            "payment_milestone_work_packages",
            "contractor_provider_onboardings",
            "payment_instructions",
            "payment_execution_outbox",
            "payment_webhook_receipts",
            "payment_reconciliation_records",
            "capture_sessions",
        ):
            cur.execute(
                sql.SQL("GRANT SELECT, INSERT, UPDATE ON TABLE public.{} TO {}").format(
                    sql.Identifier(tbl),
                    sql.Identifier(runtime_role),
                )
            )
        elif tbl == "alembic_version":
            cur.execute(
                sql.SQL("GRANT SELECT ON TABLE public.alembic_version TO {}").format(
                    sql.Identifier(runtime_role)
                )
            )
        else:
            cur.execute(
                sql.SQL(
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{} TO {}"
                ).format(sql.Identifier(tbl), sql.Identifier(runtime_role))
            )

    for seq in seq_names:
        cur.execute(
            sql.SQL("REVOKE ALL PRIVILEGES ON SEQUENCE public.{} FROM PUBLIC, {}, {}").format(
                sql.Identifier(seq),
                sql.Identifier(runtime_role),
                sql.Identifier(test_admin_role),
            )
        )
        cur.execute(
            sql.SQL("GRANT USAGE, SELECT ON SEQUENCE public.{} TO {}").format(
                sql.Identifier(seq),
                sql.Identifier(runtime_role),
            )
        )

    return {
        "database": db_name,
        "app_table_count": len(table_names),
        "app_sequence_count": len(seq_names),
        "app_functions": [name for name, _ in app_funcs],
        "extension_relations_preserved": ext_rels,
    }


def provision_cluster_and_databases(env_map: dict[str, str] | None = None) -> dict[str, object]:
    """Provision PostgreSQL 17 roles, ownership, grants, and isolated test DB idempotently."""
    cfg = env_map if env_map is not None else _load_env_map()
    host = _resolve_host()
    dev_db = _require_ident(cfg, "POSTGRES_DB")
    bootstrap_user = _require_ident(cfg, "POSTGRES_USER")
    bootstrap_pw = _require_secret(cfg, "POSTGRES_PASSWORD")

    runtime_user = _require_ident(cfg, "APP_DB_USER")
    runtime_pw = _require_secret(cfg, "APP_DB_PASSWORD")

    migrator_user = _require_ident(cfg, "MIGRATOR_DB_USER")
    migrator_pw = _require_secret(cfg, "MIGRATOR_DB_PASSWORD")

    test_db = _require_ident(cfg, "TEST_DB_NAME")
    test_admin_user = _require_ident(cfg, "TEST_ADMIN_DB_USER")
    test_admin_pw = _require_secret(cfg, "TEST_ADMIN_DB_PASSWORD")

    if test_db == dev_db or not test_db.endswith("_test"):
        raise ValueError(
            "TEST_DB_NAME must be a dedicated disposable database ending in '_test' "
            f"and different from POSTGRES_DB ('{dev_db}')."
        )
    role_set = {bootstrap_user, OWNER_ROLE, runtime_user, migrator_user, test_admin_user}
    if len(role_set) != 5:
        raise ValueError(
            "POSTGRES_USER, infrapulse_owner, APP_DB_USER, MIGRATOR_DB_USER, and "
            "TEST_ADMIN_DB_USER must all be distinct role names."
        )

    bootstrap_url = URL.create(
        "postgresql+psycopg",
        username=bootstrap_user,
        password=bootstrap_pw,
        host=host,
        port=5432,
        database=dev_db,
    )

    role_states: dict[str, str] = {}
    with (
        psycopg.connect(_sqlalchemy_to_psycopg_conninfo(bootstrap_url), autocommit=True) as conn,
        conn.cursor() as cur,
    ):
            role_states[OWNER_ROLE] = _ensure_role(cur, role_name=OWNER_ROLE, login=False)
            role_states[migrator_user] = _ensure_role(
                cur, role_name=migrator_user, login=True, password=migrator_pw
            )
            role_states[runtime_user] = _ensure_role(
                cur, role_name=runtime_user, login=True, password=runtime_pw
            )
            role_states[test_admin_user] = _ensure_role(
                cur, role_name=test_admin_user, login=True, password=test_admin_pw
            )

            # PostgreSQL 17 explicit SET-only membership without inheritance or ADMIN option.
            cur.execute(
                sql.SQL("REVOKE {} FROM {}").format(
                    sql.Identifier(OWNER_ROLE), sql.Identifier(runtime_user)
                )
            )
            cur.execute(
                sql.SQL("REVOKE {} FROM {}").format(
                    sql.Identifier(migrator_user), sql.Identifier(runtime_user)
                )
            )
            cur.execute(
                sql.SQL("REVOKE {} FROM {}").format(
                    sql.Identifier(test_admin_user), sql.Identifier(runtime_user)
                )
            )
            cur.execute(
                sql.SQL("REVOKE {} FROM {}").format(
                    sql.Identifier(migrator_user), sql.Identifier(test_admin_user)
                )
            )
            cur.execute(
                sql.SQL(
                    "GRANT {} TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE"
                ).format(sql.Identifier(OWNER_ROLE), sql.Identifier(migrator_user))
            )
            cur.execute(
                sql.SQL(
                    "GRANT {} TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE"
                ).format(sql.Identifier(OWNER_ROLE), sql.Identifier(test_admin_user))
            )

            # Create isolated disposable test database if missing.
            exists_test_db = cur.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (test_db,)
            ).fetchone()
            if exists_test_db is None:
                cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_db)))
                test_db_state = "CREATED"
            else:
                test_db_state = "EXISTING"

    # Apply ownership & privileges in dev DB atomically inside a transaction.
    with psycopg.connect(_sqlalchemy_to_psycopg_conninfo(bootstrap_url), autocommit=False) as conn:
        with conn.cursor() as cur:
            dev_summary = apply_database_ownership_and_grants(
                cur,
                db_name=dev_db,
                runtime_role=runtime_user,
                migrator_role=migrator_user,
                test_admin_role=test_admin_user,
                is_test_db=False,
            )
        conn.commit()

    test_url = bootstrap_url.set(database=test_db)
    with psycopg.connect(_sqlalchemy_to_psycopg_conninfo(test_url), autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
            test_summary = apply_database_ownership_and_grants(
                cur,
                db_name=test_db,
                runtime_role=runtime_user,
                migrator_role=migrator_user,
                test_admin_role=test_admin_user,
                is_test_db=True,
            )
        conn.commit()

    return {
        "roles": role_states,
        "test_database_state": test_db_state,
        "dev_db": dev_summary,
        "test_db": test_summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Idempotently provision separated PostgreSQL roles and grants for InfraPulse."
    )
    parser.parse_args()
    result = provision_cluster_and_databases()
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
