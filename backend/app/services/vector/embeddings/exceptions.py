"""Exception hierarchy for embedding providers.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
from typing import Optional


class EmbeddingError(Exception):
    """Base exception for all embedding provider operations."""
    pass


class MissingAPIKeyError(EmbeddingError):
    """Raised when an external embedding provider lacks required API credentials."""
    pass


class EmbeddingDimensionMismatchError(EmbeddingError):
    """Raised when a returned embedding vector length does not match expected dimension."""
    pass


class InvalidEmbeddingResponseError(EmbeddingError):
    """Raised when an embedding vector is zero-magnitude, non-finite, unnormalized, or malformed."""
    pass


class UnsupportedEmbeddingProviderError(EmbeddingError):
    """Raised when an unrecognised provider name is requested from the factory."""
    pass


class EmbeddingAPIError(EmbeddingError):
    """Base class for external API failures (sanitizes credentials from message)."""

    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class EmbeddingAuthenticationError(EmbeddingAPIError):
    """Raised on HTTP 401 / 403 authentication failures."""
    pass


class EmbeddingRateLimitError(EmbeddingAPIError):
    """Raised on HTTP 429 rate limit or quota exhaustion."""
    pass


class EmbeddingServiceUnavailableError(EmbeddingAPIError):
    """Raised on HTTP 500 / 503 / 504 or network timeout."""
    pass
