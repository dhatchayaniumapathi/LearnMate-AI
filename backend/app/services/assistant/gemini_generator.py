"""Gemini LLM generation service using asynchronous HTTPX REST calls.

Stage 3: AI Study Assistant (RAG Question Answering).
"""
import json
import logging
from typing import Any, Dict, List, Mapping, Optional, Sequence
import httpx

from app.core.config import settings
from app.services.assistant.base import BaseLLMProvider, LLMChatRole
from app.services.assistant.exceptions import (
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRateLimitError,
    AssistantSafetyBlockError,
    AssistantServiceUnavailableError,
)

logger = logging.getLogger(__name__)


class GeminiGeneratorService(BaseLLMProvider):
    """Asynchronous Gemini LLM generation service.

    Adheres strictly to Stage 3 specifications:
    - Default model: 'gemini-2.5-flash' (configurable via settings.ASSISTANT_MODEL)
    - Transport: Async REST calls via httpx.AsyncClient
    - Security: GEMINI_API_KEY is transmitted strictly via the 'x-goog-api-key' header;
      never included in query parameters, log messages, or exception strings.
    - Error mapping: 401/403 -> AuthenticationError, 429 -> RateLimitError,
      5xx/timeout -> ServiceUnavailableError, safety blocks -> SafetyBlockError.
    - Testability: Accepts custom httpx.AsyncClient (e.g. for httpx.MockTransport).
    """

    DEFAULT_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    PROVIDER_NAME: str = "gemini"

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
        raw_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        if not raw_key or not raw_key.strip():
            raise AssistantMissingAPIKeyError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in environment or application settings."
            )
        self._api_key = raw_key.strip()
        self._model_name = model_name or settings.ASSISTANT_MODEL
        self._temperature = (
            temperature if temperature is not None else settings.ASSISTANT_TEMPERATURE
        )
        self._max_output_tokens = (
            max_output_tokens
            if max_output_tokens is not None
            else settings.ASSISTANT_MAX_OUTPUT_TOKENS
        )
        self._timeout = timeout_seconds
        self._http_client = http_client
        self._base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")

    @property
    def provider_name(self) -> str:
        return self.PROVIDER_NAME

    @property
    def model_name(self) -> str:
        return self._model_name

    def _normalize_model_path(self) -> str:
        """Ensure model identifier contains the 'models/' prefix required by the REST API."""
        if self._model_name.startswith("models/"):
            return self._model_name
        return f"models/{self._model_name}"

    def _get_headers(self) -> Dict[str, str]:
        """Headers for Gemini API. Credential is kept strictly in the header."""
        return {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }

    def _sanitize_error_message(self, status_code: int, response_text: str) -> str:
        """Format an error message without exposing credentials or internal secrets."""
        summary = f"Gemini generation API failed with HTTP {status_code}"
        try:
            data = json.loads(response_text)
            if isinstance(data, dict) and "error" in data:
                err_info = data["error"]
                if isinstance(err_info, dict) and "message" in err_info:
                    msg = err_info["message"]
                    if self._api_key not in msg:
                        summary += f": {msg}"
        except Exception:
            pass
        return summary

    async def generate(
        self,
        prompt: str,
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate content from Gemini LLM using REST API.

        Args:
            prompt: User message / constructed prompt.
            system_instruction: Optional system instruction for grounding and safety.

        Returns:
            str: Generated text answer.

        Raises:
            AssistantMissingAPIKeyError: If API key is not configured.
            AssistantAuthenticationError: On HTTP 401/403.
            AssistantRateLimitError: On HTTP 429.
            AssistantServiceUnavailableError: On HTTP 500/502/503/504 or network timeout.
            AssistantSafetyBlockError: If output was blocked by safety filters.
            AssistantGenerationError: If output candidate format is malformed or missing text.
        """
        model_path = self._normalize_model_path()
        url = f"{self._base_url}/{model_path}:generateContent"

        payload: Dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": prompt}],
                }
            ],
            "generationConfig": {
                "temperature": self._temperature,
                "maxOutputTokens": self._max_output_tokens,
            },
        }

        if system_instruction and system_instruction.strip():
            payload["system_instruction"] = {
                "parts": [{"text": system_instruction.strip()}]
            }

        headers = self._get_headers()

        if self._http_client is not None:
            return await self._execute_request(self._http_client, url, headers, payload)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await self._execute_request(client, url, headers, payload)

    def _to_gemini_contents(
        self,
        messages: Sequence[Mapping[str, Any]],
    ) -> List[Dict[str, Any]]:
        """Convert normalized chat turns to Gemini REST contents, preserving legacy parts input."""
        if not messages:
            raise AssistantGenerationError("Chat messages list cannot be empty.")

        formatted_contents: List[Dict[str, Any]] = []
        for turn in messages:
            if not isinstance(turn, Mapping):
                raise AssistantGenerationError("Each chat turn must be a mapping.")

            raw_role = str(turn.get("role", "")).strip().lower()
            if "parts" in turn:
                if raw_role not in (LLMChatRole.USER.value, LLMChatRole.ASSISTANT.value, "model"):
                    raise AssistantGenerationError(f"Unsupported chat turn role: '{raw_role}'.")
                gemini_role = "model" if raw_role == LLMChatRole.ASSISTANT.value else raw_role
                parts = turn.get("parts")
                if not isinstance(parts, list) or not parts:
                    raise AssistantGenerationError("Each chat turn must include non-empty parts.")
                formatted_contents.append({"role": gemini_role, "parts": parts})
                continue

            if raw_role not in (LLMChatRole.USER.value, LLMChatRole.ASSISTANT.value):
                raise AssistantGenerationError(f"Unsupported chat turn role: '{raw_role}'.")
            content = turn.get("content")
            if not isinstance(content, str) or not content.strip():
                raise AssistantGenerationError(
                    "Each chat turn must include non-empty string 'content'."
                )
            gemini_role = "model" if raw_role == LLMChatRole.ASSISTANT.value else "user"
            formatted_contents.append({"role": gemini_role, "parts": [{"text": content}]})

        return formatted_contents

    async def generate_chat(
        self,
        messages: Sequence[Mapping[str, Any]],
        system_instruction: Optional[str] = None,
    ) -> str:
        """Generate content from a multi-turn conversation.

        Accepts normalized messages ``[{"role": "user" | "assistant", "content": "..."}]``
        as well as legacy Gemini-native ``parts`` turns for backwards compatibility.
        """
        formatted_contents = self._to_gemini_contents(messages)

        model_path = self._normalize_model_path()
        url = f"{self._base_url}/{model_path}:generateContent"

        payload: Dict[str, Any] = {
            "contents": formatted_contents,
            "generationConfig": {
                "temperature": self._temperature,
                "maxOutputTokens": self._max_output_tokens,
            },
        }

        if system_instruction and system_instruction.strip():
            payload["system_instruction"] = {
                "parts": [{"text": system_instruction.strip()}]
            }

        headers = self._get_headers()

        if self._http_client is not None:
            return await self._execute_request(self._http_client, url, headers, payload)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await self._execute_request(client, url, headers, payload)

    async def _execute_request(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
    ) -> str:
        """Execute HTTP POST request and process Gemini response."""
        try:
            response = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            logger.error(f"Gemini API connection error: {type(exc).__name__}")
            raise AssistantServiceUnavailableError(
                f"Gemini service unavailable due to network/timeout error: {type(exc).__name__}"
            ) from exc
        except Exception as exc:
            logger.error(f"Unexpected HTTP client error during Gemini call: {type(exc).__name__}")
            raise AssistantAPIError(f"Unexpected HTTP client error: {type(exc).__name__}") from exc

        if response.status_code == 401 or response.status_code == 403:
            raise AssistantAuthenticationError(
                self._sanitize_error_message(response.status_code, response.text),
                status_code=response.status_code,
            )
        if response.status_code == 429:
            raise AssistantRateLimitError(
                self._sanitize_error_message(response.status_code, response.text),
                status_code=response.status_code,
            )
        if response.status_code in (500, 502, 503, 504):
            raise AssistantServiceUnavailableError(
                self._sanitize_error_message(response.status_code, response.text),
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            raise AssistantAPIError(
                self._sanitize_error_message(response.status_code, response.text),
                status_code=response.status_code,
            )

        try:
            body = response.json()
        except Exception as exc:
            raise AssistantGenerationError("Failed to parse Gemini response as JSON.") from exc

        candidates = body.get("candidates")
        if not candidates or not isinstance(candidates, list):
            # Check prompt feedback if available
            prompt_feedback = body.get("promptFeedback", {})
            block_reason = prompt_feedback.get("blockReason")
            if block_reason:
                raise AssistantSafetyBlockError(
                    f"Prompt was blocked by Gemini safety filters: {block_reason}"
                )
            raise AssistantGenerationError("No candidates returned from Gemini generation API.")

        candidate = candidates[0]
        finish_reason = candidate.get("finishReason")
        if finish_reason == "SAFETY":
            raise AssistantSafetyBlockError(
                "Generation response was blocked by Gemini safety filters."
            )
        if finish_reason == "RECITATION":
            raise AssistantGenerationError(
                "Generation was blocked by Gemini due to recitation check."
            )

        content = candidate.get("content", {})
        parts = content.get("parts", [])
        if not parts or not isinstance(parts, list):
            raise AssistantGenerationError("No parts returned in candidate content.")

        text_parts = [p.get("text", "") for p in parts if isinstance(p, dict) and "text" in p]
        result_text = "".join(text_parts).strip()
        if not result_text:
            raise AssistantGenerationError("Candidate content returned empty text.")

        return result_text
