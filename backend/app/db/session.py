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
    """Resolve the least-privilege runtime DATABASE_URL across Compose and host execution.

    Never reads cluster bootstrap (``POSTGRES_USER`` / ``POSTGRES_PASSWORD``),
    migration (``MIGRATOR_DB_*``), or test-administrator credentials. Inside Docker
    Compose, ``db`` resolves via container DNS; on host runs (``pytest`` / CLI), ``db``
    falls back cleanly to ``localhost`` while honoring ``APP_DB_*`` environment settings.
    """
    if raw_url:
        base_url = raw_url
    else:
        env_url = os.getenv("DATABASE_URL", "").strip()
        if env_url:
            base_url = env_url
        else:
            settings = get_settings()
            if settings.APP_DB_USER and settings.APP_DB_PASSWORD:
                from sqlalchemy import URL

                db_name = (
                    os.getenv("APP_DB_NAME")
                    or settings.APP_DB_NAME
                    or os.getenv("POSTGRES_DB")
                    or settings.POSTGRES_DB
                    or "infrapulse"
                ).strip()
                dotenv_path = Path(__file__).resolve().parents[3] / ".env"
                dotenv_vals = dotenv_values(dotenv_path) if dotenv_path.is_file() else {}
                host_candidate = (
                    os.getenv("APP_DB_HOST")
                    or settings.APP_DB_HOST
                    or "localhost"
                ).strip()
                if host_candidate == "db":
                    try:
                        socket.getaddrinfo("db", None)
                    except OSError:
                        host_candidate = "localhost"
                _ = dotenv_vals  # Settings already loads .env; keep host-resolution clean.
                return URL.create(
                    "postgresql+psycopg",
                    username=settings.APP_DB_USER.strip(),
                    password=settings.APP_DB_PASSWORD,
                    host=host_candidate,
                    port=settings.APP_DB_PORT,
                    database=db_name,
                ).render_as_string(hide_password=False)
            base_url = settings.DATABASE_URL

    parsed = make_url(base_url)
    if parsed.host == "db":
        try:
            socket.getaddrinfo("db", None)
        except OSError:
            parsed = parsed.set(host="localhost")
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
