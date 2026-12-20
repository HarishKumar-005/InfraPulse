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
from app.ai.providers.gemini_explanation import GeminiExplanationProvider
from app.core.config import PLACEHOLDER_CLOUDFLARE_PREFIXES, Settings


def _has_cloudflare_creds(settings: Settings, http_client: httpx.AsyncClient | None) -> bool:
    if http_client is None:
        return False
    account_id = (settings.CLOUDFLARE_ACCOUNT_ID or "").strip()
    token = (
        settings.CLOUDFLARE_API_TOKEN.get_secret_value().strip()
        if settings.CLOUDFLARE_API_TOKEN is not None
        else ""
    )
    if not account_id or not token:
        return False
    lower_acct = account_id.lower()
    lower_tok = token.lower()
    return not any(
        lower_acct.startswith(p) or lower_tok.startswith(p)
        for p in PLACEHOLDER_CLOUDFLARE_PREFIXES
    )


def _has_gemini_creds(settings: Settings, gemini_client: Any | None) -> bool:
    if gemini_client is None:
        return False
    api_key = (
        settings.GEMINI_API_KEY.get_secret_value().strip()
        if settings.GEMINI_API_KEY is not None
        else ""
    )
    if not api_key:
        return False
    lower_key = api_key.lower()
    return not any(lower_key.startswith(p) for p in PLACEHOLDER_CLOUDFLARE_PREFIXES)


def build_classifier_chain(
    settings: Settings,
    *,
    http_client: httpx.AsyncClient | None,
    gemini_client: Any | None = None,
) -> list[VisionProvider]:
    """Build Chain A ordered classifiers (primary first; alternate only if configured)."""
    order: list[str] = [settings.AI_PROVIDER]
    if settings.AI_CLASSIFIER_FALLBACK_ENABLED:
        alt = "gemini" if settings.AI_PROVIDER == "cloudflare" else "cloudflare"
        order.append(alt)

    providers: list[VisionProvider] = []
    for name in order:
        if name == "cloudflare" and _has_cloudflare_creds(settings, http_client) and http_client:
            providers.append(
                CloudflareClefProvider.from_settings(settings, http_client=http_client)
            )
        elif name == "gemini" and _has_gemini_creds(settings, gemini_client):
            providers.append(
                GeminiDecisionProvider.from_settings(settings, client=gemini_client)
            )
    return providers


def build_explanation_chain(
    settings: Settings,
    *,
    gemini_client: Any | None = None,
) -> list[GeminiExplanationProvider]:
    """Build Chain B ordered generative explanation models (Helium strictly gated)."""
    if not settings.AI_EXPLANATIONS_ENABLED:
        return []
    if not _has_gemini_creds(settings, gemini_client):
        return []
    return [
        GeminiExplanationProvider(
            client=gemini_client,
            model_id=model_id,
            max_output_tokens=settings.GEMINI_EXPLANATION_MAX_OUTPUT_TOKENS,
            thinking_level=settings.GEMINI_EXPLANATION_THINKING_LEVEL,
        )
        for model_id in settings.effective_explanation_model_chain
    ]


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
