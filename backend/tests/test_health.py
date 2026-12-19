"""Smoke tests for Phase 1 / Week 1 / Day 1 FastAPI foundation."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_root_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "InfraPulse API",
    }
    assert "X-Request-ID" in response.headers
    assert response.headers["X-Request-ID"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"


def test_api_v1_health_initializes_without_phase3_vision_model(client: TestClient) -> None:
    response = client.get("/api/v1/health", headers={"X-Request-ID": "req-day1-check"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "req-day1-check"
    assert response.json() == {
        "status": "ok",
        "service": "InfraPulse API",
        "environment": "test",
        "vision_enabled": False,
    }


def test_not_found_uses_standard_error_envelope(client: TestClient) -> None:
    response = client.get(
        "/api/v1/nonexistent-endpoint",
        headers={"X-Request-ID": "req-err-404"},
    )

    assert response.status_code == 404
    body = response.json()
    assert body == {
        "error": {
            "code": "NOT_FOUND",
            "message": "Not Found",
            "details": [],
            "request_id": "req-err-404",
        }
    }


def test_production_env_disables_interactive_openapi_docs() -> None:
    prod_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        JWT_SECRET_KEY="prod-rehearsal-only-secret-key-min-32-chars-ok",
        VISION_ENABLED=False,
        AI_INSPECTION_ENABLED=False,
    )
    prod_app = create_app(settings=prod_settings)
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/api/v1/docs").status_code == 404
        assert prod_client.get("/api/v1/redoc").status_code == 404
        assert prod_client.get("/api/v1/openapi.json").status_code == 404
        health_resp = prod_client.get("/api/v1/health")
        assert health_resp.status_code == 200
        assert health_resp.headers["X-Content-Type-Options"] == "nosniff"
