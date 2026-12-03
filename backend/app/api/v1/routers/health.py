"""Liveness and API v1 health endpoints."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.api.v1.dependencies import get_app_settings
from app.core.config import Settings

router = APIRouter(tags=["health"])


class HealthResponse(BaseModel):
    """Stable liveness check payload."""

    status: str
    service: str
    environment: str
    vision_enabled: bool


@router.get("/health", response_model=HealthResponse, summary="API v1 liveness check")
def api_v1_health(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> HealthResponse:
    """Return service liveness without requiring DB or Phase 3 vision model files."""
    return HealthResponse(
        status="ok",
        service="InfraPulse API",
        environment=settings.APP_ENV,
        vision_enabled=settings.VISION_ENABLED,
    )
