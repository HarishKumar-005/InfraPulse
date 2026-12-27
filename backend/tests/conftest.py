"""Shared pytest fixtures and isolated test-database routing for backend tests."""
from __future__ import annotations

import os
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from app.db.session import get_engine, get_session_factory, resolve_database_url
from app.main import create_app
from tests.db_cleanup import (
    ensure_test_database_ready,
    load_test_env_map,
    resolve_test_db_name,
)


def pytest_configure(config: pytest.Config) -> None:
    """Bind all backend tests to the isolated disposable ``infrapulse_test`` database."""
    _ = config
    test_db = resolve_test_db_name()
    dev_db = (load_test_env_map().get("POSTGRES_DB") or "infrapulse").strip()
    os.environ["APP_DB_NAME"] = test_db
    os.environ.pop("DATABASE_URL", None)
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
    resolved_db = make_url(resolve_database_url()).database
    if resolved_db != test_db or resolved_db == dev_db or resolved_db == "infrapulse":
        raise RuntimeError(
            f"FAIL-CLOSED: Refusing pytest startup against database '{resolved_db}' "
            f"(expected isolated '{test_db}', dev='{dev_db}')."
        )
    ensure_test_database_ready()


@pytest.fixture()
def test_settings() -> Settings:
    """Return isolated test settings that do not require DB or Phase 3 vision assets."""
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        VISION_ENABLED=False,
        VISION_MODEL_PATH="models/does-not-exist.onnx",
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient]:
    """Provide a FastAPI TestClient wired with test settings."""
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
