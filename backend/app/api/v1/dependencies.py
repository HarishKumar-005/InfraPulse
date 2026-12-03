"""Shared FastAPI dependencies for API v1."""
from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db


def get_app_settings(request: Request) -> Settings:
    """Provide application settings bound to the current FastAPI app instance."""
    app_settings = getattr(request.app.state, "settings", None)
    if isinstance(app_settings, Settings):
        return app_settings
    return get_settings()


def get_db_session() -> Generator[Session]:
    """Provide request-scoped database session dependency."""
    yield from get_db()
