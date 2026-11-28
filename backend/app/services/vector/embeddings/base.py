"""Base embedding provider interfaces, mathematical normalization, and strict validation.

Stage 2, Process 6: Vector Database Integration (Step 4).
"""
from abc import ABC, abstractmethod
from enum import Enum
import math
from typing import List, Sequence

from app.services.vector.embeddings.exceptions import (
    EmbeddingDimensionMismatchError,
    InvalidEmbeddingResponseError,
)

FLOAT_TOLERANCE: float = 1e-4
ZERO_MAGNITUDE_THRESHOLD: float = 1e-9


class EmbeddingTaskType(str, Enum):
    """Task types aligned with retrieval specifications."""
    DOCUMENT = "RETRIEVAL_DOCUMENT"
    QUERY = "RETRIEVAL_QUERY"


def normalize_l2(vector: Sequence[float]) -> List[float]:
    """Normalize a vector to unit length (L2 norm = 1.0).

    Raises:
        InvalidEmbeddingResponseError: If the vector has zero magnitude.
    """
    norm = math.sqrt(sum(x * x for x in vector))
    if norm <= ZERO_MAGNITUDE_THRESHOLD:
        raise InvalidEmbeddingResponseError(
            "Cannot L2-normalize zero-magnitude vector: all elements are zero or near-zero."
        )
    return [x / norm for x in vector]


def validate_embedding_vector(
    vector: Sequence[float],
    expected_dimension: int,
    require_normalized: bool = True,
    tolerance: float = FLOAT_TOLERANCE,
) -> None:
    """Validate vector dimensionality, element finiteness, non-zero magnitude, and unit norm.

    Raises:
        EmbeddingDimensionMismatchError: If len(vector) != expected_dimension.
        InvalidEmbeddingResponseError: If elements are non-finite, norm <= ZERO_MAGNITUDE_THRESHOLD,
            or norm differs from 1.0 when require_normalized is True.
    """
    if len(vector) != expected_dimension:
        raise EmbeddingDimensionMismatchError(
            f"Embedding vector dimension mismatch: expected {expected_dimension}, got {len(vector)}"
        )

    for i, val in enumerate(vector):
        if not math.isfinite(val):
            raise InvalidEmbeddingResponseError(
                f"Embedding vector contains invalid non-finite value at index {i}: {val}"
            )

    norm = math.sqrt(sum(x * x for x in vector))
    if norm <= ZERO_MAGNITUDE_THRESHOLD:
        raise InvalidEmbeddingResponseError(
            f"Embedding vector has zero magnitude (norm {norm:.2e} <= {ZERO_MAGNITUDE_THRESHOLD})."
        )

    if require_normalized and abs(norm - 1.0) > tolerance:
        raise InvalidEmbeddingResponseError(
            f"Embedding vector is not L2-normalized: computed norm {norm:.6f}, expected 1.0 ± {tolerance}."
        )


class BaseEmbeddingProvider(ABC):
    """Abstract contract for vector embedding providers."""

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Normalized provider name (e.g., 'gemini', 'mock')."""
        ...

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Normalized model identifier."""
        ...

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Target embedding dimension."""
        ...

    @abstractmethod
    async def embed_documents(self, texts: Sequence[str]) -> List[List[float]]:
        """Embed a batch of document chunk texts using RETRIEVAL_DOCUMENT.

        Empty input returns an empty list without network or compute calls.
        All output vectors are guaranteed to be finite, non-zero, and L2-normalized.
        """
        ...

    @abstractmethod
    async def embed_query(self, text: str) -> List[float]:
        """Embed a single search query text using RETRIEVAL_QUERY.

        Guaranteed to be finite, non-zero, and L2-normalized.
        """
        ...
