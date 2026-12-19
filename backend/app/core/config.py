"""Application settings validated via Pydantic Settings."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

from app.core.timezone import DEFAULT_APP_TIMEZONE, resolve_zoneinfo

_REPO_ROOT_ENV = Path(__file__).resolve().parents[3] / ".env"

PLACEHOLDER_JWT_PREFIXES = (
    "replace_with_",
    "local_only_replace_with_",
    "dev-only-insecure-secret",
    "changeme",
)
PLACEHOLDER_CLOUDFLARE_PREFIXES = (
    "replace_with_",
    "your_",
    "changeme",
    "example_",
    "paste_",
)


class Settings(BaseSettings):
    """Typed environment configuration matching docs/ARCHITECTURE.md section 12."""

    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT_ENV), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
        hide_input_in_errors=True,
    )

    # Application
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    APP_LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    APP_TIMEZONE: str = DEFAULT_APP_TIMEZONE
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    FRONTEND_BASE_URL: str = "http://localhost:5173"
    API_BASE_URL: str = "http://localhost:8000/api/v1"

    # Database (runtime application role only — never bootstrap superuser or migrator)
    APP_DB_HOST: str | None = None
    APP_DB_PORT: int = Field(default=5432, ge=1, le=65535)
    APP_DB_NAME: str | None = None
    APP_DB_USER: str | None = None
    APP_DB_PASSWORD: str | None = None
    POSTGRES_DB: str = "infrapulse"
    DATABASE_URL: str = ""

    # Authentication
    JWT_SECRET_KEY: str = "test-only-ephemeral-secret-not-for-production-use-32c"
    JWT_ALGORITHM: Literal["HS256"] = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(
        default=30,
        ge=1,
        le=1440,
        validation_alias=AliasChoices(
            "JWT_ACCESS_TOKEN_EXPIRE_MINUTES",
            "ACCESS_TOKEN_EXPIRE_MINUTES",
        ),
    )
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    AUTH_REFRESH_COOKIE_NAME: str = "infrapulse_refresh_token"
    AUTH_REFRESH_COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    AUTH_REFRESH_COOKIE_SECURE: bool | None = None
    AUTH_REFRESH_COOKIE_PATH: str = "/api/v1/auth"
    ARGON2_TIME_COST: int = Field(default=3, ge=1)
    ARGON2_MEMORY_COST: int = Field(default=65536, ge=8192)

    # SeaweedFS / S3
    S3_ENDPOINT_URL: str = "http://localhost:8333"
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "infrapulse-evidence"
    S3_ACCESS_KEY_ID: str = "infrapulse-local-key"
    S3_SECRET_ACCESS_KEY: str = "infrapulse-local-secret"
    S3_PRESIGNED_URL_TTL_SECONDS: int = 300

    # Upload limits
    MAX_UPLOAD_BYTES: int = 10_485_760
    ALLOWED_IMAGE_TYPES: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["image/jpeg", "image/png"]
    )
    MAX_IMAGE_WIDTH: int = 4096
    MAX_IMAGE_HEIGHT: int = 4096
    MAX_IMAGE_PIXELS: int = 16_777_216

    # Advisory PostGIS geofence verification threshold (aligned with Geo-01 100 m warning)
    GEOFENCE_MAX_ACCURACY_M: float = Field(default=100.0, gt=0.0, le=100_000.0)

    # Vision (legacy ONNX placeholder — disabled by default)
    VISION_ENABLED: bool = False
    VISION_MODEL_PATH: str = "models/yolox_s_pothole.onnx"
    VISION_MODEL_NAME: str = "yolox-s-pothole"
    VISION_MODEL_VERSION: str = "unconfigured"
    VISION_CONFIDENCE_THRESHOLD: float = 0.25
    VISION_INPUT_WIDTH: int = 640
    VISION_INPUT_HEIGHT: int = 640
    VISION_TIMEOUT_SECONDS: int = 15
    VISION_MAX_CONCURRENCY: int = 2
    VISION_EXECUTION_PROVIDER: Literal["CPUExecutionProvider"] = "CPUExecutionProvider"

    # AI Inspection (Cloudflare Workers AI / Google Gemini Decisions — disabled by default)
    AI_INSPECTION_ENABLED: bool = False
    AI_PROVIDER: Literal["cloudflare", "gemini"] = "cloudflare"
    AI_MODEL_ID: str = "@cf/cloudflare/clef-flash"
    AI_POLICY_VERSION: str = "2026-12-v2"
    AI_PREPROCESSING_VERSION: str = "ai-prep-v1"
    AI_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0.0, le=60.0)
    AI_READ_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0.0, le=120.0)
    AI_MAX_CONCURRENCY: int = Field(default=2, ge=1, le=20)
    AI_MAX_RETRIES: int = Field(default=2, ge=0, le=5)

    # AI in-memory image derivative limits (original SeaweedFS evidence remains immutable)
    AI_IMAGE_MAX_DIMENSION: int = Field(default=1536, ge=256, le=4096)
    AI_IMAGE_MAX_BYTES: int = Field(default=2_097_152, ge=65_536, le=10_485_760)
    AI_IMAGE_MAX_PIXELS: int = Field(default=16_777_216, ge=65_536, le=40_000_000)
    AI_IMAGE_JPEG_QUALITY: int = Field(default=88, ge=70, le=95)

    # Backend-only Cloudflare credentials (optional while AI_INSPECTION_ENABLED=false)
    CLOUDFLARE_ACCOUNT_ID: str | None = Field(default=None, repr=False)
    CLOUDFLARE_API_TOKEN: SecretStr | None = None

    # Backend-only Google Gemini API credentials (optional while AI_INSPECTION_ENABLED=false)
    GEMINI_API_KEY: SecretStr | None = None
    GEMINI_MODEL: str = "gemini-decision-2"

    # Development-only demo seeding (CLI only; must stay disabled outside local dev)
    DEMO_SEED_ENABLED: bool = False
    DEMO_ADMIN_PASSWORD: str | None = None
    DEMO_SUPERVISOR_PASSWORD: str | None = None
    DEMO_ENGINEER_PASSWORD: str | None = None
    DEMO_INSPECTOR_PASSWORD: str | None = None
    DEMO_PLATFORM_ADMIN_PASSWORD: str | None = None

    # Standard configurable SMTP delivery for project onboarding invitations
    SMTP_ENABLED: bool = False
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, ge=1, le=65535)
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_USE_SSL: bool = False
    SMTP_FROM_EMAIL: str = ""
    SMTP_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=60)
    INVITATION_EXPIRE_HOURS: int = Field(default=72, ge=1, le=720)

    # Rate-limit protection for auth & onboarding endpoints
    AUTH_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=30, ge=1, le=1000)
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)
    INVITATION_RATE_LIMIT_MAX_ATTEMPTS: int = Field(default=20, ge=1, le=1000)
    INVITATION_RATE_LIMIT_WINDOW_SECONDS: int = Field(default=60, ge=1, le=3600)

    @property
    def ACCESS_TOKEN_EXPIRE_MINUTES(self) -> int:
        """Backward-compatible alias for JWT_ACCESS_TOKEN_EXPIRE_MINUTES."""
        return self.JWT_ACCESS_TOKEN_EXPIRE_MINUTES

    @property
    def refresh_cookie_secure(self) -> bool:
        """Use Secure cookies outside local dev/test unless explicitly overridden."""
        if self.AUTH_REFRESH_COOKIE_SECURE is not None:
            return self.AUTH_REFRESH_COOKIE_SECURE
        return self.APP_ENV in ("staging", "production")

    @property
    def allowed_csrf_origins(self) -> set[str]:
        """Normalized trusted origins for cookie-authenticated auth endpoints."""
        origins: set[str] = set()
        for raw in [*self.CORS_ORIGINS, self.FRONTEND_BASE_URL]:
            parsed = urlparse(raw.strip())
            if parsed.scheme and parsed.netloc:
                origins.add(f"{parsed.scheme.lower()}://{parsed.netloc.lower()}")
        return origins

    @field_validator("CORS_ORIGINS", "ALLOWED_IMAGE_TYPES", mode="before")
    @classmethod
    def _parse_csv_list(cls, value: object) -> list[str]:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("[") and stripped.endswith("]"):
                import json

                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in stripped.split(",") if item.strip()]
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        raise ValueError("Expected comma-separated string or list of strings.")

    @field_validator("APP_TIMEZONE")
    @classmethod
    def _validate_app_timezone(cls, value: str) -> str:
        resolved = resolve_zoneinfo(value)
        return resolved.key

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def _validate_jwt_secret(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters.")
        return stripped

    @field_validator("AI_MODEL_ID", "AI_POLICY_VERSION", "AI_PREPROCESSING_VERSION", "GEMINI_MODEL")
    @classmethod
    def _validate_non_blank_ai_setting(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("AI configuration identifiers must not be blank.")
        return stripped

    @field_validator("CLOUDFLARE_ACCOUNT_ID", mode="before")
    @classmethod
    def _clean_cloudflare_account_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        raise ValueError("CLOUDFLARE_ACCOUNT_ID must be a string.")

    @field_validator("CLOUDFLARE_API_TOKEN", "GEMINI_API_KEY", mode="before")
    @classmethod
    def _clean_secret_ai_token(cls, value: object) -> SecretStr | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            stripped = value.get_secret_value().strip()
            return SecretStr(stripped) if stripped else None
        if isinstance(value, str):
            stripped = value.strip()
            return SecretStr(stripped) if stripped else None
        raise ValueError("AI API token/key must be a string or SecretStr.")

    def model_post_init(self, __context: object) -> None:
        if not self.DATABASE_URL.strip():
            if self.APP_DB_USER and self.APP_DB_PASSWORD:
                db_name = (self.APP_DB_NAME or self.POSTGRES_DB or "infrapulse").strip()
                db_host = (self.APP_DB_HOST or "localhost").strip()
                self.DATABASE_URL = URL.create(
                    "postgresql+psycopg",
                    username=self.APP_DB_USER.strip(),
                    password=self.APP_DB_PASSWORD,
                    host=db_host,
                    port=self.APP_DB_PORT,
                    database=db_name,
                ).render_as_string(hide_password=False)
            else:
                self.DATABASE_URL = (
                    "postgresql+psycopg://infrapulse_runtime:local_dev_password@localhost:5432/infrapulse"
                )
        if self.APP_ENV in ("staging", "production"):
            lowered = self.JWT_SECRET_KEY.lower()
            if any(lowered.startswith(prefix) for prefix in PLACEHOLDER_JWT_PREFIXES) or (
                lowered == "test-only-ephemeral-secret-not-for-production-use-32c"
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must not use a sample or default secret outside test/dev."
                )
        if self.AI_INSPECTION_ENABLED and self.AI_PROVIDER == "cloudflare":
            account_id = (self.CLOUDFLARE_ACCOUNT_ID or "").strip()
            token_val = (
                self.CLOUDFLARE_API_TOKEN.get_secret_value().strip()
                if self.CLOUDFLARE_API_TOKEN is not None
                else ""
            )
            if not account_id or not token_val:
                raise ValueError(
                    "CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN must be configured "
                    "when AI_INSPECTION_ENABLED is true."
                )
            lowered_account = account_id.lower()
            lowered_token = token_val.lower()
            if any(
                lowered_account.startswith(prefix) or lowered_token.startswith(prefix)
                for prefix in PLACEHOLDER_CLOUDFLARE_PREFIXES
            ):
                raise ValueError(
                    "Cloudflare credentials must not use placeholder values when "
                    "AI_INSPECTION_ENABLED is true."
                )
        if self.AI_INSPECTION_ENABLED and self.AI_PROVIDER == "gemini":
            gemini_key = (
                self.GEMINI_API_KEY.get_secret_value().strip()
                if self.GEMINI_API_KEY is not None
                else ""
            )
            if not gemini_key:
                raise ValueError(
                    "GEMINI_API_KEY must be configured when AI_INSPECTION_ENABLED is true "
                    "and AI_PROVIDER is 'gemini'."
                )
            lowered_gemini = gemini_key.lower()
            if any(lowered_gemini.startswith(prefix) for prefix in PLACEHOLDER_CLOUDFLARE_PREFIXES):
                raise ValueError(
                    "GEMINI_API_KEY must not use placeholder values when "
                    "AI_INSPECTION_ENABLED is true."
                )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
