"""AI Study Assistant service package.

Stage 3: AI Study Assistant & Phase 5 LLM Gateway Foundation.
"""
from app.services.assistant.base import (
    BaseLLMProvider,
    LLMChatRole,
    normalize_chat_messages,
)
from app.services.assistant.exceptions import (
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantDocumentNotFoundError,
    AssistantError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRateLimitError,
    AssistantSafetyBlockError,
    AssistantServiceUnavailableError,
    UnsupportedLLMProviderError,
)
from app.services.assistant.factory import LLMProviderRegistry, get_llm_provider
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService

__all__ = [
    "AssistantError",
    "AssistantMissingAPIKeyError",
    "UnsupportedLLMProviderError",
    "AssistantAPIError",
    "AssistantAuthenticationError",
    "AssistantRateLimitError",
    "AssistantServiceUnavailableError",
    "AssistantGenerationError",
    "AssistantSafetyBlockError",
    "AssistantDocumentNotFoundError",
    "BaseLLMProvider",
    "LLMChatRole",
    "normalize_chat_messages",
    "LLMProviderRegistry",
    "get_llm_provider",
    "GeminiGeneratorService",
    "AssistantRAGService",
]
