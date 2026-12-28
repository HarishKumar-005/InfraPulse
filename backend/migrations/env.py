"""Alembic migration environment configured for PostgreSQL + PostGIS."""
from __future__ import annotations

import os
import socket
import sys
from logging.config import fileConfig
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from alembic import context
from dotenv import dotenv_values
from sqlalchemy import URL, engine_from_config, pool, text
from sqlalchemy.engine import Connection, make_url

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.models  # noqa: E402, F401
from app.db.base import Base  # noqa: E402
from app.db.session import resolve_database_url  # noqa: E402

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Protect PostGIS extension-owned objects from accidental autogenerate drops.
POSTGIS_EXTENSION_TABLES = frozenset(
    {
        "spatial_ref_sys",
        "geometry_columns",
        "geography_columns",
        "topology",
        "layer",
    }
)


def include_object(
    object_: object,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: object,
) -> bool:
    """Exclude PostGIS extension-managed objects and non-public schemas from diffs."""
    if type_ == "table":
        schema = getattr(object_, "schema", None)
        if schema not in (None, "public") or name in POSTGIS_EXTENSION_TABLES:
            return False
    return True


def _normalize_neon_direct_url(raw_url: str, *, label: str) -> str:
    cleaned = raw_url.strip()
    if not cleaned:
        raise RuntimeError(f"{label} must be set for direct Neon migrations.")
    if cleaned.startswith("postgres://"):
        cleaned = "postgresql+psycopg://" + cleaned[len("postgres://") :]
    elif cleaned.startswith("postgresql://"):
        cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]
    parsed = urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "postgresql+psycopg" or not host:
        raise RuntimeError(f"{label} must be a valid PostgreSQL connection URL.")
    if "-pooler" in host:
        raise RuntimeError(
            f"Refusing pooled (-pooler) endpoint in {label}; Alembic requires a direct connection."
        )
    if host in ("localhost", "127.0.0.1", "db"):
        raise RuntimeError(f"Refusing local host '{host}' in {label} while DB_PROVIDER='neon'.")
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    sslmode = params.get("sslmode", "").lower()
    if sslmode in ("disable", "allow", "prefer"):
        raise RuntimeError(
            f"Insecure sslmode='{sslmode}' in {label}; TLS ('sslmode=require') is required."
        )
    if not sslmode:
        params["sslmode"] = "require"
        cleaned = urlunparse(parsed._replace(query=urlencode(params)))
    return cleaned


def get_database_url() -> str:
    """Resolve Alembic migration URL explicitly per provider.

    - ``ALEMBIC_DATABASE_URL``: explicit operator override (rejects ``-pooler`` on Neon).
    - ``DB_PROVIDER='neon'``: strictly uses direct ``DATABASE_URL_UNPOOLED`` (never pooled
      ``DATABASE_URL`` or local ``MIGRATOR_DB_*``).
    - ``DB_PROVIDER='local'``: uses ``MIGRATOR_DB_*`` or local ``resolve_database_url()``.
    """
    override = os.getenv("ALEMBIC_DATABASE_URL", "").strip()
    if override:
        override_host = (urlparse(override).hostname or "").lower()
        if override_host.endswith(".neon.tech"):
            return _normalize_neon_direct_url(override, label="ALEMBIC_DATABASE_URL")
        parsed = make_url(override)
        if parsed.host == "db":
            try:
                socket.getaddrinfo("db", None)
            except OSError:
                parsed = parsed.set(host="localhost")
                return parsed.render_as_string(hide_password=False)
        return override

    dotenv_path = BACKEND_DIR.parent / ".env"
    dotenv_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
    env_map = {k: str(v) for k, v in dotenv_vals.items() if v is not None}
    env_map.update(os.environ)

    db_provider = env_map.get("DB_PROVIDER", "local").strip().lower()
    if db_provider == "neon":
        unpooled = env_map.get("DATABASE_URL_UNPOOLED", "").strip()
        return _normalize_neon_direct_url(unpooled, label="DATABASE_URL_UNPOOLED")

    migrator_user = env_map.get("MIGRATOR_DB_USER", "").strip()
    migrator_pw = env_map.get("MIGRATOR_DB_PASSWORD", "")
    db_name = (
        os.getenv("ALEMBIC_DB_NAME")
        or env_map.get("POSTGRES_DB")
        or "infrapulse"
    ).strip()
    host = (env_map.get("ALEMBIC_DB_HOST") or "localhost").strip()
    if host == "db":
        try:
            socket.getaddrinfo("db", None)
        except OSError:
            host = "localhost"

    if migrator_user and migrator_pw:
        return URL.create(
            "postgresql+psycopg",
            username=migrator_user,
            password=migrator_pw,
            host=host,
            port=int(env_map.get("ALEMBIC_DB_PORT", "5432")),
            database=db_name,
        ).render_as_string(hide_password=False)

    return resolve_database_url()


def _activate_owner_role_if_member(connection: Connection) -> None:
    """Assume non-login ``infrapulse_owner`` inside transaction for non-superuser migrators."""
    is_super = connection.execute(
        text("SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    ).scalar()
    if is_super:
        return
    owner_exists = connection.execute(
        text("SELECT 1 FROM pg_roles WHERE rolname = 'infrapulse_owner'")
    ).scalar()
    if not owner_exists:
        return
    is_member = connection.execute(
        text("SELECT pg_has_role(current_user, 'infrapulse_owner', 'MEMBER')")
    ).scalar()
    if is_member:
        connection.execute(text("SET LOCAL ROLE infrapulse_owner"))


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    context.configure(
        url=get_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        include_object=include_object,
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_database_url()

    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )

        with context.begin_transaction():
            _activate_owner_role_if_member(connection)
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
