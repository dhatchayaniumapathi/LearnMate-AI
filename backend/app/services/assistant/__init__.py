"""AI Study Assistant service package.

Stage 3: AI Study Assistant (RAG Question Answering).
"""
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
)
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService

__all__ = [
    "AssistantError",
    "AssistantMissingAPIKeyError",
    "AssistantAPIError",
    "AssistantAuthenticationError",
    "AssistantRateLimitError",
    "AssistantServiceUnavailableError",
    "AssistantGenerationError",
    "AssistantSafetyBlockError",
    "AssistantDocumentNotFoundError",
    "GeminiGeneratorService",
    "AssistantRAGService",
]
