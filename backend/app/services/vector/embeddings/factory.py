"""Provider factory and registry for pluggable embedding providers.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
from typing import Any, Dict, Optional, Type

from app.core.config import settings
from app.services.vector.embeddings.base import BaseEmbeddingProvider
from app.services.vector.embeddings.exceptions import UnsupportedEmbeddingProviderError
from app.services.vector.embeddings.gemini import GeminiEmbeddingProvider
from app.services.vector.embeddings.mock import MockEmbeddingProvider


class EmbeddingProviderRegistry:
    """Registry maintaining available embedding provider implementations."""

    _registry: Dict[str, Type[BaseEmbeddingProvider]] = {
        "gemini": GeminiEmbeddingProvider,
        "mock": MockEmbeddingProvider,
    }

    @classmethod
    def register(cls, name: str, provider_cls: Type[BaseEmbeddingProvider]) -> None:
        """Register a new provider class under a lowercase identifier."""
        cls._registry[name.strip().lower()] = provider_cls

    @classmethod
    def get(cls, name: Optional[str] = None, **kwargs: Any) -> BaseEmbeddingProvider:
        """Instantiate and return the configured or requested embedding provider."""
        provider_name = (name or settings.EMBEDDING_PROVIDER).strip().lower()
        provider_cls = cls._registry.get(provider_name)
        if provider_cls is None:
            available = sorted(list(cls._registry.keys()))
            raise UnsupportedEmbeddingProviderError(
                f"Unsupported embedding provider: '{provider_name}'. Supported providers: {available}."
            )
        return provider_cls(**kwargs)

    @classmethod
    def list_providers(cls) -> list[str]:
        """List registered provider names."""
        return sorted(list(cls._registry.keys()))


def get_embedding_provider(
    name: Optional[str] = None, **kwargs: Any
) -> BaseEmbeddingProvider:
    """Convenience function returning the requested or default embedding provider."""
    return EmbeddingProviderRegistry.get(name=name, **kwargs)
