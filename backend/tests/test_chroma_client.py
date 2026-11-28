"""Comprehensive unit test suite for ChromaDB Core Integration.

Stage 2, Process 6, Step 3: ChromaDB Core Integration.
Tests persistent client initialization, collection creation, metadata validation,
and failure modes using temporary isolated storage.
"""
from pathlib import Path
import pytest
import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import settings
from app.services.vector.chroma_client import (
    ChromaClientManager,
    CollectionConfigurationMismatchError,
    REQUIRED_COLLECTION_METADATA_KEYS,
    get_chroma_client,
    get_chroma_manager,
    get_validated_collection,
    reset_chroma_manager,
    validate_collection_metadata,
)


@pytest.fixture(autouse=True)
def clean_chroma_singleton():
    """Ensure global Chroma manager is clean before and after each test."""
    reset_chroma_manager()
    yield
    reset_chroma_manager()


def test_persistent_client_initialization_with_custom_dir(tmp_path: Path):
    """Verify ChromaClientManager initializes a persistent client in the designated local directory."""
    persist_dir = tmp_path / "custom_chroma"
    manager = ChromaClientManager(persist_directory=persist_dir)

    client = manager.get_client()
    assert isinstance(client, chromadb.api.ClientAPI)
    assert persist_dir.exists()
    assert persist_dir.is_dir()


def test_get_or_create_collection_stores_required_metadata(tmp_path: Path):
    """Verify collection creation populates all required metadata fields with active configuration."""
    persist_dir = tmp_path / "metadata_test"
    manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="test_collection",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )

    collection = manager.get_or_create_collection()
    assert collection.name == "test_collection"
    metadata = collection.metadata
    assert metadata is not None

    for key in REQUIRED_COLLECTION_METADATA_KEYS:
        assert key in metadata

    assert metadata["embedding_provider"] == "gemini"
    assert metadata["embedding_model"] == "models/gemini-embedding-001"
    assert metadata["embedding_dimension"] == 768
    assert metadata["hnsw:space"] == "cosine"


def test_get_validated_collection_success(tmp_path: Path):
    """Verify get_validated_collection succeeds when collection metadata matches settings."""
    persist_dir = tmp_path / "validated_success"
    manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="validated_col",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )

    col = manager.get_validated_collection()
    assert col.name == "validated_col"
    assert col.metadata["embedding_provider"] == "gemini"
    assert col.metadata["embedding_model"] == "models/gemini-embedding-001"
    assert col.metadata["embedding_dimension"] == 768


def test_get_validated_collection_persists_across_reinstantiation(tmp_path: Path):
    """Verify existing collection persists on disk and is re-validated upon client re-creation."""
    persist_dir = tmp_path / "persistence_test"

    # 1. First manager creates the collection
    manager1 = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="persistent_col",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )
    col1 = manager1.get_validated_collection()
    assert col1.count() == 0

    # 2. Second manager opens the exact same storage directory
    manager2 = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="persistent_col",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )
    col2 = manager2.get_validated_collection()
    assert col2.name == "persistent_col"
    assert col2.metadata["embedding_dimension"] == 768


def test_reject_collection_missing_provider(tmp_path: Path):
    """Verify rejection when embedding_provider key is missing from collection metadata."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="missing_provider",
        metadata={
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": 768,
        },
    )

    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_metadata(
            col,
            expected_provider="gemini",
            expected_model="models/gemini-embedding-001",
            expected_dimension=768,
        )
    assert "missing mandatory metadata key: 'embedding_provider'" in str(exc_info.value)


def test_reject_collection_missing_model(tmp_path: Path):
    """Verify rejection when embedding_model key is missing from collection metadata."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="missing_model",
        metadata={
            "embedding_provider": "gemini",
            "embedding_dimension": 768,
        },
    )

    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_metadata(
            col,
            expected_provider="gemini",
            expected_model="models/gemini-embedding-001",
            expected_dimension=768,
        )
    assert "missing mandatory metadata key: 'embedding_model'" in str(exc_info.value)


