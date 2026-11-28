"""Embeddings subsystem exports.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
from app.services.vector.embeddings.base import (
    FLOAT_TOLERANCE,
    ZERO_MAGNITUDE_THRESHOLD,
    BaseEmbeddingProvider,
    EmbeddingTaskType,
    normalize_l2,
    validate_embedding_vector,
)
from app.services.vector.embeddings.exceptions import (
    EmbeddingAPIError,
    EmbeddingAuthenticationError,
    EmbeddingDimensionMismatchError,
    EmbeddingError,
    EmbeddingRateLimitError,
    EmbeddingServiceUnavailableError,
    InvalidEmbeddingResponseError,
    MissingAPIKeyError,
    UnsupportedEmbeddingProviderError,
)
from app.services.vector.embeddings.factory import (
    EmbeddingProviderRegistry,
    get_embedding_provider,
)
from app.services.vector.embeddings.gemini import GeminiEmbeddingProvider
from app.services.vector.embeddings.mock import MockEmbeddingProvider

__all__ = [
    "FLOAT_TOLERANCE",
    "ZERO_MAGNITUDE_THRESHOLD",
    "BaseEmbeddingProvider",
    "EmbeddingTaskType",
    "normalize_l2",
    "validate_embedding_vector",
    "EmbeddingError",
    "MissingAPIKeyError",
    "EmbeddingDimensionMismatchError",
    "InvalidEmbeddingResponseError",
    "UnsupportedEmbeddingProviderError",
    "EmbeddingAPIError",
    "EmbeddingAuthenticationError",
    "EmbeddingRateLimitError",
    "EmbeddingServiceUnavailableError",
    "GeminiEmbeddingProvider",
    "MockEmbeddingProvider",
    "EmbeddingProviderRegistry",
    "get_embedding_provider",
]
