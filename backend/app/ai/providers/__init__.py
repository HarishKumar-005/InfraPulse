"""Provider-independent vision provider contracts and normalized exception types."""
from __future__ import annotations

from app.ai.providers.base import (
    CriterionFinding,
    ImageInput,
    InspectionCriterionRequest,
    ProviderUsageMetadata,
    VisionInspectionRequest,
    VisionInspectionResult,
    VisionProvider,
)
from app.ai.providers.errors import (
    VisionAuthenticationError,
    VisionInvalidRequestError,
    VisionInvalidResponseError,
    VisionPermissionError,
    VisionProviderError,
    VisionProviderUnavailableError,
    VisionRateLimitError,
    VisionTemporaryUpstreamError,
    VisionTimeoutError,
)

__all__ = [
    "CriterionFinding",
    "ImageInput",
    "InspectionCriterionRequest",
    "ProviderUsageMetadata",
    "VisionAuthenticationError",
    "VisionInspectionRequest",
    "VisionInspectionResult",
    "VisionInvalidRequestError",
    "VisionInvalidResponseError",
    "VisionPermissionError",
    "VisionProvider",
    "VisionProviderError",
    "VisionProviderUnavailableError",
    "VisionRateLimitError",
    "VisionTemporaryUpstreamError",
    "VisionTimeoutError",
]
