"""Provider factory constructing configured VisionProviders without global state."""
from __future__ import annotations

from typing import Any

import httpx

from app.ai.providers.base import VisionProvider
from app.ai.providers.cloudflare_clef import CLOUDFLARE_PROVIDER_ID, CloudflareClefProvider
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionProviderUnavailableError,
)
from app.ai.providers.gemini_decision import (
    GEMINI_PROVIDER_ID,
    GeminiDecisionProvider,
)
from app.core.config import PLACEHOLDER_CLOUDFLARE_PREFIXES, Settings


def resolve_active_ai_provider_metadata(settings: Settings) -> tuple[str, str]:
    """Return non-secret ``(provider_id, model_id)`` for the active provider configuration."""
    if settings.AI_PROVIDER == "gemini":
        return GEMINI_PROVIDER_ID, settings.GEMINI_MODEL
    if settings.AI_PROVIDER == "cloudflare":
        return CLOUDFLARE_PROVIDER_ID, settings.AI_MODEL_ID
    raise VisionProviderUnavailableError(
        f"Unsupported AI provider '{settings.AI_PROVIDER}'.",
    )


def build_vision_provider(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None,
    gemini_client: Any | None = None,
) -> VisionProvider:
    """Instantiate the configured VisionProvider using shared application infrastructure.

    Does not make network calls or mutate global provider state. Fails closed if the
    configured provider or its required credentials/runtime dependencies are unavailable.
    """
    if settings.AI_PROVIDER == "cloudflare":
        if http_client is None:
            raise VisionProviderUnavailableError(
                "Shared HTTP client is unavailable for Cloudflare Workers AI.",
                provider_id=CLOUDFLARE_PROVIDER_ID,
            )
        account_id = (settings.CLOUDFLARE_ACCOUNT_ID or "").strip()
        token = (
            settings.CLOUDFLARE_API_TOKEN.get_secret_value().strip()
            if settings.CLOUDFLARE_API_TOKEN is not None
            else ""
        )
        if not account_id or not token:
            raise VisionAuthenticationError(
                "Cloudflare Workers AI credentials are not configured.",
                provider_id=CLOUDFLARE_PROVIDER_ID,
            )
        return CloudflareClefProvider.from_settings(settings, http_client=http_client)

    if settings.AI_PROVIDER == "gemini":
        api_key = (
            settings.GEMINI_API_KEY.get_secret_value().strip()
            if settings.GEMINI_API_KEY is not None
            else ""
        )
        if not api_key or any(
            api_key.lower().startswith(prefix) for prefix in PLACEHOLDER_CLOUDFLARE_PREFIXES
        ):
            raise VisionAuthenticationError(
                "Google Gemini API key is not configured.",
                provider_id=GEMINI_PROVIDER_ID,
            )
        if gemini_client is None:
            raise VisionProviderUnavailableError(
                "Shared Gemini Decisions SDK client is unavailable.",
                provider_id=GEMINI_PROVIDER_ID,
            )
        return GeminiDecisionProvider.from_settings(settings, client=gemini_client)

    raise VisionProviderUnavailableError(
        f"Unsupported AI provider '{settings.AI_PROVIDER}'.",
    )
