"""Deterministic, offline mock embedding provider for tests and local development.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
import hashlib
import random
from typing import List, Optional, Sequence

from app.core.config import settings
from app.services.vector.embeddings.base import (
    BaseEmbeddingProvider,
    EmbeddingTaskType,
    normalize_l2,
    validate_embedding_vector,
)


class MockEmbeddingProvider(BaseEmbeddingProvider):
    """Deterministic, keyless embedding provider for unit testing and offline development.

    Guarantees:
    - Zero network access or API key requirements.
    - Strict identity: provider_name='mock', model_name='mock-deterministic-v1'.
    - Configurable dimension (defaults to settings.EMBEDDING_DIMENSION = 768).
    - Perfect determinism: identical text and task type yield bitwise identical vectors.
    - Distinct texts produce diverse, pseudo-orthogonal vectors.
    - All generated vectors are validated to be finite, non-zero, and L2-normalized.
    """

    def __init__(
        self,
        dimension: Optional[int] = None,
        model_name: str = "mock-deterministic-v1",
        salt: str = "learnmate-deterministic-mock-v1",
    ) -> None:
        self._provider_name = "mock"
        self._model_name = model_name
        self._dimension = dimension if dimension is not None else settings.EMBEDDING_DIMENSION
        self._salt = salt

    @property
    def provider_name(self) -> str:
        return self._provider_name

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    def _generate_vector(self, text: str, task_type: str) -> List[float]:
        """Generate a deterministic, non-zero, L2-normalized float vector."""
        seed_data = f"{self._salt}:{text}".encode("utf-8")
        # Use first 8 bytes of SHA-256 digest as integer seed for 64-bit entropy
        seed_int = int.from_bytes(hashlib.sha256(seed_data).digest()[:8], "big")
        rng = random.Random(seed_int)

        raw_vector = [rng.gauss(0.0, 1.0) for _ in range(self._dimension)]
        normalized = normalize_l2(raw_vector)
        validate_embedding_vector(normalized, self._dimension, require_normalized=True)
        return normalized

    async def embed_documents(self, texts: Sequence[str]) -> List[List[float]]:
        """Embed a batch of document chunk texts using RETRIEVAL_DOCUMENT.

        Empty input returns an empty list immediately.
        """
        if not texts:
            return []
        return [
            self._generate_vector(t, EmbeddingTaskType.DOCUMENT.value)
            for t in texts
        ]

    async def embed_query(self, text: str) -> List[float]:
        """Embed a single search query text using RETRIEVAL_QUERY."""
        return self._generate_vector(text, EmbeddingTaskType.QUERY.value)
