"""Provider factory and registry for pluggable LLM generation providers.

Phase 5: LLM Gateway Foundation (mirrors EmbeddingProviderRegistry).
"""
from typing import Any, Dict, List, Optional, Type

from app.core.config import settings
from app.services.assistant.anthropic_generator import AnthropicGeneratorService
from app.services.assistant.base import BaseLLMProvider
from app.services.assistant.exceptions import UnsupportedLLMProviderError
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.openai_compatible_generator import (
    GroqGeneratorService,
    OpenAIGeneratorService,
)


class LLMProviderRegistry:
    """Registry maintaining available LLM provider implementations."""

    _registry: Dict[str, Type[BaseLLMProvider]] = {
        "anthropic": AnthropicGeneratorService,
        "gemini": GeminiGeneratorService,
        "groq": GroqGeneratorService,
        "openai": OpenAIGeneratorService,
    }
    _aliases: Dict[str, str] = {
        "claude": "anthropic",
    }

    @classmethod
    def register(cls, name: str, provider_cls: Type[BaseLLMProvider]) -> None:
        """Register an LLM provider class under a lowercase identifier."""
        normalized_name = (name or "").strip().lower()
        if not normalized_name:
            raise ValueError("Provider name cannot be empty.")
        if not isinstance(provider_cls, type) or not issubclass(provider_cls, BaseLLMProvider):
            raise TypeError("provider_cls must be a subclass of BaseLLMProvider.")
        cls._registry[normalized_name] = provider_cls

    @classmethod
    def get(cls, name: Optional[str] = None, **kwargs: Any) -> BaseLLMProvider:
        """Instantiate and return the configured or requested LLM provider."""
        provider_name = (name or settings.LLM_PROVIDER).strip().lower()
        provider_cls = cls._registry.get(provider_name)
        if provider_cls is None:
            canonical = cls._aliases.get(provider_name)
            if canonical:
                provider_cls = cls._registry.get(canonical)
        if provider_cls is None:
            available = sorted(list(cls._registry.keys()))
            raise UnsupportedLLMProviderError(
                f"Unsupported LLM provider: '{provider_name}'. Supported providers: {available}."
            )
        return provider_cls(**kwargs)

    @classmethod
    def list_providers(cls) -> List[str]:
        """List registered LLM provider names."""
        return sorted(list(cls._registry.keys()))


def get_llm_provider(
    name: Optional[str] = None,
    **kwargs: Any,
) -> BaseLLMProvider:
    """Return the configured or requested LLM provider instance."""
    return LLMProviderRegistry.get(name=name, **kwargs)
