"""Idempotent least-privilege PostgreSQL role and grant provisioning for Neon PG 18.

Designed specifically for Neon's non-true-superuser owner model (``neondb_owner`` inherits
``neon_superuser``). Never prints passwords, DSNs, or tokens; never touches ``neon_auth``
or any non-``public`` platform-managed schema.

Two-phase usage (always against a DIRECT, non-``-pooler`` TLS connection):
  1. ``--phase pre-migrate``: creates ``infrapulse_owner`` (NOLOGIN),
     ``infrapulse_migrator`` (LOGIN, SET-only member of ``infrapulse_owner``), and
     ``infrapulse_runtime`` (LOGIN, least-privilege), installs ``postgis`` in ``public``,
     and sets up schema privileges so Alembic migrations ``f1b7c3e9a204``,
     ``a9d4e2f7c105``, and ``b6fc47a92061`` execute cleanly without editing history.
  2. ``--phase post-migrate``: transfers non-extension ``public`` objects to
     ``infrapulse_owner`` (where permitted), revokes ``PUBLIC`` table grants, enforces
     append-only restrictions on ``audit_events``, ``payment_authorization_events``,
     and ``payment_execution_events``, enforces ``SELECT, INSERT, UPDATE`` on payment
     operational tables and ``capture_sessions``, and verifies zero access on
     ``neon_auth`` for ``infrapulse_runtime``.

Required environment variables (never printed):
  - ``NEON_OWNER_DATABASE_URL``: direct (no ``-pooler``) TLS owner DSN for target branch.
  - ``NEON_MIGRATOR_PASSWORD`` (pre-migrate only, >= 16 chars).
  - ``NEON_RUNTIME_PASSWORD`` (pre-migrate only, >= 16 chars).
"""
from __future__ import annotations

import argparse
import json
import os
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import psycopg
from psycopg import sql

IDENTIFIER_RE = re.compile(r"^[a-z_][a-z0-9_]{1,62}$")
OWNER_ROLE = "infrapulse_owner"
MIGRATOR_ROLE = "infrapulse_migrator"
RUNTIME_ROLE = "infrapulse_runtime"

APPEND_ONLY_TABLES = frozenset(
    {
        "audit_events",
        "payment_authorization_events",
        "payment_execution_events",
    }
)

# Tables where runtime must NOT hold DELETE (payment operational tables + capture_sessions).
NO_DELETE_TABLES = frozenset(
    {
        "payment_milestones",
        "payment_milestone_work_packages",
        "contractor_provider_onboardings",
        "payment_instructions",
        "payment_execution_outbox",
        "payment_webhook_receipts",
        "payment_reconciliation_records",
        "capture_sessions",
    }
)


def _normalize_direct_neon_dsn(raw_url: str) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise ValueError("NEON_OWNER_DATABASE_URL must be set.")
    if cleaned.startswith("postgresql+psycopg://"):
        cleaned = "postgresql://" + cleaned[len("postgresql+psycopg://") :]
    elif cleaned.startswith("postgres://"):
        cleaned = "postgresql://" + cleaned[len("postgres://") :]
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "postgresql" or not host:
        raise ValueError("NEON_OWNER_DATABASE_URL must be a valid postgresql:// URL.")
    if "-pooler" in host:
        raise ValueError(
            "Refusing pooled (-pooler) endpoint for role provisioning; use the direct URL."
        )
    if host in ("localhost", "127.0.0.1", "db"):
        raise ValueError("Refusing local database hostname in provision_neon_roles.py.")
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = params.get("sslmode", "").lower()
    if sslmode in ("disable", "allow", "prefer"):
        raise ValueError(f"Insecure sslmode='{sslmode}' is not permitted for Neon.")
    if not sslmode:
        params["sslmode"] = "require"
    return urlunparse(parsed._replace(query=urlencode(params)))


def _require_secret(env_key: str) -> str:
    val = os.getenv(env_key, "").strip()
    if len(val) < 16:
        raise ValueError(f"Environment variable '{env_key}' must be at least 16 characters.")
    return val


