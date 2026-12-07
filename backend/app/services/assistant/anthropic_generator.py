"""Anthropic Claude REST LLM provider adapter via the Messages API.

Phase 5 Multi-Provider Extension: implements BaseLLMProvider using httpx.AsyncClient
with credentials restricted to the 'x-api-key' header.
"""
from typing import Any, Dict, Mapping, Optional, Sequence

import httpx

from app.core.config import settings
from app.services.assistant.base import LLMChatRole, normalize_chat_messages
from app.services.assistant.exceptions import (
    AssistantGenerationError,
    AssistantSafetyBlockError,
)
from app.services.assistant.http_base import BaseHTTPXLLMProvider


class AnthropicGeneratorService(BaseHTTPXLLMProvider):
    """Asynchronous Anthropic Claude LLM service backed by ``/v1/messages``."""

    PROVIDER_NAME: str = "anthropic"
    DISPLAY_NAME: str = "Anthropic"
    ENV_KEY_NAME: str = "ANTHROPIC_API_KEY"
    DEFAULT_BASE_URL: str = "https://api.anthropic.com/v1"
    DEFAULT_API_VERSION: str = "2023-06-01"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
        anthropic_version: Optional[str] = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            default_api_key=settings.ANTHROPIC_API_KEY,
            model_name=model_name,
            default_model_name=settings.ANTHROPIC_MODEL,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
            base_url=base_url,
        )
        self._anthropic_version = (
            anthropic_version or self.DEFAULT_API_VERSION
        ).strip()

    async def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a single-turn completion via the Anthropic Messages API."""
        return await self.generate_chat(
            messages=[{"role": LLMChatRole.USER.value, "content": prompt}],
            system_instruction=system_instruction,
        )

    async def generate_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a multi-turn response from normalized ``user``/``assistant`` turns."""
        try:
            normalized_turns = normalize_chat_messages(messages)
        except ValueError as exc:
            raise AssistantGenerationError(str(exc)) from exc

        url = f"{self._base_url}/messages"
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": self._anthropic_version,
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": self._model_name,
            "messages": normalized_turns,
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
        }
        if system_instruction and system_instruction.strip():
            payload["system"] = system_instruction.strip()

        body = await self._post_json(url=url, headers=headers, payload=payload)
        return self._extract_response_text(body)

    def _extract_response_text(self, body: Dict[str, Any]) -> str:
        """Extract assistant text blocks from an Anthropic Messages API response."""
        if body.get("stop_reason") == "refusal":
            raise AssistantSafetyBlockError(
                "Generation response was blocked by Anthropic safety filters."
            )

        content_blocks = body.get("content")
        if not content_blocks or not isinstance(content_blocks, list):
            raise AssistantGenerationError(
                "No content blocks returned from Anthropic generation API."
            )

        text_parts = [
            block.get("text", "")
            for block in content_blocks
            if isinstance(block, dict)
            and block.get("type", "text") == "text"
            and isinstance(block.get("text"), str)
        ]
        result_text = "".join(text_parts).strip()
        if not result_text:
            raise AssistantGenerationError(
                "Anthropic content blocks returned empty text."
            )
        return result_text
