"""FastAPI application entry point for InfraPulse."""
from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.error_handlers import register_exception_handlers
from app.api.v1.routers import api_v1_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limiter import SlidingWindowRateLimiter

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the InfraPulse FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.APP_LOG_LEVEL)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(
                connect=resolved_settings.AI_CONNECT_TIMEOUT_SECONDS,
                read=resolved_settings.AI_READ_TIMEOUT_SECONDS,
                write=10.0,
                pool=5.0,
            ),
        )
        app_instance.state.http_client = http_client
        try:
            yield
        finally:
            await http_client.aclose()

    application = FastAPI(
        title="InfraPulse API",
        description="Work-zone coordination and evidence-linked quality assurance",
        version="0.1.0",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
        openapi_url="/api/v1/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.rate_limiter = SlidingWindowRateLimiter()

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )

    @application.middleware("http")
    async def attach_request_id(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        raw_request_id = request.headers.get("X-Request-ID", "").strip()
        request_id = raw_request_id if raw_request_id else str(uuid.uuid4())
        request.state.request_id = request_id
        token = request_id_ctx.set(request_id)
        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            request_id_ctx.reset(token)

    register_exception_handlers(application)

    @application.get("/health", tags=["health"])
    def health_check() -> dict[str, str]:
        """Root liveness endpoint retained for container health checks."""
        return {
            "status": "ok",
            "service": "InfraPulse API",
        }

    application.include_router(api_v1_router)
    logger.info("InfraPulse API initialised (env=%s)", resolved_settings.APP_ENV)
    return application


app = create_app()
