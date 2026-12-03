"""Smoke tests for Phase 1 / Week 1 / Day 1 FastAPI foundation."""
from __future__ import annotations

from fastapi.testclient import TestClient


def test_root_health_returns_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "InfraPulse API",
    }
    assert "X-Request-ID" in response.headers
    assert response.headers["X-Request-ID"]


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
