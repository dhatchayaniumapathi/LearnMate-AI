"""Provider-neutral LLM gateway interface and standardized chat message types.

Phase 5: LLM Gateway Foundation.
"""
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Sequence


class LLMChatRole(str, Enum):
    """Standardized provider-neutral chat turn roles."""
    USER = "user"
    ASSISTANT = "assistant"


class BaseLLMProvider(ABC):
    """Abstract base interface for text and multi-turn chat LLM providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Canonical lowercase provider identifier (e.g., 'gemini')."""
        raise NotImplementedError

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Configured model identifier used by this provider instance."""
        raise NotImplementedError

    @abstractmethod
    async def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a single-turn completion from a prompt and optional system instruction."""
        raise NotImplementedError

    @abstractmethod
    async def generate_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a response from an ordered multi-turn conversation.

        Callers should provide normalized messages:
            [{"role": "user" | "assistant", "content": "<non-empty text>"}, ...]
        """
        raise NotImplementedError


def normalize_chat_messages(messages: Sequence[Mapping[str, Any]]) -> List[Dict[str, str]]:
    """Validate and normalize provider-neutral chat messages into canonical dicts.

    Accepts standardized turns ``{"role": "user" | "assistant", "content": "..."}``.
    Raises ValueError if empty or malformed.
    """
    if not messages:
        raise ValueError("Chat messages list cannot be empty.")

    normalized: List[Dict[str, str]] = []
    for turn in messages:
        if not isinstance(turn, Mapping):
            raise ValueError("Each chat turn must be a mapping.")
        role = str(turn.get("role", "")).strip().lower()
        if role not in (LLMChatRole.USER.value, LLMChatRole.ASSISTANT.value):
            raise ValueError(f"Unsupported chat turn role: '{role}'.")
        content = turn.get("content")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Each chat turn must include a non-empty string 'content'.")
        normalized.append({"role": role, "content": content})
    return normalized
