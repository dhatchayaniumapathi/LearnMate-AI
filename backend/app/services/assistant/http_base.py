"""Shared HTTPX REST client helpers for provider-independent LLM adapters.

Phase 5 Multi-Provider Extension: centralizes credential validation, HTTP error
mapping, key-redacting error sanitization, and JSON transport for REST LLM
providers (OpenAI, Groq, Anthropic Claude) without extra SDK dependencies.
"""
import json
import logging
from typing import Any, Dict, Optional

import httpx

from app.core.config import settings
from app.services.assistant.base import BaseLLMProvider
from app.services.assistant.exceptions import (
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRateLimitError,
    AssistantServiceUnavailableError,
)

logger = logging.getLogger(__name__)


class BaseHTTPXLLMProvider(BaseLLMProvider):
    """Reusable HTTPX-based JSON REST implementation helpers for LLM providers."""

    PROVIDER_NAME: str = ""
    DISPLAY_NAME: str = ""
    ENV_KEY_NAME: str = ""
    DEFAULT_BASE_URL: str = ""

    def __init__(
        self,
        api_key: Optional[str],
        default_api_key: str,
        model_name: Optional[str],
        default_model_name: str,
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
    ) -> None:
        raw_key = api_key if api_key is not None else default_api_key
        if not raw_key or not raw_key.strip():
            raise AssistantMissingAPIKeyError(
                f"{self.DISPLAY_NAME} API key is not configured. "
                f"Set {self.ENV_KEY_NAME} in environment or application settings."
            )

        clean_model = (model_name or default_model_name).strip()
        if not clean_model:
            raise ValueError(f"{self.DISPLAY_NAME} model_name cannot be empty.")

        self._api_key = raw_key.strip()
        self._model_name = clean_model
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
        self._base_url = (base_url or self.DEFAULT_BASE_URL).strip().rstrip("/")

    @property
    def provider_name(self) -> str:
        return self.PROVIDER_NAME

    @property
    def model_name(self) -> str:
        return self._model_name

    def _sanitize_error_message(self, status_code: int, response_text: str) -> str:
        """Build a concise HTTP error summary without leaking API credentials."""
        summary = f"{self.DISPLAY_NAME} generation API failed with HTTP {status_code}"
        try:
            data = json.loads(response_text)
        except Exception:
            return summary

        if not isinstance(data, dict):
            return summary

        msg: Optional[str] = None
        err_info = data.get("error")
        if isinstance(err_info, dict) and isinstance(err_info.get("message"), str):
            msg = err_info["message"]
        elif isinstance(data.get("message"), str):
            msg = data["message"]

        if msg:
            redacted = msg.replace(self._api_key, "[REDACTED]")
            summary += f": {redacted}"
        return summary

    async def _post_json(
        self,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """POST JSON to an LLM REST endpoint and return the parsed dictionary body."""
        if self._http_client is not None:
            return await self._send_and_parse(self._http_client, url, headers, payload)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await self._send_and_parse(client, url, headers, payload)

    async def _send_and_parse(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: Dict[str, str],
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute HTTP POST via client and map upstream status or network errors."""
        try:
            response = await client.post(url, headers=headers, json=payload)
        except (httpx.TimeoutException, httpx.NetworkError) as exc:
            logger.error(f"{self.DISPLAY_NAME} API connection error: {type(exc).__name__}")
            raise AssistantServiceUnavailableError(
                f"{self.DISPLAY_NAME} service unavailable due to network/timeout error: {type(exc).__name__}"
            ) from exc
        except Exception as exc:
            logger.error(
                f"Unexpected HTTP client error during {self.DISPLAY_NAME} call: {type(exc).__name__}"
            )
            raise AssistantAPIError(f"Unexpected HTTP client error: {type(exc).__name__}") from exc

        if response.status_code in (401, 403):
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
            raise AssistantGenerationError(
                f"Failed to parse {self.DISPLAY_NAME} response as JSON."
            ) from exc

        if not isinstance(body, dict):
            raise AssistantGenerationError(
                f"Unexpected {self.DISPLAY_NAME} response format: expected JSON object."
            )
        return body
