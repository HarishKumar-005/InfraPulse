"""Alembic migration environment configured for PostgreSQL + PostGIS."""
from __future__ import annotations

import os
import socket
import sys
from logging.config import fileConfig
from pathlib import Path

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


def get_database_url() -> str:
    """Resolve Alembic migration URL via ALEMBIC_DATABASE_URL or MIGRATOR_DB_* credentials.

    Never uses the runtime ``APP_DB_USER`` (which lacks DDL/ownership privileges).
    """
    override = os.getenv("ALEMBIC_DATABASE_URL", "").strip()
    if override:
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
