"""Database engine and session lifecycle management."""
from __future__ import annotations

import os
import socket
from collections.abc import Generator
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def resolve_database_url(raw_url: str | None = None) -> str:
    """Resolve DATABASE_URL consistently across Docker Compose and host execution.

    Inside Docker Compose networking, ``db`` resolves via container DNS and the
    configured URL is used unchanged. When running on the host (CLI, tests, or
    Alembic) where ``db`` does not resolve, fall back to ``localhost`` and align
    PostgreSQL credentials with ``POSTGRES_*`` environment/.env entries just as
    docker-compose.yml does.
    """
    base_url = raw_url or get_settings().DATABASE_URL
    parsed = make_url(base_url)
    if parsed.host == "db":
        try:
            socket.getaddrinfo("db", None)
        except OSError:
            dotenv_path = Path(__file__).resolve().parents[3] / ".env"
            dotenv_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
            env_map = {**dotenv_vals, **os.environ}
            parsed = parsed.set(
                host="localhost",
                username=env_map.get("POSTGRES_USER") or parsed.username,
                password=env_map.get("POSTGRES_PASSWORD") or parsed.password,
                database=env_map.get("POSTGRES_DB") or parsed.database,
            )
            return parsed.render_as_string(hide_password=False)
    return base_url


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create and cache the SQLAlchemy Engine without connecting eagerly at import time."""
    return create_engine(
        resolve_database_url(),
        pool_pre_ping=True,
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return configured SQLAlchemy session factory."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def get_db() -> Generator[Session]:
    """Yield a database session per request and always close it."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
