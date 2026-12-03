"""Shared pytest fixtures for backend foundation tests."""
from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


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
