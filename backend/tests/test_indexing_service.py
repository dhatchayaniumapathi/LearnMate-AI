"""Focused unit and integration test suite for VectorIndexingService.

Stage 2, Process 6: Vector Database Integration (Step 5).
Tests version management, short transaction boundaries, concurrency locks,
idempotency, failure rollbacks, and ChromaDB isolation using MockEmbeddingProvider.
"""
from pathlib import Path
from typing import List
import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.user import User
from app.schemas.chunk import Chunk, ChunkMetadata
from app.services.vector.chroma_client import (
    ChromaClientManager,
    CollectionConfigurationMismatchError,
    get_chroma_client,
)
from app.services.vector.embeddings import (
    EmbeddingAPIError,
    MockEmbeddingProvider,
)
from app.services.vector.indexing_service import (
    DocumentNotFoundError,
    IndexingConflictError,
    VectorIndexingService,
    generate_vector_id,
)

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helpers & Fixtures
# ==============================================================================

def make_test_chunk(
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    index: int,
    text: str = "Test chunk text",
) -> Chunk:
    """Generate a valid Chunk schema for testing."""
    meta = ChunkMetadata(
        chunk_id=f"{doc_id}_{index:04d}",
        document_id=doc_id,
        user_id=user_id,
        chunk_index=index,
        source_file_type="pdf",
        source_filename="biology_lecture.pdf",
        unit_type="page",
        start_page=1,
        end_page=1,
        character_count=len(text),
        word_count=len(text.split()),
        token_count=12,
    )
    return Chunk(chunk_id=meta.chunk_id, text=text, metadata=meta)


async def create_test_user_and_doc(
    session: AsyncSession,
    email: str = "indexer_test@example.com",
) -> tuple[User, Document]:
    """Create a parent User and Document record in the test database."""
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Indexer Test User",
        hashed_password="hashed_pw_test",
    )
    session.add(user)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename="lecture.pdf",
        original_filename="Lecture 1.pdf",
        file_path="/tmp/lecture.pdf",
        file_type="pdf",
        file_size=2048,
        processing_status="completed",
    )
    session.add(doc)
    await session.commit()
    return user, doc


# ==============================================================================
# Unit Tests
# ==============================================================================

def test_generate_vector_id_format():
    """Verify vector ID strictly adheres to doc_{document_id}_v{version}_{index:04d}."""
    doc_id = uuid.UUID("123e4567-e89b-12d3-a456-426614174000")
    v_id = generate_vector_id(document_id=doc_id, index_version=1, chunk_index=42)
    assert v_id == "doc_123e4567-e89b-12d3-a456-426614174000_v1_0042"


async def test_index_document_first_version_success(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify first-time indexing transitions state from idle to indexed at active_version 1."""
    user, doc = await create_test_user_and_doc(db_session, "user1@example.com")
    chunks = [
        make_test_chunk(doc.id, user.id, 1, "Photosynthesis in green plants"),
        make_test_chunk(doc.id, user.id, 2, "Cellular respiration and ATP"),
        make_test_chunk(doc.id, user.id, 3, "Mitochondria organelle structure"),
    ]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_v1",
        collection_name="test_col_v1",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    provider = MockEmbeddingProvider()
    service = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_v1",
        batch_size=2,
    )

    state = await service.index_document(
        session=db_session,
        document_id=doc.id,
        user_id=user.id,
        chunks=chunks,
    )

    # 1. Verify DB state
    assert state.active_version == 1
    assert state.target_version is None
    assert state.stale_cleanup_version is None
    assert state.status == "indexed"
    assert state.total_chunks == 3
    assert state.batches_total == 2
    assert state.batches_completed == 2
    assert state.last_error is None

    # 2. Verify ChromaDB vector storage
    collection = chroma_manager.get_validated_collection()
    assert collection.count() == 3

    expected_ids = [
        f"doc_{doc.id}_v1_0001",
        f"doc_{doc.id}_v1_0002",
        f"doc_{doc.id}_v1_0003",
    ]
    res = collection.get(ids=expected_ids, include=["metadatas", "documents"])
    assert len(res["ids"]) == 3

    for meta in res["metadatas"]:
        assert meta["document_id"] == str(doc.id)
        assert meta["user_id"] == str(user.id)
        assert meta["index_version"] == 1
        assert meta["source_file_type"] == "pdf"


async def test_version_increment_and_stale_version_cleanup(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify re-indexing increments to active_version 2 and purges version 1 from ChromaDB."""
    user, doc = await create_test_user_and_doc(db_session, "user2@example.com")
    v1_chunks = [
        make_test_chunk(doc.id, user.id, 1, "Version 1 chunk A"),
        make_test_chunk(doc.id, user.id, 2, "Version 1 chunk B"),
    ]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_v2",
        collection_name="test_col_v2",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_v2",
        batch_size=5,
    )

    # First index: version 1
    state1 = await service.index_document(db_session, doc.id, user.id, v1_chunks)
    assert state1.active_version == 1

    col = chroma_manager.get_validated_collection()
    assert col.count() == 2

    # Second index: version 2 with 3 chunks
    v2_chunks = [
        make_test_chunk(doc.id, user.id, 1, "Version 2 updated A"),
        make_test_chunk(doc.id, user.id, 2, "Version 2 updated B"),
        make_test_chunk(doc.id, user.id, 3, "Version 2 new chunk C"),
    ]
    state2 = await service.index_document(db_session, doc.id, user.id, v2_chunks)

    # 1. Verify DB state promoted to version 2
    assert state2.active_version == 2
    assert state2.target_version is None
    assert state2.stale_cleanup_version is None
    assert state2.status == "indexed"
    assert state2.total_chunks == 3

    # 2. Verify ChromaDB contains ONLY version 2 vectors (version 1 purged)
    assert col.count() == 3
    remaining = col.get()
    for v_id in remaining["ids"]:
        assert "_v2_" in v_id
        assert "_v1_" not in v_id


