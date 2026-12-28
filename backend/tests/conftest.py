"""Shared pytest fixtures and isolated test-database/storage routing for backend tests."""
from __future__ import annotations

import os
from collections.abc import Generator
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings
from app.db.session import get_engine, get_session_factory, resolve_database_url
from app.main import create_app
from app.storage.s3_compatible_storage import resolve_s3_connection_params
from tests.db_cleanup import (
    ensure_test_database_ready,
    load_test_env_map,
    resolve_test_db_name,
)


def assert_not_neon_endpoint(url_or_endpoint: str, *, label: str) -> None:
    """Fail closed if default pytest ever points at a Neon hosted DB or storage endpoint."""
    host = (urlparse(url_or_endpoint).hostname or "").lower()
    if host.endswith(".neon.tech"):
        raise RuntimeError(
            f"FAIL-CLOSED: Refusing default pytest startup against hosted Neon {label} "
            f"endpoint '{host}'."
        )


def pytest_configure(config: pytest.Config) -> None:
    """Bind all backend tests strictly to isolated local ``infrapulse_test`` and local S3."""
    _ = config
    test_db = resolve_test_db_name()
    dev_db = (load_test_env_map().get("POSTGRES_DB") or "infrapulse").strip()
    os.environ["DB_PROVIDER"] = "local"
    os.environ["STORAGE_PROVIDER"] = "local_s3"
    os.environ["APP_DB_NAME"] = test_db
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("DATABASE_URL_UNPOOLED", None)
    os.environ.pop("AWS_ENDPOINT_URL_S3", None)
    os.environ.pop("AWS_ACCESS_KEY_ID", None)
    os.environ.pop("AWS_SECRET_ACCESS_KEY", None)
    os.environ.pop("AWS_REGION", None)
    get_settings.cache_clear()
    get_session_factory.cache_clear()
    get_engine.cache_clear()

    resolved_url = resolve_database_url()
    parsed_db = make_url(resolved_url)
    assert_not_neon_endpoint(resolved_url, label="database")
    if (
        parsed_db.database != test_db
        or parsed_db.database == dev_db
        or parsed_db.database == "infrapulse"
    ):
        raise RuntimeError(
            f"FAIL-CLOSED: Refusing pytest startup against database '{parsed_db.database}' "
            f"(expected isolated '{test_db}', dev='{dev_db}')."
        )

    s3_endpoint, _, _ = resolve_s3_connection_params(get_settings())
    assert_not_neon_endpoint(s3_endpoint, label="storage")
    ensure_test_database_ready()


@pytest.fixture()
def test_settings() -> Settings:
    """Return isolated test settings that do not require DB or Phase 3 vision assets."""
    return Settings(
        APP_ENV="test",
        APP_LOG_LEVEL="WARNING",
        DB_PROVIDER="local",
        STORAGE_PROVIDER="local_s3",
        VISION_ENABLED=False,
        VISION_MODEL_PATH="models/does-not-exist.onnx",
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient]:
    """Provide a FastAPI TestClient wired with test settings."""
    app = create_app(settings=test_settings)
    with TestClient(app) as test_client:
        yield test_client
