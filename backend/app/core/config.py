"""Application settings validated via Pydantic Settings."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

from app.core.timezone import DEFAULT_APP_TIMEZONE, resolve_zoneinfo
from app.schemas.capture import Policy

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


# Disallowed generative explanation model prefixes / IDs per AI-03 policy
DISALLOWED_GEMINI_EXPLANATION_MODELS = (
    "gemini-3.6-flash",
    "gemini-2.5",
    "gemini-4",
)


class ModelQuotaBudget(BaseModel):
    """Conservative local RPM/TPM/RPD guardrails for a single AI model."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rpm: int = Field(ge=1, le=100_000)
    tpm: int = Field(ge=1000, le=100_000_000)
    rpd: int = Field(ge=1, le=10_000_000)


def _default_model_quota_budgets() -> dict[str, ModelQuotaBudget]:
    """Conservative local RPM/TPM/RPD defaults for built-in Chain A and Chain B models.

    Documented provenance (approximate client-side guardrails; provider responses remain
    authoritative):
    - ``gemini-decision-2`` (Chain A): Official Google Gemini Decisions API Free Tier
      limits (200 RPM / 50,000 TPM / 10,000 RPD per Google AI Studio API project).
    - ``@cf/cloudflare/clef-flash`` (Chain A): Cloudflare Workers AI documents 500 RPM
      and a shared free allocation of 10,000 Neurons/day (3,455 Neurons per 1M input
      tokens, ~2.89M input tokens/day). Cloudflare does NOT publish native TPM or RPD
      caps; ``tpm=250_000`` and ``rpd=1_000`` are conservative local guardrails derived
      from that Neurons budget (~1,500–2,000 input tokens/photo).
    - ``gemini-3.5-flash-lite``, ``gemini-3.1-flash-lite``, ``gemini-3.8-flash`` (Chain B):
      Verified Google AI Studio free-tier limits.

    Lifecycle note:
    - ``gemini-3.1-flash-lite`` is scheduled for shutdown on May 7, 2027 and is
      retained solely as a temporary fallback.
    """
    return {
        "gemini-decision-2": ModelQuotaBudget(rpm=200, tpm=50_000, rpd=10_000),
        "@cf/cloudflare/clef-flash": ModelQuotaBudget(rpm=500, tpm=250_000, rpd=1_000),
        "gemini-3.5-flash-lite": ModelQuotaBudget(rpm=15, tpm=250_000, rpd=500),
        "gemini-3.1-flash-lite": ModelQuotaBudget(rpm=15, tpm=250_000, rpd=500),
        "gemini-3.8-flash": ModelQuotaBudget(rpm=5, tpm=250_000, rpd=20),
    }


