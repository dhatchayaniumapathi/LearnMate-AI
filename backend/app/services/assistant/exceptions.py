"""Exception hierarchy for AI Study Assistant operations.

Stage 3: AI Study Assistant (RAG Question Answering).
"""
from typing import Optional


class AssistantError(Exception):
    """Base exception for all AI assistant operations."""
    pass


class AssistantMissingAPIKeyError(AssistantError):
    """Raised when the configured LLM provider API key is not configured."""
    pass


class UnsupportedLLMProviderError(AssistantError):
    """Raised when a requested LLM provider name is not registered."""
    pass


class AssistantDocumentNotFoundError(AssistantError):
    """Raised when requested document IDs do not exist or are not owned by the user."""
    pass


class AssistantAPIError(AssistantError):
    """Base exception for external Gemini API communication failures.

    Ensures credentials are never exposed in exception string representations.
    """
    def __init__(self, message: str, status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class AssistantAuthenticationError(AssistantAPIError):
    """Raised on HTTP 401 or 403 authentication failures."""
    pass


class AssistantRateLimitError(AssistantAPIError):
    """Raised on HTTP 429 rate limit or quota exhaustion."""
    pass


class AssistantServiceUnavailableError(AssistantAPIError):
    """Raised on HTTP 500/502/503 or transient network connectivity failures."""
    pass


class AssistantGenerationError(AssistantAPIError):
    """Raised when model returns malformed, empty candidates, or unparsable responses."""
    pass


class AssistantSafetyBlockError(AssistantGenerationError):
    """Raised when model response is blocked by safety filters (e.g. finishReason == SAFETY)."""
    pass