async def test_failed_indexing_preserves_active_version_and_cleans_target(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify provider failure during re-indexing preserves active_version 1 and rolls back target version 2."""
    user, doc = await create_test_user_and_doc(db_session, "user3@example.com")
    v1_chunks = [make_test_chunk(doc.id, user.id, 1, "Initial v1 content")]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_fail",
        collection_name="test_col_fail",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )

    # 1. Successful v1 index
    service1 = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_fail",
    )
    await service1.index_document(db_session, doc.id, user.id, v1_chunks)

    # 2. Mock provider that fails during v2 embedding
    class FailingProvider(MockEmbeddingProvider):
        async def embed_documents(self, texts: List[str]) -> List[List[float]]:
            raise EmbeddingAPIError("Simulated upstream provider outage", status_code=503)

    service2 = VectorIndexingService(
        embedding_provider=FailingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_fail",
    )

    v2_chunks = [
        make_test_chunk(doc.id, user.id, 1, "New chunk 1"),
        make_test_chunk(doc.id, user.id, 2, "New chunk 2"),
    ]

    with pytest.raises(EmbeddingAPIError):
        await service2.index_document(db_session, doc.id, user.id, v2_chunks)

    # 3. Check DB state: active_version must still be 1, status must be failed
    stmt = select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    res = await db_session.execute(stmt)
    state = res.scalar_one()

    assert state.active_version == 1
    assert state.target_version is None
    assert state.status == "failed"
    assert "Simulated upstream provider outage" in (state.last_error or "")

    # 4. Check ChromaDB: only v1 vector remains, no v2 vectors exist
    col = chroma_manager.get_validated_collection()
    assert col.count() == 1
    assert col.get()["ids"] == [f"doc_{doc.id}_v1_0001"]


async def test_concurrent_indexing_conflict(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify attempting to index a document already in 'indexing' status raises IndexingConflictError."""
    user, doc = await create_test_user_and_doc(db_session, "user4@example.com")
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=1,
        status="indexing",
    )
    db_session.add(state)
    await db_session.commit()

    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=ChromaClientManager(
            persist_directory=tmp_path / "chroma_conflict",
            embedding_provider="mock",
            embedding_model="mock-deterministic-v1",
        ),
    )

    with pytest.raises(IndexingConflictError) as exc_info:
        await service.index_document(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
            chunks=[make_test_chunk(doc.id, user.id, 1)],
        )
    assert "already in progress" in str(exc_info.value)


async def test_indexing_conflict_when_deleting(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify attempting to index a document in 'deleting' status raises IndexingConflictError."""
    user, doc = await create_test_user_and_doc(db_session, "user5@example.com")
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=1,
        status="deleting",
    )
    db_session.add(state)
    await db_session.commit()

    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=ChromaClientManager(
            persist_directory=tmp_path / "chroma_deleting",
            embedding_provider="mock",
            embedding_model="mock-deterministic-v1",
        ),
    )

    with pytest.raises(IndexingConflictError) as exc_info:
        await service.index_document(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
            chunks=[make_test_chunk(doc.id, user.id, 1)],
        )
    assert "deletion is in progress" in str(exc_info.value)


async def test_missing_index_state_initialization_historical_doc(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify indexing initializes missing DocumentIndexState for historical documents."""
    user, doc = await create_test_user_and_doc(db_session, "user6@example.com")

    # Document exists, but has NO DocumentIndexState row
    stmt = select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    assert (await db_session.execute(stmt)).scalar_one_or_none() is None

    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=ChromaClientManager(
            persist_directory=tmp_path / "chroma_hist",
            embedding_provider="mock",
            embedding_model="mock-deterministic-v1",
        ),
    )

    chunks = [make_test_chunk(doc.id, user.id, 1, "Historical content")]
    state = await service.index_document(db_session, doc.id, user.id, chunks)

    assert state.active_version == 1
    assert state.status == "indexed"