# Verified AI Studio quota for optional Gemini Helium (used for validation messages/docs only;
# never auto-applied when GEMINI_HELIUM_ENABLED=true without explicit configuration).
GEMINI_HELIUM_VERIFIED_QUOTA = ModelQuotaBudget(rpm=5, tpm=250_000, rpd=20)
GEMINI_3_1_SHUTDOWN_DATE = "2027-05-07"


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

    # Database provider & pooling (explicit 'local' vs 'neon')
    DB_PROVIDER: Literal["local", "neon"] = "local"
    DATABASE_URL_UNPOOLED: str = ""
    DB_POOL_SIZE: int = Field(default=5, ge=1, le=50)
    DB_MAX_OVERFLOW: int = Field(default=5, ge=0, le=50)
    DB_POOL_TIMEOUT_SECONDS: int = Field(default=30, ge=1, le=120)
    DB_POOL_RECYCLE_SECONDS: int = Field(default=300, ge=30, le=3600)
    DB_CONNECT_TIMEOUT_SECONDS: int = Field(default=10, ge=1, le=60)

    # Database (local runtime application role — ignored when DB_PROVIDER='neon')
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

    # Private S3-compatible evidence storage ('local_s3' SeaweedFS vs 'neon_s3' Neon Object Storage)
    STORAGE_PROVIDER: Literal["local_s3", "neon_s3"] = "local_s3"
    S3_ENDPOINT_URL: str = "http://localhost:8333"
    S3_REGION: str = "us-east-1"
    S3_BUCKET: str = "infrapulse-evidence"
    S3_ACCESS_KEY_ID: str = "infrapulse-local-key"
    S3_SECRET_ACCESS_KEY: str = "infrapulse-local-secret"
    S3_PRESIGNED_URL_TTL_SECONDS: int = 300
    S3_REQUEST_CHECKSUM_CALCULATION: Literal["when_supported", "when_required"] | None = None
    S3_RESPONSE_CHECKSUM_VALIDATION: Literal["when_supported", "when_required"] | None = None

    # Neon Object Storage (backend-only AWS_* env vars; used only when STORAGE_PROVIDER='neon_s3')
    AWS_ENDPOINT_URL_S3: str = ""
    AWS_REGION: str = ""
    AWS_ACCESS_KEY_ID: SecretStr | None = None
    AWS_SECRET_ACCESS_KEY: SecretStr | None = None

    # Upload limits
    FIELD_CAPTURE: Policy = Field(default_factory=Policy)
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
    # Non-secret logical quota scope identifying the upstream Google AI Studio API project
    # (quotas are shared across all InfraPulse projects calling that API project).
    GEMINI_QUOTA_SCOPE_ID: str = "google-ai-studio-default"
    # Non-secret logical quota scope for Cloudflare Workers AI account (if distinct)
    CLOUDFLARE_QUOTA_SCOPE_ID: str = "cloudflare-workers-ai-default"

    # AI-03: Dual-chain failover & multimodal explanation settings (all safe defaults)
    AI_CLASSIFIER_FALLBACK_ENABLED: bool = True
    AI_EXPLANATIONS_ENABLED: bool = False
    AI_EXPLAIN_SATISFIED_CRITERIA: bool = False
    GEMINI_EXPLANATION_MODEL_CHAIN: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "gemini-3.8-flash",
            "gemini-3.5-flash-lite",
            # Temporary fallback only — scheduled shutdown May 7, 2027.
            "gemini-3.1-flash-lite",
        ]
    )
    GEMINI_HELIUM_ENABLED: bool = False
    GEMINI_HELIUM_MODEL: str = "gemini-helium"
    GEMINI_EXPLANATION_MAX_OUTPUT_TOKENS: int = Field(default=1200, ge=128, le=8192)
    GEMINI_EXPLANATION_THINKING_LEVEL: Literal["MINIMAL", "LOW", "MEDIUM", "HIGH"] = "LOW"
    AI_MODEL_CHAIN_MAX_ATTEMPTS_PER_MODEL: int = Field(default=1, ge=1, le=5)
    AI_MODEL_CHAIN_MAX_FALLBACKS: int = Field(default=3, ge=0, le=10)
    AI_MODEL_CHAIN_MAX_TOTAL_ATTEMPTS: int = Field(default=4, ge=1, le=20)
    AI_MODEL_QUOTA_BUDGETS: Annotated[dict[str, ModelQuotaBudget], NoDecode] = Field(
        default_factory=_default_model_quota_budgets
    )
    # Explicit per-model limits required before enabling Gemini Helium
    # (verified AI Studio quota: 5 RPM, 250000 TPM, 20 RPD).
    GEMINI_HELIUM_RPM: int | None = Field(default=None, ge=1, le=100_000)
    GEMINI_HELIUM_TPM: int | None = Field(default=None, ge=1000, le=100_000_000)
    GEMINI_HELIUM_RPD: int | None = Field(default=None, ge=1, le=10_000_000)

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

    @field_validator(
        "CORS_ORIGINS",
        "ALLOWED_IMAGE_TYPES",
        "GEMINI_EXPLANATION_MODEL_CHAIN",
        mode="before",
    )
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

    @field_validator(
        "AI_MODEL_ID",
        "AI_POLICY_VERSION",
        "AI_PREPROCESSING_VERSION",
        "GEMINI_MODEL",
        "GEMINI_HELIUM_MODEL",
        "GEMINI_QUOTA_SCOPE_ID",
        "CLOUDFLARE_QUOTA_SCOPE_ID",
    )
    @classmethod
    def _validate_non_blank_ai_setting(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("AI configuration identifiers must not be blank.")
        return stripped

    @field_validator("GEMINI_EXPLANATION_MODEL_CHAIN")
    @classmethod
    def _validate_explanation_model_chain(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in value:
            model_id = raw.strip()
            if not model_id:
                continue
            lowered = model_id.lower()
            if any(
                lowered == d or lowered.startswith(f"{d}-") or lowered.startswith(f"{d}.")
                for d in DISALLOWED_GEMINI_EXPLANATION_MODELS
            ):
                raise ValueError(
                    f"Model '{model_id}' is excluded from "
                    "GEMINI_EXPLANATION_MODEL_CHAIN by AI-03 policy."
                )
            if model_id not in seen:
                seen.add(model_id)
                cleaned.append(model_id)
        return cleaned

    @field_validator("AUTH_REFRESH_COOKIE_SECURE", mode="before")
    @classmethod
    def _clean_optional_cookie_secure(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("GEMINI_HELIUM_RPM", "GEMINI_HELIUM_TPM", "GEMINI_HELIUM_RPD", mode="before")
    @classmethod
    def _clean_optional_helium_int(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("AI_MODEL_QUOTA_BUDGETS", mode="before")
    @classmethod
    def _parse_model_quota_budgets(cls, value: object) -> dict[str, ModelQuotaBudget]:
        if value is None or value == "":
            return _default_model_quota_budgets()
        raw_map: object = value
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return _default_model_quota_budgets()
            raw_map = json.loads(stripped)
        if not isinstance(raw_map, dict):
            raise ValueError("AI_MODEL_QUOTA_BUDGETS must be a JSON object keyed by model ID.")
        parsed: dict[str, ModelQuotaBudget] = {}
        for k, v in raw_map.items():
            model_key = str(k).strip()
            if not model_key:
                raise ValueError("AI_MODEL_QUOTA_BUDGETS keys must be non-blank model IDs.")
            if isinstance(v, ModelQuotaBudget):
                parsed[model_key] = v
            elif isinstance(v, dict):
                parsed[model_key] = ModelQuotaBudget.model_validate(v)
            else:
                raise ValueError(
                    f"AI_MODEL_QUOTA_BUDGETS[{model_key!r}] must specify {{rpm, tpm, rpd}}."
                )
        return parsed

    @property
    def effective_explanation_model_chain(self) -> list[str]:
        """Return ordered explanation models including Helium only when explicitly enabled."""
        models = list(self.GEMINI_EXPLANATION_MODEL_CHAIN)
        if self.AI_INSPECTION_ENABLED:
            # Fail closed unless active Chain A classifier model(s) have explicit quota config.
            for model_id in self.active_classifier_models:
                self.resolve_model_quota_budget(model_id)
        if self.GEMINI_HELIUM_ENABLED:
            helium = self.GEMINI_HELIUM_MODEL.strip()
            if helium and helium not in models:
                models.append(helium)
        return models

    def resolve_model_quota_budget(self, model_id: str) -> ModelQuotaBudget:
        """Return explicit RPM/TPM/RPD guardrail for ``model_id``.

        Never assigns permissive global defaults to Helium or unlisted models.
        """
        cleaned = model_id.strip()
        if cleaned in self.AI_MODEL_QUOTA_BUDGETS:
            return self.AI_MODEL_QUOTA_BUDGETS[cleaned]
        if cleaned == self.GEMINI_HELIUM_MODEL.strip():
            if (
                self.GEMINI_HELIUM_RPM is None
                or self.GEMINI_HELIUM_TPM is None
                or self.GEMINI_HELIUM_RPD is None
            ):
                raise ValueError(
                    f"Explicit quota configuration is required for '{cleaned}' "
                    "(set GEMINI_HELIUM_RPM, GEMINI_HELIUM_TPM, and GEMINI_HELIUM_RPD — "
                    "verified AI Studio quota is 5 RPM / 250000 TPM / 20 RPD — or add an "
                    "entry in AI_MODEL_QUOTA_BUDGETS)."
                )
            return ModelQuotaBudget(
                rpm=self.GEMINI_HELIUM_RPM,
                tpm=self.GEMINI_HELIUM_TPM,
                rpd=self.GEMINI_HELIUM_RPD,
            )
        raise ValueError(
            f"Explicit quota configuration is required for model '{cleaned}' "
            "in AI_MODEL_QUOTA_BUDGETS; refusing to assign permissive defaults."
        )

    def resolve_provider_quota_scope(self, provider_id: str) -> str:
        """Return stable non-secret upstream quota scope ID for ``provider_id``.

        Never returns API keys, tokens, or InfraPulse project UUIDs.
        """
        pid = provider_id.strip().lower()
        if pid == "google_gemini":
            return self.GEMINI_QUOTA_SCOPE_ID.strip()
        if pid == "cloudflare_workers_ai":
            return self.CLOUDFLARE_QUOTA_SCOPE_ID.strip()
        return f"{pid}-default" if pid else "default"

    def _has_non_placeholder_cloudflare(self) -> bool:
        account_id = (self.CLOUDFLARE_ACCOUNT_ID or "").strip()
        token_val = (
            self.CLOUDFLARE_API_TOKEN.get_secret_value().strip()
            if self.CLOUDFLARE_API_TOKEN is not None
            else ""
        )
        if not account_id or not token_val:
            return False
        la, lt = account_id.lower(), token_val.lower()
        return not any(
            la.startswith(p) or lt.startswith(p) for p in PLACEHOLDER_CLOUDFLARE_PREFIXES
        )

    def _has_non_placeholder_gemini(self) -> bool:
        key_val = (
            self.GEMINI_API_KEY.get_secret_value().strip()
            if self.GEMINI_API_KEY is not None
            else ""
        )
        if not key_val:
            return False
        lk = key_val.lower()
        return not any(lk.startswith(p) for p in PLACEHOLDER_CLOUDFLARE_PREFIXES)

    @property
    def active_classifier_models(self) -> list[str]:
        """Return enabled Chain A classifier model IDs requiring explicit quota config."""
        if not self.AI_INSPECTION_ENABLED:
            return []
        models: list[str] = []
        primary = self.AI_MODEL_ID if self.AI_PROVIDER == "cloudflare" else self.GEMINI_MODEL
        if primary.strip():
            models.append(primary.strip())
        if self.AI_CLASSIFIER_FALLBACK_ENABLED:
            if self.AI_PROVIDER == "cloudflare" and self._has_non_placeholder_gemini():
                alt = self.GEMINI_MODEL.strip()
            elif self.AI_PROVIDER == "gemini" and self._has_non_placeholder_cloudflare():
                alt = self.AI_MODEL_ID.strip()
            else:
                alt = ""
            if alt and alt not in models:
                models.append(alt)
        return models

    def resolved_model_quota_budgets(self) -> dict[str, ModelQuotaBudget]:
        """Return explicit per-model quota map covering active Chain A and Chain B models."""
        resolved = dict(self.AI_MODEL_QUOTA_BUDGETS)
        for model_id in (*self.active_classifier_models, *self.effective_explanation_model_chain):
            if model_id not in resolved:
                resolved[model_id] = self.resolve_model_quota_budget(model_id)
        return resolved

    @field_validator("CLOUDFLARE_ACCOUNT_ID", mode="before")
    @classmethod
    def _clean_cloudflare_account_id(cls, value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, str):
            stripped = value.strip()
            return stripped if stripped else None
        raise ValueError("CLOUDFLARE_ACCOUNT_ID must be a string.")

    # Payment Phase 2 provider foundation (fail-closed; live mode hard-blocked in Increment 1)
    PAYMENT_PROVIDER_MODE: Literal["disabled", "sandbox", "live"] = "disabled"
    PAYMENT_PROVIDER_ID: str = "local_sandbox"
    PAYMENT_PROVIDER_TIMEOUT_SECONDS: float = Field(default=10.0, ge=1.0, le=60.0)
    PAYMENT_PROVIDER_MAX_RETRIES: int = Field(default=2, ge=0, le=3)
    PAYMENT_WEBHOOK_SECRET: SecretStr | None = None
    PAYMENT_WEBHOOK_REPLAY_WINDOW_SECONDS: int = Field(default=300, ge=30, le=900)

    @field_validator("PAYMENT_WEBHOOK_SECRET", mode="before")
    @classmethod
    def _clean_payment_webhook_secret(cls, value: object) -> SecretStr | None:
        if value is None:
            return None
        if isinstance(value, SecretStr):
            stripped = value.get_secret_value().strip()
            return SecretStr(stripped) if stripped else None
        if isinstance(value, str):
            stripped = value.strip()
            return SecretStr(stripped) if stripped else None
        raise ValueError("PAYMENT_WEBHOOK_SECRET must be a string or SecretStr.")

    @field_validator(
        "S3_REQUEST_CHECKSUM_CALCULATION",
        "S3_RESPONSE_CHECKSUM_VALIDATION",
        mode="before",
    )
    @classmethod
    def _clean_optional_checksum_mode(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "CLOUDFLARE_API_TOKEN",
        "GEMINI_API_KEY",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        mode="before",
    )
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
        raise ValueError("Secret credential value must be a string or SecretStr.")

    @staticmethod
    def _validate_neon_postgres_url(
        raw_url: str,
        *,
        label: str,
        require_pooler: bool,
        forbid_pooler: bool,
        forbid_owner_user: bool = False,
    ) -> str:
        cleaned = raw_url.strip()
        if not cleaned:
            raise ValueError(f"{label} must be configured when DB_PROVIDER='neon'.")
        if cleaned.startswith("postgres://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgres://") :]
        elif cleaned.startswith("postgresql://"):
            cleaned = "postgresql+psycopg://" + cleaned[len("postgresql://") :]
        parsed = urlparse(cleaned)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "postgresql+psycopg" or not host:
            raise ValueError(f"{label} must be a valid PostgreSQL URL for DB_PROVIDER='neon'.")
        if host in ("localhost", "127.0.0.1", "db"):
            raise ValueError(
                f"{label} must not target local host '{host}' when DB_PROVIDER='neon'."
            )
        if require_pooler and "-pooler" not in host:
            raise ValueError(
                f"{label} must use the Neon pooled hostname ('-pooler') in production runtime."
            )
        if forbid_pooler and "-pooler" in host:
            raise ValueError(
                f"{label} must use the Neon direct hostname (without '-pooler')."
            )
        if forbid_owner_user and (parsed.username or "").lower() == "neondb_owner":
            raise ValueError(
                f"{label} must use a least-privilege runtime role, not 'neondb_owner'."
            )
        params = dict(parse_qsl(parsed.query, keep_blank_values=True))
        sslmode = params.get("sslmode", "").lower()
        if sslmode in ("disable", "allow", "prefer"):
            raise ValueError(
                f"{label} uses insecure sslmode='{sslmode}'; TLS ('sslmode=require') is required."
            )
        if not sslmode:
            params["sslmode"] = "require"
            cleaned = urlunparse(parsed._replace(query=urlencode(params)))
        return cleaned

    def model_post_init(self, __context: object) -> None:
        if self.DB_PROVIDER == "neon":
            self.DATABASE_URL = self._validate_neon_postgres_url(
                self.DATABASE_URL,
                label="DATABASE_URL",
                require_pooler=(self.APP_ENV == "production"),
                forbid_pooler=False,
                forbid_owner_user=(self.APP_ENV == "production"),
            )
            if self.DATABASE_URL_UNPOOLED.strip():
                self.DATABASE_URL_UNPOOLED = self._validate_neon_postgres_url(
                    self.DATABASE_URL_UNPOOLED,
                    label="DATABASE_URL_UNPOOLED",
                    require_pooler=False,
                    forbid_pooler=True,
                )
        else:
            raw_db_url = self.DATABASE_URL.strip()
            raw_host = (urlparse(raw_db_url).hostname or "").lower() if raw_db_url else ""
            is_neon_host = raw_host.endswith(".neon.tech")
            if is_neon_host and self.APP_DB_USER and self.APP_DB_PASSWORD:
                # Ignore .env-pulled Neon DATABASE_URL when explicitly running DB_PROVIDER='local'.
                raw_db_url = ""
            elif is_neon_host:
                raise ValueError(
                    "Refusing a '*.neon.tech' DATABASE_URL when DB_PROVIDER='local'. "
                    "Set DB_PROVIDER='neon' explicitly for hosted Neon connections."
                )
            if not raw_db_url:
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
            else:
                self.DATABASE_URL = raw_db_url

        if self.STORAGE_PROVIDER == "neon_s3":
            s3_endpoint = (self.AWS_ENDPOINT_URL_S3 or "").strip()
            if not s3_endpoint and self.S3_ENDPOINT_URL.strip().startswith("https://"):
                s3_endpoint = self.S3_ENDPOINT_URL.strip()
            parsed_s3 = urlparse(s3_endpoint)
            s3_host = (parsed_s3.hostname or "").lower()
            if parsed_s3.scheme != "https" or not s3_host:
                raise ValueError(
                    "AWS_ENDPOINT_URL_S3 must be an HTTPS URL when STORAGE_PROVIDER='neon_s3'."
                )
            if s3_host in ("localhost", "127.0.0.1", "seaweedfs"):
                raise ValueError(
                    "Refusing local storage endpoint when STORAGE_PROVIDER='neon_s3'."
                )
            if not (self.AWS_REGION or self.S3_REGION or "").strip():
                raise ValueError("AWS_REGION must be configured when STORAGE_PROVIDER='neon_s3'.")
            if not self.S3_BUCKET.strip():
                raise ValueError("S3_BUCKET must be configured when STORAGE_PROVIDER='neon_s3'.")
            aws_ak = (
                self.AWS_ACCESS_KEY_ID.get_secret_value().strip()
                if self.AWS_ACCESS_KEY_ID is not None
                else ""
            )
            aws_sk = (
                self.AWS_SECRET_ACCESS_KEY.get_secret_value().strip()
                if self.AWS_SECRET_ACCESS_KEY is not None
                else ""
            )
            if not aws_ak or not aws_sk:
                raise ValueError(
                    "AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY must be set when "
                    "STORAGE_PROVIDER='neon_s3'."
                )
            if aws_ak == "infrapulse-local-key" or aws_sk == "infrapulse-local-secret":
                raise ValueError(
                    "Local placeholder S3 credentials are forbidden when "
                    "STORAGE_PROVIDER='neon_s3'."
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
        if self.AI_INSPECTION_ENABLED:
            # Fail closed unless active Chain A classifier model(s) have explicit quota config.
            for model_id in self.active_classifier_models:
                self.resolve_model_quota_budget(model_id)
        if self.GEMINI_HELIUM_ENABLED:
            # Fail closed unless Helium has explicit RPM/TPM/RPD limits configured.
            self.resolve_model_quota_budget(self.GEMINI_HELIUM_MODEL)
        if self.AI_EXPLANATIONS_ENABLED:
            for model_id in self.effective_explanation_model_chain:
                self.resolve_model_quota_budget(model_id)
        if self.PAYMENT_PROVIDER_MODE == "live":
            raise ValueError(
                "PAYMENT_PROVIDER_MODE='live' is blocked in Payment Phase 2 Increment 1 "
                "pending regulatory, legal, contractual, and external stakeholder approvals."
            )
        if self.PAYMENT_PROVIDER_MODE == "sandbox" and self.APP_ENV == "production":
            raise ValueError(
                "PAYMENT_PROVIDER_MODE='sandbox' must not be enabled when APP_ENV='production'."
            )
        if (
            self.PAYMENT_PROVIDER_MODE == "sandbox"
            and self.PAYMENT_PROVIDER_ID != "local_sandbox"
        ):
            raise ValueError(
                f"Unsupported sandbox PAYMENT_PROVIDER_ID='{self.PAYMENT_PROVIDER_ID}'. "
                "Only 'local_sandbox' is implemented in Increment 1."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
