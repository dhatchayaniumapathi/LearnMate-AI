"""Google Gemini embedding provider using direct REST API via httpx.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
from typing import Any, Dict, List, Optional, Sequence
import httpx

from app.core.config import settings
from app.services.vector.embeddings.base import (
    BaseEmbeddingProvider,
    EmbeddingTaskType,
    normalize_l2,
    validate_embedding_vector,
)
from app.services.vector.embeddings.exceptions import (
    EmbeddingAPIError,
    EmbeddingAuthenticationError,
    EmbeddingRateLimitError,
    EmbeddingServiceUnavailableError,
    InvalidEmbeddingResponseError,
    MissingAPIKeyError,
)


class GeminiEmbeddingProvider(BaseEmbeddingProvider):
    """Gemini API embedding implementation using REST via httpx.AsyncClient.

    Adheres strictly to Process 6 specifications:
    - Provider name: 'gemini'
    - Default model: 'models/gemini-embedding-001'
    - Output dimension: 768 (requested via outputDimensionality)
    - Task types: RETRIEVAL_DOCUMENT for chunks, RETRIEVAL_QUERY for search
    - Batch splitting: chunks larger than MAX_BATCH_SIZE (100) are sequentially sub-batched
    - Credential safety: API key is passed via 'x-goog-api-key' header, never exposed in URLs or exceptions
    - Mathematical safety: vectors are checked for finite values, non-zero magnitude, and L2 normalized
    """

    MAX_BATCH_SIZE: int = 100
    DEFAULT_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: Optional[str] = None,
        model_name: Optional[str] = None,
        dimension: Optional[int] = None,
        timeout_seconds: float = 30.0,
        http_client: Optional[httpx.AsyncClient] = None,
        base_url: Optional[str] = None,
    ) -> None:
        raw_key = api_key if api_key is not None else settings.GEMINI_API_KEY
        if not raw_key or not raw_key.strip():
            raise MissingAPIKeyError(
                "Gemini API key is not configured. Set GEMINI_API_KEY in environment or application settings."
            )
        self._api_key = raw_key.strip()
        self._model_name = model_name or settings.EMBEDDING_MODEL
        self._dimension = dimension if dimension is not None else settings.EMBEDDING_DIMENSION
        self._timeout = timeout_seconds
        self._http_client = http_client
        self._base_url = (base_url or self.DEFAULT_BASE_URL).rstrip("/")

    @property
    def provider_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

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
        """Format an error message without exposing credentials or internal query strings."""
        summary = f"Gemini embedding API failed with HTTP {status_code}"
        try:
            import json
            data = json.loads(response_text)
            if isinstance(data, dict) and "error" in data:
                err_info = data["error"]
                if isinstance(err_info, dict) and "message" in err_info:
                    msg = err_info["message"]
                    # Never include key strings if upstream echoes anything
                    if self._api_key not in msg:
                        summary += f": {msg}"
        except Exception:
            pass
        return summary

    def _process_raw_vector(self, raw_values: Sequence[float]) -> List[float]:
        """Validate raw vector dimension, finite values, non-zero magnitude, and apply L2 norm."""
        if not isinstance(raw_values, (list, tuple)):
            raise InvalidEmbeddingResponseError(
                f"Expected vector values list, got {type(raw_values).__name__}."
            )
        # Validate raw values are finite, match expected dimension, and are non-zero
        validate_embedding_vector(
            vector=raw_values,
            expected_dimension=self._dimension,
            require_normalized=False,
        )
        # Compute L2 normalization
        normalized = normalize_l2(raw_values)
        # Verify post-normalization unit length
        validate_embedding_vector(
            vector=normalized,
            expected_dimension=self._dimension,
            require_normalized=True,
        )
        return normalized

    async def _post_request(self, endpoint_url: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute HTTP POST request with error mapping and credential protection."""
        headers = self._get_headers()
        try:
            if self._http_client is not None:
                response = await self._http_client.post(
                    endpoint_url,
                    json=payload,
                    headers=headers,
                    timeout=self._timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(
                        endpoint_url,
                        json=payload,
                        headers=headers,
                    )
        except httpx.TimeoutException as exc:
            raise EmbeddingServiceUnavailableError(
                "Gemini embedding API request timed out."
            ) from exc
        except httpx.RequestError as exc:
            raise EmbeddingServiceUnavailableError(
                f"Gemini embedding network connection error: {exc.__class__.__name__}."
            ) from exc

        if response.is_error:
            status = response.status_code
            err_msg = self._sanitize_error_message(status, response.text)
            if status in (401, 403):
                raise EmbeddingAuthenticationError(err_msg, status_code=status)
            elif status == 429:
                raise EmbeddingRateLimitError(err_msg, status_code=status)
            elif status in (500, 502, 503, 504):
                raise EmbeddingServiceUnavailableError(err_msg, status_code=status)
            else:
                raise EmbeddingAPIError(err_msg, status_code=status)

        try:
            return response.json()
        except Exception as exc:
            raise InvalidEmbeddingResponseError(
                f"Failed to parse JSON response from Gemini embedding API: {exc}"
            ) from exc

    async def _embed_batch_internal(
        self, texts: Sequence[str], task_type: EmbeddingTaskType
    ) -> List[List[float]]:
        """Embed a single sub-batch (<= MAX_BATCH_SIZE) using batchEmbedContents."""
        model_path = self._normalize_model_path()
        endpoint_url = f"{self._base_url}/{model_path}:batchEmbedContents"

        requests_payload = [
            {
                "model": model_path,
                "content": {"parts": [{"text": text}]},
                "taskType": task_type.value,
                "outputDimensionality": self._dimension,
            }
            for text in texts
        ]
        payload = {"requests": requests_payload}

        data = await self._post_request(endpoint_url, payload)

        if "embeddings" not in data or not isinstance(data["embeddings"], list):
            raise InvalidEmbeddingResponseError(
                "Gemini embedding API response missing mandatory 'embeddings' list."
            )

        raw_embeddings = data["embeddings"]
        if len(raw_embeddings) != len(texts):
            raise InvalidEmbeddingResponseError(
                f"Gemini response count mismatch: sent {len(texts)} texts, received {len(raw_embeddings)} embeddings."
            )

        processed_vectors: List[List[float]] = []
        for i, item in enumerate(raw_embeddings):
            if not isinstance(item, dict) or "values" not in item:
                raise InvalidEmbeddingResponseError(
                    f"Gemini embedding item at index {i} is missing 'values' array."
                )
            processed_vectors.append(self._process_raw_vector(item["values"]))

        return processed_vectors

    async def embed_documents(self, texts: Sequence[str]) -> List[List[float]]:
        """Embed a batch of document chunk texts using RETRIEVAL_DOCUMENT.

        Empty input returns empty list immediately without making network calls.
        Batches larger than MAX_BATCH_SIZE (100) are sequentially sub-batched and concatenated.
        """
        if not texts:
            return []

        all_vectors: List[List[float]] = []
        for i in range(0, len(texts), self.MAX_BATCH_SIZE):
            sub_batch = texts[i : i + self.MAX_BATCH_SIZE]
            sub_vectors = await self._embed_batch_internal(
                texts=sub_batch,
                task_type=EmbeddingTaskType.DOCUMENT,
            )
            all_vectors.extend(sub_vectors)

        return all_vectors

    async def embed_query(self, text: str) -> List[float]:
        """Embed a single search query text using RETRIEVAL_QUERY."""
        model_path = self._normalize_model_path()
        endpoint_url = f"{self._base_url}/{model_path}:embedContent"

        payload = {
            "model": model_path,
            "content": {"parts": [{"text": text}]},
            "taskType": EmbeddingTaskType.QUERY.value,
            "outputDimensionality": self._dimension,
        }

        data = await self._post_request(endpoint_url, payload)

        if "embedding" not in data or not isinstance(data["embedding"], dict):
            raise InvalidEmbeddingResponseError(
                "Gemini single embed response missing mandatory 'embedding' object."
            )

        embedding_obj = data["embedding"]
        if "values" not in embedding_obj:
            raise InvalidEmbeddingResponseError(
                "Gemini single embed response missing 'values' array in 'embedding' object."
            )

        return self._process_raw_vector(embedding_obj["values"])
