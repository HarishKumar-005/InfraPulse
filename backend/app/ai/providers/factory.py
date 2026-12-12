"""Provider factory constructing configured VisionProviders without global state."""
from __future__ import annotations

import httpx

from app.ai.providers.base import VisionProvider
from app.ai.providers.cloudflare_clef import CloudflareClefProvider
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionProviderUnavailableError,
)
from app.core.config import Settings


def build_vision_provider(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None,
) -> VisionProvider:
    """Instantiate the configured VisionProvider using shared application infrastructure.

    Does not make network calls or mutate global provider state. Fails closed if the
    configured provider or its required credentials/runtime dependencies are unavailable.
    """
    if settings.AI_PROVIDER == "cloudflare":
        if http_client is None:
            raise VisionProviderUnavailableError(
                "Shared HTTP client is unavailable for Cloudflare Workers AI.",
                provider_id="cloudflare_workers_ai",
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
                provider_id="cloudflare_workers_ai",
            )
        return CloudflareClefProvider.from_settings(settings, http_client=http_client)

    raise VisionProviderUnavailableError(
        f"Unsupported AI provider '{settings.AI_PROVIDER}'.",
    )