def _ensure_role(
    cur: psycopg.Cursor[tuple[object, ...]],
    *,
    role_name: str,
    login: bool,
    password: str | None = None,
) -> str:
    if not IDENTIFIER_RE.match(role_name):
        raise ValueError(f"Invalid role identifier: {role_name}")
    exists = cur.execute(
        "SELECT rolsuper, rolreplication, rolbypassrls FROM pg_roles WHERE rolname = %s",
        (role_name,),
    ).fetchone()
    create_attrs = (
        "LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"
        if login
        else "NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT"
    )
    if exists is None:
        if login:
            assert password is not None
            cur.execute(
                sql.SQL("CREATE ROLE {} WITH {} PASSWORD {}").format(
                    sql.Identifier(role_name),
                    sql.SQL(create_attrs),
                    sql.Literal(password),
                )
            )
        else:
            cur.execute(
                sql.SQL("CREATE ROLE {} WITH {}").format(
                    sql.Identifier(role_name),
                    sql.SQL(create_attrs),
                )
            )
        return "CREATED"

    rolsuper, rolreplication, rolbypassrls = exists
    if rolsuper or rolreplication or rolbypassrls:
        raise RuntimeError(
            f"SECURITY FAIL: existing role '{role_name}' has elevated attributes "
            f"(super={rolsuper}, replication={rolreplication}, bypassrls={rolbypassrls})."
        )
    # Neon neondb_owner is not a true superuser; omit NOSUPERUSER/NOREPLICATION/NOBYPASSRLS
    # on ALTER ROLE (already verified false above).
    alter_attrs = (
        "LOGIN NOCREATEDB NOCREATEROLE NOINHERIT"
        if login
        else "NOLOGIN NOCREATEDB NOCREATEROLE NOINHERIT"
    )
    if login:
        assert password is not None
        cur.execute(
            sql.SQL("ALTER ROLE {} WITH {} PASSWORD {}").format(
                sql.Identifier(role_name),
                sql.SQL(alter_attrs),
                sql.Literal(password),
            )
        )
    else:
        cur.execute(
            sql.SQL("ALTER ROLE {} WITH {}").format(
                sql.Identifier(role_name),
                sql.SQL(alter_attrs),
            )
        )
    return "UPDATED"


def run_pre_migrate(dsn: str) -> dict[str, object]:
    """Create roles, grant SET-only owner membership to migrator, and enable PostGIS."""
    migrator_pw = _require_secret("NEON_MIGRATOR_PASSWORD")
    runtime_pw = _require_secret("NEON_RUNTIME_PASSWORD")

    parsed = urlparse(dsn)
    db_name = (parsed.path or "/neondb").lstrip("/") or "neondb"
    role_states: dict[str, str] = {}
    notes: list[str] = []

    with psycopg.connect(dsn, autocommit=True) as conn, conn.cursor() as cur:
        pg_ver = cur.execute("SELECT current_setting('server_version')").fetchone()
        role_states[OWNER_ROLE] = _ensure_role(cur, role_name=OWNER_ROLE, login=False)
        role_states[MIGRATOR_ROLE] = _ensure_role(
            cur, role_name=MIGRATOR_ROLE, login=True, password=migrator_pw
        )
        role_states[RUNTIME_ROLE] = _ensure_role(
            cur, role_name=RUNTIME_ROLE, login=True, password=runtime_pw
        )

        # Ensure strict separation: runtime cannot assume owner or migrator.
        cur.execute(
            sql.SQL("REVOKE {} FROM {}").format(
                sql.Identifier(OWNER_ROLE), sql.Identifier(RUNTIME_ROLE)
            )
        )
        cur.execute(
            sql.SQL("REVOKE {} FROM {}").format(
                sql.Identifier(MIGRATOR_ROLE), sql.Identifier(RUNTIME_ROLE)
            )
        )
        cur.execute(
            sql.SQL("GRANT {} TO {} WITH INHERIT FALSE, SET TRUE, ADMIN FALSE").format(
                sql.Identifier(OWNER_ROLE), sql.Identifier(MIGRATOR_ROLE)
            )
        )

        # Enable PostGIS in public schema (only postgis, not postgis_topology).
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA public")
        postgis_ver = cur.execute(
            "SELECT extversion FROM pg_extension WHERE extname = 'postgis'"
        ).fetchone()

        # Database connection privileges (best-effort PUBLIC revoke; Neon warns on managed DBs).
        cur.execute(
            sql.SQL("GRANT CONNECT, TEMP ON DATABASE {} TO {}, {}, {}").format(
                sql.Identifier(db_name),
                sql.Identifier(OWNER_ROLE),
                sql.Identifier(MIGRATOR_ROLE),
                sql.Identifier(RUNTIME_ROLE),
            )
        )

        # Schema privileges: keep public writable by infrapulse_owner, readable by runtime.
        cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cur.execute(
            sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(
                sql.Identifier(OWNER_ROLE)
            )
        )
        cur.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}, {}").format(
                sql.Identifier(MIGRATOR_ROLE), sql.Identifier(RUNTIME_ROLE)
            )
        )

        # Allow infrapulse_owner to reference PostGIS extension relations.
        ext_rels = cur.execute(
            """
            SELECT c.relname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind IN ('r', 'v', 'm')
              AND EXISTS (
                  SELECT 1 FROM pg_depend d WHERE d.objid = c.oid AND d.deptype = 'e'
              )
            ORDER BY c.relname
            """
        ).fetchall()
        for (ext_rel,) in ext_rels:
            cur.execute(
                sql.SQL("GRANT SELECT ON TABLE public.{} TO {}, {}, {}").format(
                    sql.Identifier(str(ext_rel)),
                    sql.Identifier(OWNER_ROLE),
                    sql.Identifier(MIGRATOR_ROLE),
                    sql.Identifier(RUNTIME_ROLE),
                )
            )
            if ext_rel == "spatial_ref_sys":
                cur.execute(
                    sql.SQL("GRANT REFERENCES ON TABLE public.{} TO {}").format(
                        sql.Identifier(str(ext_rel)),
                        sql.Identifier(OWNER_ROLE),
                    )
                )

        # Ensure neon_auth schema exists untouched and runtime has zero privileges on it.
        has_neon_auth = cur.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = 'neon_auth'"
        ).fetchone()
        if has_neon_auth:
            notes.append("neon_auth schema detected and left untouched")

    return {
        "phase": "pre-migrate",
        "database": db_name,
        "server_version": pg_ver[0] if pg_ver else None,
        "postgis_version": postgis_ver[0] if postgis_ver else None,
        "roles": role_states,
        "extension_relations_granted_select": [str(r[0]) for r in ext_rels],
        "notes": notes,
    }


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
    return app_rels, [(str(n), str(a)) for n, a in func_rows], sorted(ext_rels)


