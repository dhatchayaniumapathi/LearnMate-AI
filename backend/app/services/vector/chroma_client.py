"""Persistent ChromaDB client and collection management with strict metadata validation.

Stage 2, Process 6: Vector Database Integration (Step 3).
"""
from pathlib import Path
from typing import Any, Dict, Optional, Tuple, Union

import chromadb
from chromadb.api import ClientAPI
from chromadb.config import Settings as ChromaSettings

from app.core.config import settings


class CollectionConfigurationMismatchError(RuntimeError):
    """Raised when ChromaDB collection metadata conflicts with application runtime settings."""
    pass


REQUIRED_COLLECTION_METADATA_KEYS: Tuple[str, ...] = (
    "embedding_provider",
    "embedding_model",
    "embedding_dimension",
)


def validate_collection_metadata(
    collection: chromadb.Collection,
    expected_provider: Optional[str] = None,
    expected_model: Optional[str] = None,
    expected_dimension: Optional[int] = None,
) -> None:
    """Validate that the collection's live metadata contains all required keys and matches runtime settings exactly.

    Must be invoked before any vector query, insertion, or deletion.

    Raises:
        CollectionConfigurationMismatchError: If any required key is missing or any configuration differs.
    """
    metadata = collection.metadata or {}
    prov = expected_provider or settings.EMBEDDING_PROVIDER
    mod = expected_model or settings.EMBEDDING_MODEL
    dim = expected_dimension if expected_dimension is not None else settings.EMBEDDING_DIMENSION

    # 1. Require all mandatory keys to exist (no silent skips)
    for key in REQUIRED_COLLECTION_METADATA_KEYS:
        if key not in metadata:
            raise CollectionConfigurationMismatchError(
                f"ChromaDB collection '{collection.name}' is missing mandatory metadata key: '{key}'."
            )

    # 2. Validate embedding_provider
    stored_provider = str(metadata["embedding_provider"]).strip()
    if stored_provider != prov:
        raise CollectionConfigurationMismatchError(
            f"ChromaDB embedding provider mismatch for collection '{collection.name}': "
            f"expected '{prov}', found '{stored_provider}'."
        )

    # 3. Validate embedding_model
    stored_model = str(metadata["embedding_model"]).strip()
    if stored_model != mod:
        raise CollectionConfigurationMismatchError(
            f"ChromaDB embedding model mismatch for collection '{collection.name}': "
            f"expected '{mod}', found '{stored_model}'."
        )

    # 4. Validate embedding_dimension
    raw_dim = metadata["embedding_dimension"]
    try:
        stored_dimension = int(raw_dim)
    except (ValueError, TypeError) as exc:
        raise CollectionConfigurationMismatchError(
            f"ChromaDB embedding dimension in collection '{collection.name}' is not a valid integer: '{raw_dim}'."
        ) from exc

    if stored_dimension != dim:
        raise CollectionConfigurationMismatchError(
            f"ChromaDB embedding dimension mismatch for collection '{collection.name}': "
            f"expected {dim}, found {stored_dimension}."
        )


def validate_collection_for_provider(
    collection: chromadb.Collection,
    provider: Any,
) -> None:
    """Validate that collection metadata strictly matches the given embedding provider."""
    validate_collection_metadata(
        collection=collection,
        expected_provider=provider.provider_name,
        expected_model=provider.model_name,
        expected_dimension=provider.dimension,
    )


class ChromaClientManager:
    """Manages persistent ChromaDB client instances and validated collections."""

    def __init__(
        self,
        persist_directory: Optional[Union[str, Path]] = None,
        collection_name: Optional[str] = None,
        embedding_provider: Optional[str] = None,
        embedding_model: Optional[str] = None,
        embedding_dimension: Optional[int] = None,
    ) -> None:
        self.persist_directory = Path(
            persist_directory or settings.CHROMA_PERSIST_DIRECTORY
        ).resolve()
        self.collection_name = collection_name or settings.CHROMA_COLLECTION_NAME
        self.embedding_provider = embedding_provider or settings.EMBEDDING_PROVIDER
        self.embedding_model = embedding_model or settings.EMBEDDING_MODEL
        self.embedding_dimension = (
            embedding_dimension
            if embedding_dimension is not None
            else settings.EMBEDDING_DIMENSION
        )
        self._client: Optional[ClientAPI] = None

    def get_client(self) -> ClientAPI:
        """Lazily initialize and return the persistent ChromaDB client."""
        if self._client is None:
            self.persist_directory.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(
                path=str(self.persist_directory),
                settings=ChromaSettings(
                    anonymized_telemetry=False,
                    allow_reset=True,
                ),
            )
        return self._client

    def get_or_create_collection(
        self,
        collection_name: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> chromadb.Collection:
        """Create or retrieve a collection without validation."""
        target_name = collection_name or self.collection_name
        client = self.get_client()

        if metadata is None:
            metadata = {
                "description": "LearnMate AI student document chunks",
                "embedding_provider": self.embedding_provider,
                "embedding_model": self.embedding_model,
                "embedding_dimension": self.embedding_dimension,
                "hnsw:space": "cosine",
            }

        return client.get_or_create_collection(
            name=target_name,
            metadata=metadata,
        )

    def get_validated_collection(
        self,
        collection_name: Optional[str] = None,
    ) -> chromadb.Collection:
        """Retrieve designated collection and enforce full metadata validation prior to any vector operation."""
        target_name = collection_name or self.collection_name
        collection = self.get_or_create_collection(collection_name=target_name)
        validate_collection_metadata(
            collection=collection,
            expected_provider=self.embedding_provider,
            expected_model=self.embedding_model,
            expected_dimension=self.embedding_dimension,
        )
        return collection

    def get_validated_collection_for_provider(
        self,
        provider: Any,
        collection_name: Optional[str] = None,
    ) -> chromadb.Collection:
        """Retrieve designated collection and enforce metadata validation against an active provider instance."""
        target_name = collection_name or self.collection_name
        metadata = {
            "description": "LearnMate AI student document chunks",
            "embedding_provider": provider.provider_name,
            "embedding_model": provider.model_name,
            "embedding_dimension": provider.dimension,
            "hnsw:space": "cosine",
        }
        collection = self.get_or_create_collection(
            collection_name=target_name, metadata=metadata
        )
        validate_collection_for_provider(collection=collection, provider=provider)
        return collection

    def reset(self) -> None:
        """Reset the ChromaDB database (primarily used in tests)."""
        if self._client is not None:
            self._client.reset()
            self._client = None


def get_chroma_client(
    persist_directory: Optional[Union[str, Path]] = None,
) -> ClientAPI:
    """Convenience factory returning a persistent ChromaDB client."""
    path = Path(persist_directory or settings.CHROMA_PERSIST_DIRECTORY).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(
        path=str(path),
        settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
    )


_chroma_manager: Optional[ChromaClientManager] = None


def get_chroma_manager() -> ChromaClientManager:
    """Return the global ChromaClientManager singleton."""
    global _chroma_manager
    if _chroma_manager is None:
        _chroma_manager = ChromaClientManager()
    return _chroma_manager


def get_validated_collection(
    collection_name: Optional[str] = None,
) -> chromadb.Collection:
    """Wrapper function to retrieve the validated default ChromaDB collection."""
    return get_chroma_manager().get_validated_collection(collection_name)


def reset_chroma_manager() -> None:
    """Reset the global ChromaClientManager singleton (for test isolation)."""
    global _chroma_manager
    if _chroma_manager is not None:
        _chroma_manager.reset()
        _chroma_manager = None
