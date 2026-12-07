"""OpenAI and Groq REST LLM provider adapters via Chat Completions API.

Phase 5 Multi-Provider Extension: uses BaseHTTPXLLMProvider to support OpenAI
and Groq without extra third-party SDK dependencies.
"""
from typing import Any, Dict, List, Mapping, Optional, Sequence

import httpx

from app.core.config import settings
from app.services.assistant.base import LLMChatRole, normalize_chat_messages
from app.services.assistant.exceptions import (
    AssistantGenerationError,
    AssistantSafetyBlockError,
)
from app.services.assistant.http_base import BaseHTTPXLLMProvider


class OpenAICompatibleGeneratorService(BaseHTTPXLLMProvider):
    """Shared generator for OpenAI-compatible ``/chat/completions`` REST APIs."""

    async def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a single-turn completion from a prompt and optional system instruction."""
        return await self.generate_chat(
            messages=[{"role": LLMChatRole.USER.value, "content": prompt}],
            system_instruction=system_instruction,
        )

    async def generate_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate a response from normalized ``user``/``assistant`` chat turns."""
        try:
            normalized_turns = normalize_chat_messages(messages)
        except ValueError as exc:
            raise AssistantGenerationError(str(exc)) from exc

        api_messages: List[Dict[str, str]] = []
        if system_instruction and system_instruction.strip():
            api_messages.append(
                {"role": "system", "content": system_instruction.strip()}
            )
        api_messages.extend(normalized_turns)

        url = f"{self._base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": self._model_name,
            "messages": api_messages,
            "temperature": self._temperature,
            "max_tokens": self._max_output_tokens,
        }

        body = await self._post_json(url=url, headers=headers, payload=payload)
        return self._extract_choice_text(body)

    def _extract_choice_text(self, body: Dict[str, Any]) -> str:
        """Validate Chat Completions JSON response and extract assistant text."""
        choices = body.get("choices")
        if not choices or not isinstance(choices, list) or not isinstance(choices[0], dict):
            raise AssistantGenerationError(
                f"No choices returned from {self.DISPLAY_NAME} generation API."
            )

        choice = choices[0]
        if choice.get("finish_reason") == "content_filter":
            raise AssistantSafetyBlockError(
                f"Generation response was blocked by {self.DISPLAY_NAME} content filters."
            )

        message = choice.get("message")
        if not isinstance(message, dict):
            raise AssistantGenerationError(
                f"Missing message object in {self.DISPLAY_NAME} choice."
            )

        content = message.get("content")
        if isinstance(content, list):
            parts = [
                part.get("text", "")
                for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            ]
            text = "".join(parts).strip()
        elif isinstance(content, str):
            text = content.strip()
        else:
            text = ""

        if not text:
            refusal = message.get("refusal")
            if isinstance(refusal, str) and refusal.strip():
                raise AssistantSafetyBlockError(
                    f"Generation response was blocked by {self.DISPLAY_NAME} safety filters."
                )
            raise AssistantGenerationError(
                f"{self.DISPLAY_NAME} candidate message returned empty content."
            )
        return text


class OpenAIGeneratorService(OpenAICompatibleGeneratorService):
    """OpenAI REST LLM generation service using Chat Completions API."""

    PROVIDER_NAME: str = "openai"
    DISPLAY_NAME: str = "OpenAI"
    ENV_KEY_NAME: str = "OPENAI_API_KEY"
    DEFAULT_BASE_URL: str = "https://api.openai.com/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            default_api_key=settings.OPENAI_API_KEY,
            model_name=model_name,
            default_model_name=settings.OPENAI_MODEL,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
            base_url=base_url,
        )


class GroqGeneratorService(OpenAICompatibleGeneratorService):
    """Groq REST LLM generation service using Groq's OpenAI-compatible endpoint."""

    PROVIDER_NAME: str = "groq"
    DISPLAY_NAME: str = "Groq"
    ENV_KEY_NAME: str = "GROQ_API_KEY"
    DEFAULT_BASE_URL: str = "https://api.groq.com/openai/v1"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
    ) -> None:
        super().__init__(
            api_key=api_key,
            default_api_key=settings.GROQ_API_KEY,
            model_name=model_name,
            default_model_name=settings.GROQ_MODEL,
            temperature=temperature,
            max_output_tokens=max_output_tokens,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
            base_url=base_url,
        )