async def test_user_ownership_boundary_enforced(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify attempting to index with a mismatched user_id raises DocumentNotFoundError."""
    user, doc = await create_test_user_and_doc(db_session, "user7@example.com")
    unauthorized_user_id = uuid.uuid4()

    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=ChromaClientManager(
            persist_directory=tmp_path / "chroma_unauth",
            embedding_provider="mock",
            embedding_model="mock-deterministic-v1",
        ),
    )

    with pytest.raises(DocumentNotFoundError) as exc_info:
        await service.index_document(
            session=db_session,
            document_id=doc.id,
            user_id=unauthorized_user_id,
            chunks=[make_test_chunk(doc.id, user.id, 1)],
        )
    assert "not found or not owned" in str(exc_info.value)


async def test_multibatch_indexing_and_progress_tracking(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify multibatch partitioning (5 chunks, batch_size=2) tracks 3 batches accurately."""
    user, doc = await create_test_user_and_doc(db_session, "user8@example.com")
    chunks = [make_test_chunk(doc.id, user.id, i + 1, f"Chunk {i+1}") for i in range(5)]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_multibatch",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
    )
    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        batch_size=2,
    )

    state = await service.index_document(db_session, doc.id, user.id, chunks)

    assert state.total_chunks == 5
    assert state.batches_total == 3
    assert state.batches_completed == 3
    assert state.status == "indexed"

    col = chroma_manager.get_validated_collection()
    assert col.count() == 5


async def test_empty_chunks_handling(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify document with 0 chunks is indexed cleanly without vector errors."""
    user, doc = await create_test_user_and_doc(db_session, "user9@example.com")

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_empty",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
    )
    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
    )

    state = await service.index_document(db_session, doc.id, user.id, [])

    assert state.total_chunks == 0
    assert state.batches_total == 0
    assert state.batches_completed == 0
    assert state.active_version == 1
    assert state.status == "indexed"

    col = chroma_manager.get_validated_collection()
    assert col.count() == 0


async def test_chromadb_metadata_validation_guard(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify attempting to index with a mismatched collection metadata raises mismatch error and fails."""
    user, doc = await create_test_user_and_doc(db_session, "user10@example.com")

    persist_dir = tmp_path / "chroma_mismatch"
    raw_client = get_chroma_client(persist_dir)
    # Create collection with incompatible provider metadata
    raw_client.create_collection(
        name="test_col_mismatch",
        metadata={
            "embedding_provider": "openai",
            "embedding_model": "text-embedding-3-small",
            "embedding_dimension": 1536,
        },
    )

    chroma_manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="test_col_mismatch",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_mismatch",
    )

    with pytest.raises(CollectionConfigurationMismatchError):
        await service.index_document(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
            chunks=[make_test_chunk(doc.id, user.id, 1)],
        )

    # Verify state reflects failure
    stmt = select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    res = await db_session.execute(stmt)
    state = res.scalar_one()
    assert state.status == "failed"
    assert "mismatch" in (state.last_error or "").lower()


async def test_stale_cleanup_crash_recovery_durable_state(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify that durable stale_cleanup_version survives a crash and can be resolved by cleanup_stale_version."""
    user, doc = await create_test_user_and_doc(db_session, "user11@example.com")

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_crash",
        collection_name="test_col_crash",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    col = chroma_manager.get_or_create_collection()

    # Pre-populate vectors for version 1 and version 2
    col.add(
        ids=[f"doc_{doc.id}_v1_0001", f"doc_{doc.id}_v2_0001"],
        embeddings=[[0.1] * 768, [0.2] * 768],
        documents=["Old v1", "New v2"],
        metadatas=[
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 1},
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 2},
        ],
    )
    assert col.count() == 2

    # Simulate durable state after promotion but before stale cleanup
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=2,
        target_version=None,
        stale_cleanup_version=1,
        status="indexed",
    )
    db_session.add(state)
    await db_session.commit()

    service = VectorIndexingService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_crash",
    )

    # Resume cleanup
    cleaned = await service.cleanup_stale_version(
        session=db_session,
        document_id=doc.id,
        user_id=user.id,
    )
    assert cleaned is True

    # 1. Old version 1 purged, version 2 preserved
    assert col.count() == 1
    assert col.get()["ids"] == [f"doc_{doc.id}_v2_0001"]

    # 2. Durable state cleared
    stmt = select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    res = await db_session.execute(stmt)
    refreshed_state = res.scalar_one()
    assert refreshed_state.stale_cleanup_version is None
