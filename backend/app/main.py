"""FastAPI application entry point for InfraPulse."""
from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.ai.providers.errors import VisionProviderError
from app.ai.providers.gemini_decision import build_gemini_sdk_client
from app.ai.routing.circuit_breaker import LocalUsageBudgetTracker, ModelCircuitBreaker
from app.api.v1.error_handlers import register_exception_handlers
from app.api.v1.routers import api_v1_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging, request_id_ctx
from app.core.rate_limiter import SlidingWindowRateLimiter
from app.db.session import get_engine, is_database_quota_error
from app.storage.s3_compatible_storage import (
    S3CompatibleStorageClient,
    StorageAuthError,
    StorageBucketMissingError,
    StorageError,
    StorageQuotaExceededError,
    StorageThrottledError,
)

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
        gemini_client = None
        if resolved_settings.GEMINI_API_KEY is not None and (
            resolved_settings.AI_PROVIDER == "gemini"
            or resolved_settings.AI_CLASSIFIER_FALLBACK_ENABLED
            or resolved_settings.AI_EXPLANATIONS_ENABLED
        ):
            try:
                gemini_client = build_gemini_sdk_client(api_key=resolved_settings.GEMINI_API_KEY)
            except VisionProviderError as exc:
                logger.warning("Gemini SDK client not initialized: %s", exc.message)
        app_instance.state.gemini_client = gemini_client
        try:
            yield
        finally:
            try:
                if gemini_client is not None:
                    await gemini_client.aio.aclose()
            finally:
                await http_client.aclose()

    is_production = resolved_settings.APP_ENV == "production"
    application = FastAPI(
        title="InfraPulse API",
        description="Work-zone coordination and evidence-linked quality assurance",
        version="0.1.0",
        docs_url=None if is_production else "/api/v1/docs",
        redoc_url=None if is_production else "/api/v1/redoc",
        openapi_url=None if is_production else "/api/v1/openapi.json",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.rate_limiter = SlidingWindowRateLimiter()
    application.state.ai_circuit_breaker = ModelCircuitBreaker()
    application.state.ai_budget_tracker = LocalUsageBudgetTracker(
        model_budgets=resolved_settings.resolved_model_quota_budgets(),
    )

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
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "same-origin")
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

    def _run_readiness_checks(cfg: Settings) -> dict[str, str]:
        checks: dict[str, str] = {
            "database": "unavailable",
            "postgis": "unavailable",
            "migrations": "unavailable",
            "storage": "unavailable",
        }
        try:
            engine = get_engine()
            with engine.connect() as conn:
                conn.execute(text("SELECT 1")).scalar_one()
                checks["database"] = "ok"

                has_postgis = conn.execute(
                    text("SELECT 1 FROM pg_extension WHERE extname = 'postgis'")
                ).scalar()
                checks["postgis"] = "ok" if has_postgis else "missing"

                has_alembic = conn.execute(
                    text(
                        "SELECT 1 FROM information_schema.tables "
                        "WHERE table_schema = 'public' AND table_name = 'alembic_version'"
                    )
                ).scalar()
                if not has_alembic:
                    checks["migrations"] = "missing"
                else:
                    current_rev = conn.execute(
                        text("SELECT version_num FROM public.alembic_version")
                    ).scalar()
                    ini_candidates = (
                        Path(__file__).resolve().parents[1] / "alembic.ini",
                        Path.cwd() / "backend" / "alembic.ini",
                        Path.cwd() / "alembic.ini",
                    )
                    ini_path = next((p for p in ini_candidates if p.is_file()), None)
                    if ini_path is not None:
                        expected_head = ScriptDirectory.from_config(
                            AlembicConfig(str(ini_path))
                        ).get_current_head()
                        checks["migrations"] = (
                            "ok" if current_rev == expected_head else "behind"
                        )
                    else:
                        checks["migrations"] = "ok" if current_rev else "missing"
        except Exception as exc:  # noqa: BLE001 - safe readiness probe
            checks["database"] = "quota_exceeded" if is_database_quota_error(exc) else "unavailable"

        try:
            storage = S3CompatibleStorageClient(cfg)
            storage.ensure_bucket_exists(allow_create=False)
            checks["storage"] = "ok"
        except StorageQuotaExceededError:
            checks["storage"] = "quota_exceeded"
        except StorageAuthError:
            checks["storage"] = "auth_failed"
        except StorageBucketMissingError:
            checks["storage"] = "bucket_missing"
        except StorageThrottledError:
            checks["storage"] = "throttled"
        except StorageError:
            checks["storage"] = "unavailable"
        except Exception:  # noqa: BLE001 - safe readiness probe
            checks["storage"] = "unavailable"

        return checks

    @application.get("/readyz", tags=["health"])
    def readiness_check(request: Request) -> JSONResponse:
        """Readiness check verifying DB, PostGIS, Alembic head, and private storage."""
        custom_checker = getattr(request.app.state, "readiness_checker", None)
        checks: dict[str, str] = (
            custom_checker()
            if callable(custom_checker)
            else _run_readiness_checks(resolved_settings)
        )
        all_ok = all(value == "ok" for value in checks.values())
        return JSONResponse(
            status_code=status.HTTP_200_OK if all_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "ready" if all_ok else "not_ready",
                "checks": checks,
            },
        )

    application.include_router(api_v1_router)
    logger.info("InfraPulse API initialised (env=%s)", resolved_settings.APP_ENV)
    return application


app = create_app()