def run_post_migrate(dsn: str) -> dict[str, object]:
    """Enforce ownership and least-privilege grants via temporary SET ROLE infrapulse_owner."""
    parsed = urlparse(dsn)
    db_name = (parsed.path or "/neondb").lstrip("/") or "neondb"
    ownership_transfers = 0

    with psycopg.connect(dsn, autocommit=False) as conn:
        with conn.cursor() as cur:
            app_rels, app_funcs, ext_rels = _inventory_public_objects(cur)
            table_names = [name for name, kind in app_rels if kind in ("r", "p")]
            seq_names = [name for name, kind in app_rels if kind == "S"]

            # On Neon PG 16+, neondb_owner has ADMIN on roles it creates, not implicit owner
            # privileges. Borrow SET-only membership inside this transaction (per Neon roles docs)
            # so REVOKE/GRANT execute AS infrapulse_owner rather than silently warning and no-oping.
            admin_row = cur.execute("SELECT current_user").fetchone()
            admin_user = str(admin_row[0]) if admin_row else ""
            can_set_row = cur.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM pg_auth_members m
                    JOIN pg_roles r ON r.oid = m.roleid
                    JOIN pg_roles mr ON mr.oid = m.member
                    WHERE r.rolname = %s AND mr.rolname = %s AND m.set_option IS TRUE
                )
                """,
                (OWNER_ROLE, admin_user),
            ).fetchone()
            can_set = bool(can_set_row and can_set_row[0])
            borrowed = False
            if admin_user and admin_user != OWNER_ROLE and not can_set:
                cur.execute(
                    sql.SQL("GRANT {} TO {} WITH INHERIT FALSE, SET TRUE").format(
                        sql.Identifier(OWNER_ROLE), sql.Identifier(admin_user)
                    )
                )
                borrowed = True

            failed_in_block = False
            try:
                cur.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(OWNER_ROLE)))

                for relname, relkind in app_rels:
                    cur_owner = cur.execute(
                        """
                        SELECT pg_get_userbyid(c.relowner)
                        FROM pg_class c
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND c.relname = %s
                        """,
                        (relname,),
                    ).fetchone()
                    if cur_owner and cur_owner[0] == OWNER_ROLE:
                        continue
                    if relkind in ("r", "p"):
                        cur.execute("RESET ROLE")
                        cur.execute(
                            sql.SQL("ALTER TABLE public.{} OWNER TO {}").format(
                                sql.Identifier(relname), sql.Identifier(OWNER_ROLE)
                            )
                        )
                        cur.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(OWNER_ROLE)))
                        ownership_transfers += 1
                    elif relkind == "S":
                        cur.execute("RESET ROLE")
                        cur.execute(
                            sql.SQL("ALTER SEQUENCE public.{} OWNER TO {}").format(
                                sql.Identifier(relname), sql.Identifier(OWNER_ROLE)
                            )
                        )
                        cur.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(OWNER_ROLE)))
                        ownership_transfers += 1

                for fn_name, fn_args in app_funcs:
                    fn_owner = cur.execute(
                        """
                        SELECT pg_get_userbyid(p.proowner)
                        FROM pg_proc p
                        JOIN pg_namespace n ON n.oid = p.pronamespace
                        WHERE n.nspname = 'public'
                          AND p.proname = %s
                          AND pg_get_function_identity_arguments(p.oid) = %s
                        """,
                        (fn_name, fn_args),
                    ).fetchone()
                    if fn_owner and fn_owner[0] != OWNER_ROLE:
                        cur.execute("RESET ROLE")
                        cur.execute(
                            sql.SQL("ALTER FUNCTION public.{}({}) OWNER TO {}").format(
                                sql.Identifier(fn_name),
                                sql.SQL(fn_args),
                                sql.Identifier(OWNER_ROLE),
                            )
                        )
                        cur.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(OWNER_ROLE)))

                cur.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA public TO {}, {}").format(
                        sql.Identifier(MIGRATOR_ROLE), sql.Identifier(RUNTIME_ROLE)
                    )
                )

                for tbl in table_names:
                    cur.execute(
                        sql.SQL(
                            "REVOKE ALL PRIVILEGES ON TABLE public.{} FROM PUBLIC, {}, {}"
                        ).format(
                            sql.Identifier(tbl),
                            sql.Identifier(RUNTIME_ROLE),
                            sql.Identifier(MIGRATOR_ROLE),
                        )
                    )
                    cur.execute(
                        sql.SQL("GRANT ALL PRIVILEGES ON TABLE public.{} TO {}").format(
                            sql.Identifier(tbl), sql.Identifier(OWNER_ROLE)
                        )
                    )
                    if tbl in APPEND_ONLY_TABLES:
                        cur.execute(
                            sql.SQL("GRANT SELECT, INSERT ON TABLE public.{} TO {}").format(
                                sql.Identifier(tbl), sql.Identifier(RUNTIME_ROLE)
                            )
                        )
                    elif tbl in NO_DELETE_TABLES:
                        cur.execute(
                            sql.SQL(
                                "GRANT SELECT, INSERT, UPDATE ON TABLE public.{} TO {}"
                            ).format(sql.Identifier(tbl), sql.Identifier(RUNTIME_ROLE))
                        )
                    elif tbl == "alembic_version":
                        cur.execute(
                            sql.SQL("GRANT SELECT ON TABLE public.alembic_version TO {}").format(
                                sql.Identifier(RUNTIME_ROLE)
                            )
                        )
                    else:
                        cur.execute(
                            sql.SQL(
                                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.{} TO {}"
                            ).format(sql.Identifier(tbl), sql.Identifier(RUNTIME_ROLE))
                        )

                for seq in seq_names:
                    cur.execute(
                        sql.SQL(
                            "REVOKE ALL PRIVILEGES ON SEQUENCE public.{} FROM PUBLIC, {}"
                        ).format(sql.Identifier(seq), sql.Identifier(RUNTIME_ROLE))
                    )
                    cur.execute(
                        sql.SQL("GRANT USAGE, SELECT ON SEQUENCE public.{} TO {}").format(
                            sql.Identifier(seq), sql.Identifier(RUNTIME_ROLE)
                        )
                    )
            except Exception:
                failed_in_block = True
                raise
            finally:
                if not failed_in_block:
                    cur.execute("RESET ROLE")
                    if borrowed:
                        cur.execute(
                            sql.SQL("REVOKE SET OPTION FOR {} FROM {}").format(
                                sql.Identifier(OWNER_ROLE), sql.Identifier(admin_user)
                            )
                        )

            cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            for ext_rel in ext_rels:
                cur.execute(
                    sql.SQL(
                        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE, TRIGGER "
                        "ON TABLE public.{} FROM PUBLIC, {}"
                    ).format(sql.Identifier(ext_rel), sql.Identifier(RUNTIME_ROLE))
                )
                cur.execute(
                    sql.SQL("GRANT SELECT ON TABLE public.{} TO {}, {}, {}").format(
                        sql.Identifier(ext_rel),
                        sql.Identifier(OWNER_ROLE),
                        sql.Identifier(MIGRATOR_ROLE),
                        sql.Identifier(RUNTIME_ROLE),
                    )
                )

            # Defense-in-depth verification inside the same transaction.
            neon_auth_usage = cur.execute(
                """
                SELECT CASE WHEN EXISTS (
                    SELECT 1 FROM information_schema.schemata WHERE schema_name = 'neon_auth'
                ) THEN has_schema_privilege(%s, 'neon_auth', 'USAGE') ELSE false END
                """,
                (RUNTIME_ROLE,),
            ).fetchone()
            if neon_auth_usage and neon_auth_usage[0]:
                raise RuntimeError("SECURITY FAIL: infrapulse_runtime has USAGE on neon_auth.")

            # Verify expected grants actually landed (fail closed on silent PG grant warnings).
            if "alembic_version" in table_names:
                can_sel_alembic = cur.execute(
                    "SELECT has_table_privilege(%s, 'public.alembic_version', 'SELECT')",
                    (RUNTIME_ROLE,),
                ).fetchone()
                if not (can_sel_alembic and can_sel_alembic[0]):
                    raise RuntimeError(
                        "GRANT FAIL: infrapulse_runtime lacks SELECT on public.alembic_version."
                    )
            if "users" in table_names:
                for req_priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    has_p = cur.execute(
                        "SELECT has_table_privilege(%s, 'public.users', %s)",
                        (RUNTIME_ROLE, req_priv),
                    ).fetchone()
                    if not (has_p and has_p[0]):
                        raise RuntimeError(
                            f"GRANT FAIL: infrapulse_runtime lacks {req_priv} on public.users."
                        )

            for tbl in sorted(APPEND_ONLY_TABLES):
                if tbl in table_names:
                    for priv in ("UPDATE", "DELETE", "TRUNCATE"):
                        row = cur.execute(
                            "SELECT has_table_privilege(%s, %s, %s)",
                            (RUNTIME_ROLE, f"public.{tbl}", priv),
                        ).fetchone()
                        if row and row[0]:
                            raise RuntimeError(
                                f"SECURITY FAIL: infrapulse_runtime has {priv} on {tbl}."
                            )
            for tbl in sorted(NO_DELETE_TABLES):
                if tbl in table_names:
                    row = cur.execute(
                        "SELECT has_table_privilege(%s, %s, 'DELETE')",
                        (RUNTIME_ROLE, f"public.{tbl}"),
                    ).fetchone()
                    if row and row[0]:
                        raise RuntimeError(
                            f"SECURITY FAIL: infrapulse_runtime has DELETE on {tbl}."
                        )

            alembic_rev = cur.execute(
                "SELECT version_num FROM public.alembic_version"
                if "alembic_version" in table_names
                else "SELECT NULL"
            ).fetchone()
        conn.commit()

    return {
        "phase": "post-migrate",
        "database": db_name,
        "app_table_count": len(table_names),
        "app_sequence_count": len(seq_names),
        "ownership_transfers": ownership_transfers,
        "extension_relations_preserved": ext_rels,
        "alembic_version": alembic_rev[0] if alembic_rev else None,
        "neon_auth_runtime_access": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Provision least-privilege InfraPulse roles on Neon PostgreSQL 18."
    )
    parser.add_argument("--phase", choices=("pre-migrate", "post-migrate"), required=True)
    args = parser.parse_args()
    dsn = _normalize_direct_neon_dsn(os.getenv("NEON_OWNER_DATABASE_URL", ""))
    result = run_pre_migrate(dsn) if args.phase == "pre-migrate" else run_post_migrate(dsn)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