def test_reject_collection_missing_dimension(tmp_path: Path):
    """Verify rejection when embedding_dimension key is missing from collection metadata."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="missing_dim",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "models/gemini-embedding-001",
        },
    )

    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_metadata(
            col,
            expected_provider="gemini",
            expected_model="models/gemini-embedding-001",
            expected_dimension=768,
        )
    assert "missing mandatory metadata key: 'embedding_dimension'" in str(exc_info.value)


def test_reject_collection_missing_all_metadata(tmp_path: Path):
    """Verify rejection when collection has None or empty metadata dictionary."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(name="empty_metadata")

    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_metadata(
            col,
            expected_provider="gemini",
            expected_model="models/gemini-embedding-001",
            expected_dimension=768,
        )
    assert "missing mandatory metadata key" in str(exc_info.value)


def test_reject_collection_provider_mismatch(tmp_path: Path):
    """Verify rejection when stored embedding_provider differs from runtime configuration."""
    persist_dir = tmp_path / "provider_mismatch"
    client = get_chroma_client(persist_dir)
    client.get_or_create_collection(
        name="col_provider_diff",
        metadata={
            "embedding_provider": "openai",
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": 768,
        },
    )

    manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="col_provider_diff",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )
    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        manager.get_validated_collection()

    assert "embedding provider mismatch" in str(exc_info.value)
    assert "expected 'gemini', found 'openai'" in str(exc_info.value)


def test_reject_collection_model_mismatch(tmp_path: Path):
    """Verify rejection when stored embedding_model differs from runtime configuration."""
    persist_dir = tmp_path / "model_mismatch"
    client = get_chroma_client(persist_dir)
    client.get_or_create_collection(
        name="col_model_diff",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "text-embedding-004",
            "embedding_dimension": 768,
        },
    )

    manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="col_model_diff",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )
    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        manager.get_validated_collection()

    assert "embedding model mismatch" in str(exc_info.value)
    assert "expected 'models/gemini-embedding-001', found 'text-embedding-004'" in str(exc_info.value)


def test_reject_collection_dimension_mismatch(tmp_path: Path):
    """Verify rejection when stored embedding_dimension differs from runtime configuration."""
    persist_dir = tmp_path / "dim_mismatch"
    client = get_chroma_client(persist_dir)
    client.get_or_create_collection(
        name="col_dim_diff",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": 1536,
        },
    )

    manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="col_dim_diff",
        embedding_provider="gemini",
        embedding_model="models/gemini-embedding-001",
        embedding_dimension=768,
    )
    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        manager.get_validated_collection()

    assert "embedding dimension mismatch" in str(exc_info.value)
    assert "expected 768, found 1536" in str(exc_info.value)


def test_reject_collection_non_integer_dimension(tmp_path: Path):
    """Verify rejection when embedding_dimension is not a valid integer string or scalar."""
    client = get_chroma_client(tmp_path)
    col = client.get_or_create_collection(
        name="invalid_dim_type",
        metadata={
            "embedding_provider": "gemini",
            "embedding_model": "models/gemini-embedding-001",
            "embedding_dimension": "not-a-number",
        },
    )

    with pytest.raises(CollectionConfigurationMismatchError) as exc_info:
        validate_collection_metadata(
            col,
            expected_provider="gemini",
            expected_model="models/gemini-embedding-001",
            expected_dimension=768,
        )
    assert "not a valid integer" in str(exc_info.value)


def test_safe_path_resolution(tmp_path: Path):
    """Verify that relative paths with traversal characters normalize to safe absolute paths."""
    sub = tmp_path / "deep" / "nested" / "dir"
    sub.mkdir(parents=True)
    relative_traversal = str(sub) + "/../../other_dir"

    manager = ChromaClientManager(persist_directory=relative_traversal)
    resolved = manager.persist_directory
    assert resolved.is_absolute()
    assert ".." not in str(resolved)
    assert resolved == (tmp_path / "deep" / "other_dir").resolve()


def test_convenience_wrappers_and_singleton(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Verify module-level get_validated_collection() convenience wrapper uses configured settings."""
    test_dir = tmp_path / "singleton_dir"
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIRECTORY", str(test_dir))
    monkeypatch.setattr(settings, "CHROMA_COLLECTION_NAME", "global_default_col")
    monkeypatch.setattr(settings, "EMBEDDING_PROVIDER", "gemini")
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "models/gemini-embedding-001")
    monkeypatch.setattr(settings, "EMBEDDING_DIMENSION", 768)

    reset_chroma_manager()
    col = get_validated_collection()
    assert col.name == "global_default_col"
    assert test_dir.exists()

    # Reset
    reset_chroma_manager()
