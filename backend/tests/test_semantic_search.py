"""Focused unit and integration test suite for SemanticSearchService.

Stage 2, Process 6: Vector Database Integration (Step 6).
Tests semantic search, user isolation, active-version isolation, top-k filtering,
similarity thresholding, and API security.
"""
from pathlib import Path
from typing import List
import uuid
import pytest
from httpx import AsyncClient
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
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


def make_test_chunk(
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    index: int,
    text: str,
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
        start_page=index,
        end_page=index,
        section_heading=f"Section {index}",
        character_count=len(text),
        word_count=len(text.split()),
        token_count=15,
    )
    return Chunk(chunk_id=meta.chunk_id, text=text, metadata=meta)


async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "Biology 101.pdf",
) -> tuple[User, Document]:
    """Helper to create User and Document in test DB."""
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Search Test User",
        hashed_password="hashed_test_password",
    )
    session.add(user)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename="biology.pdf",
        original_filename=doc_filename,
        file_path="/tmp/biology.pdf",
        file_type="pdf",
        file_size=4096,
        processing_status="completed",
    )
    session.add(doc)
    await session.commit()
    return user, doc


# ==============================================================================
# Unit & Integration Tests
# ==============================================================================

async def test_semantic_search_success(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify semantic search retrieves relevant chunks with correct citation provenance and scoring."""
    user, doc = await create_user_and_doc(db_session, "searcher1@example.com")
    chunks = [
        make_test_chunk(doc.id, user.id, 1, "Photosynthesis converts light into chemical energy"),
        make_test_chunk(doc.id, user.id, 2, "Cellular respiration produces ATP molecules"),
    ]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_search_1",
        collection_name="test_search_1",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    provider = MockEmbeddingProvider()

    # Index document at active_version 1
    indexer = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_search_1",
    )
    await indexer.index_document(db_session, doc.id, user.id, chunks)

    # Execute search
    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_search_1",
    )

    results = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="light into chemical energy",
        top_k=5,
    )

    assert len(results) >= 1
    top_chunk = results[0]
    assert top_chunk.document_id == doc.id
    assert top_chunk.filename == "Biology 101.pdf"
    assert top_chunk.index_version == 1
    assert "Photosynthesis" in top_chunk.text
    assert top_chunk.similarity_score is not None
    assert top_chunk.distance is not None
    assert top_chunk.source_file_type == "pdf"
    assert top_chunk.unit_type == "page"
    assert top_chunk.start_page == 1

    # Security check: Internal file_path must never be present
    dumped = top_chunk.model_dump()
    assert "file_path" not in dumped
    assert "/tmp/biology.pdf" not in str(dumped)


async def test_search_user_isolation(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify User A cannot search or retrieve User B's documents under any condition."""
    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_isolation",
        collection_name="test_col_isolation",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
    )
    provider = MockEmbeddingProvider()
    indexer = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_isolation",
    )
    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_isolation",
    )

    # User A document
    user_a, doc_a = await create_user_and_doc(db_session, "user_a@example.com", "User A Private Notes.pdf")
    chunks_a = [make_test_chunk(doc_a.id, user_a.id, 1, "User A confidential study material on algorithms")]
    await indexer.index_document(db_session, doc_a.id, user_a.id, chunks_a)

    # User B document
    user_b, doc_b = await create_user_and_doc(db_session, "user_b@example.com", "User B Private Notes.pdf")
    chunks_b = [make_test_chunk(doc_b.id, user_b.id, 1, "User B secret notes on machine learning")]
    await indexer.index_document(db_session, doc_b.id, user_b.id, chunks_b)

    # User A searches for User B's text
    results_a = await searcher.search(
        session=db_session,
        user_id=user_a.id,
        query="secret notes on machine learning",
    )
    # Must only return User A's chunks (or none if low similarity), NEVER User B's chunks
    for res in results_a:
        assert res.document_id == doc_a.id
        assert "User B" not in res.text

    # User B searches for User A's text
    results_b = await searcher.search(
        session=db_session,
        user_id=user_b.id,
        query="confidential study material on algorithms",
    )
    # Must only return User B's chunks, NEVER User A's chunks
    for res in results_b:
        assert res.document_id == doc_b.id
        assert "User A" not in res.text


