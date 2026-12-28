"""Database engine and session lifecycle management."""
from __future__ import annotations

import os
import socket
from collections.abc import Generator
from functools import lru_cache
from urllib.parse import urlparse

from sqlalchemy import URL, Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


def is_database_quota_error(exc: BaseException) -> bool:
    """Return True when PostgreSQL/Neon reports SQLSTATE 53000 (quota/resources exceeded)."""
    candidates = [exc, getattr(exc, "orig", None)]
    for item in candidates:
        if item is None:
            continue
        sqlstate = getattr(item, "sqlstate", None) or getattr(item, "pgcode", None)
        if str(sqlstate) == "53000":
            return True
        text_msg = str(item).lower()
        if "exceeded the quota" in text_msg or "sqlstate 53000" in text_msg:
            return True
    return False


def resolve_database_url(raw_url: str | None = None) -> str:
    """Resolve the least-privilege runtime DATABASE_URL explicitly per ``DB_PROVIDER``.

    - When ``DB_PROVIDER='neon'``: strictly returns the validated TLS Neon URL from
      ``DATABASE_URL`` (never falls back to ``APP_DB_*`` or ``localhost``).
    - When ``DB_PROVIDER='local'``: preserves existing Compose/host resolution using
      ``APP_DB_*`` and Docker DNS fallback ``db`` -> ``localhost``, refusing accidental
      ``*.neon.tech`` URLs.
    """
    if raw_url:
        parsed = make_url(raw_url)
        if parsed.host == "db":
            try:
                socket.getaddrinfo("db", None)
            except OSError:
                parsed = parsed.set(host="localhost")
                return parsed.render_as_string(hide_password=False)
        return raw_url

    settings = get_settings()
    if settings.DB_PROVIDER == "neon":
        if not settings.DATABASE_URL.strip():
            raise RuntimeError(
                "DATABASE_URL must be configured when DB_PROVIDER='neon'."
            )
        return settings.DATABASE_URL

    env_url = os.getenv("DATABASE_URL", "").strip()
    if env_url:
        env_host = (urlparse(env_url).hostname or "").lower()
        if env_host.endswith(".neon.tech"):
            raise RuntimeError(
                "Refusing '*.neon.tech' DATABASE_URL while DB_PROVIDER='local'. "
                "Set DB_PROVIDER='neon' explicitly for Neon connections."
            )
        parsed = make_url(env_url)
        if parsed.host == "db":
            try:
                socket.getaddrinfo("db", None)
            except OSError:
                parsed = parsed.set(host="localhost")
                return parsed.render_as_string(hide_password=False)
        return env_url

    if settings.APP_DB_USER and settings.APP_DB_PASSWORD:
        db_name = (
            os.getenv("APP_DB_NAME")
            or settings.APP_DB_NAME
            or os.getenv("POSTGRES_DB")
            or settings.POSTGRES_DB
            or "infrapulse"
        ).strip()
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
    """Create and cache a bounded SQLAlchemy Engine without connecting eagerly."""
    settings = get_settings()
    return create_engine(
        resolve_database_url(),
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS,
        pool_recycle=settings.DB_POOL_RECYCLE_SECONDS,
        connect_args={"connect_timeout": settings.DB_CONNECT_TIMEOUT_SECONDS},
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