async def test_search_active_version_isolation(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify search only retrieves vectors belonging to the active index version."""
    user, doc = await create_user_and_doc(db_session, "searcher_ver@example.com")

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_ver",
        collection_name="test_col_ver",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    provider = MockEmbeddingProvider()
    col = chroma_manager.get_or_create_collection()

    # Artificially inject vectors for version 1 (stale) and version 2 (active)
    col.add(
        ids=[f"doc_{doc.id}_v1_0001", f"doc_{doc.id}_v2_0001"],
        embeddings=[provider._generate_vector("Old content", "RETRIEVAL_DOCUMENT"), provider._generate_vector("New content", "RETRIEVAL_DOCUMENT")],
        documents=["Old version 1 text", "New version 2 text"],
        metadatas=[
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 1, "chunk_id": "c1", "source_file_type": "pdf", "unit_type": "page"},
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 2, "chunk_id": "c2", "source_file_type": "pdf", "unit_type": "page"},
        ],
    )

    # In database: active_version = 2
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=2,
        status="indexed",
    )
    db_session.add(state)
    await db_session.commit()

    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_ver",
    )

    results = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="content text",
    )

    assert len(results) == 1
    assert results[0].index_version == 2
    assert results[0].text == "New version 2 text"


async def test_search_filter_by_document_ids(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify search respects document_ids filtering to narrow scope."""
    user, doc1 = await create_user_and_doc(db_session, "doc_filter1@example.com", "Physics.pdf")
    _, doc2 = await create_user_and_doc(db_session, "doc_filter2@example.com", "Chemistry.pdf")
    # Assign doc2 to the same user
    doc2.user_id = user.id
    await db_session.commit()

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_doc_filter",
        collection_name="test_col_doc_filter",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
    )
    provider = MockEmbeddingProvider()
    indexer = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_doc_filter",
    )

    await indexer.index_document(db_session, doc1.id, user.id, [make_test_chunk(doc1.id, user.id, 1, "Quantum mechanics")])
    await indexer.index_document(db_session, doc2.id, user.id, [make_test_chunk(doc2.id, user.id, 1, "Organic synthesis")])

    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_doc_filter",
    )

    # Restrict search only to doc1
    res_doc1 = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="science study",
        document_ids=[doc1.id],
    )
    assert len(res_doc1) == 1
    assert res_doc1[0].document_id == doc1.id

    # Restrict search only to doc2
    res_doc2 = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="science study",
        document_ids=[doc2.id],
    )
    assert len(res_doc2) == 1
    assert res_doc2[0].document_id == doc2.id


async def test_search_top_k_and_similarity_threshold(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify top_k limiting and similarity_threshold filtering."""
    user, doc = await create_user_and_doc(db_session, "threshold_user@example.com")
    chunks = [
        make_test_chunk(doc.id, user.id, 1, "Exact target match keyword query"),
        make_test_chunk(doc.id, user.id, 2, "Completely unrelated text about astronomy"),
        make_test_chunk(doc.id, user.id, 3, "Another unrelated snippet about cooking"),
    ]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / "chroma_threshold",
        collection_name="test_col_threshold",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
    )
    provider = MockEmbeddingProvider()
    indexer = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_threshold",
    )
    await indexer.index_document(db_session, doc.id, user.id, chunks)

    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name="test_col_threshold",
    )

    # Top-k limit of 1
    res_top1 = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="Exact target match keyword query",
        top_k=1,
    )
    assert len(res_top1) == 1

    # Exact query match should have similarity ~1.0 with Mock provider
    assert res_top1[0].similarity_score >= 0.99

    # Strict similarity threshold of 0.95 should only retain the exact match
    res_thresh = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="Exact target match keyword query",
        top_k=5,
        similarity_threshold=0.95,
    )
    assert len(res_thresh) == 1
    assert res_thresh[0].chunk_index == 1


async def test_search_empty_query_returns_empty(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify empty or whitespace query returns empty list without making vector calls."""
    searcher = SemanticSearchService(embedding_provider=MockEmbeddingProvider())
    res1 = await searcher.search(db_session, uuid.uuid4(), "")
    res2 = await searcher.search(db_session, uuid.uuid4(), "   ")
    assert res1 == []
    assert res2 == []


async def test_search_no_active_documents(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify search returns empty list when user has no active indexed documents."""
    user, doc = await create_user_and_doc(db_session, "no_docs@example.com")
    # doc has no index_state, active_version is 0

    searcher = SemanticSearchService(embedding_provider=MockEmbeddingProvider())
    results = await searcher.search(
        session=db_session,
        user_id=user.id,
        query="any query",
    )
    assert results == []


async def test_search_collection_metadata_mismatch_guard(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify search rejects execution when collection metadata does not match configured provider."""
    user, doc = await create_user_and_doc(db_session, "mismatch_search@example.com")
    # Active indexed state in DB
    state = DocumentIndexState(document_id=doc.id, active_version=1, status="indexed")
    db_session.add(state)
    await db_session.commit()

    persist_dir = tmp_path / "chroma_mismatch_search"
    raw_client = get_chroma_client(persist_dir)
    raw_client.create_collection(
        name="test_col_mismatch_search",
        metadata={
            "embedding_provider": "openai",
            "embedding_model": "text-embedding-3-small",
            "embedding_dimension": 1536,
        },
    )

    chroma_manager = ChromaClientManager(
        persist_directory=persist_dir,
        collection_name="test_col_mismatch_search",
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    searcher = SemanticSearchService(
        embedding_provider=MockEmbeddingProvider(),
        chroma_manager=chroma_manager,
        collection_name="test_col_mismatch_search",
    )

    with pytest.raises(CollectionConfigurationMismatchError):
        await searcher.search(
            session=db_session,
            user_id=user.id,
            query="test query",
        )


# ==============================================================================
# API Endpoint Tests
# ==============================================================================

async def test_search_api_unauthenticated_rejected(async_client: AsyncClient):
    """Verify search API endpoint rejects unauthenticated requests with HTTP 401."""
    response = await async_client.post(
        "/api/v1/search",
        json={"query": "test query"},
    )
    assert response.status_code == 401
