"""Comprehensive integration tests for Document Processing Pipeline and Recovery.

Stage 2, Process 6: Vector Database Integration (Step 7).
Tests end-to-end processing, crash recovery reconciliation, multi-phase deletion,
version isolation, failure rollbacks, retry semantics, and semantic search integration.
"""
from pathlib import Path
from typing import Tuple
from unittest.mock import patch
import uuid
import docx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.user import User
from app.schemas.search import SearchRequest
from app.services.pipeline_service import (
    DocumentChunkingPipelineError,
    DocumentDeletionPipelineError,
    DocumentExtractionPipelineError,
    DocumentIndexingPipelineError,
    DocumentNotFoundError,
    DocumentPipelineService,
    PipelineConflictError,
)
from app.services.vector.chroma_client import ChromaClientManager
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helper Functions & Fixtures
# ==============================================================================

@pytest.fixture(autouse=True)
def configure_upload_dir(tmp_path: Path):
    """Ensure settings.UPLOAD_DIR points to tmp_path for all integration tests."""
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)
    try:
        yield
    finally:
        settings.UPLOAD_DIR = orig_upload_dir

def create_sample_docx(file_path: Path, title: str = "Quantum Physics", paragraphs: list[str] = None) -> None:
    """Create a real valid DOCX file for extraction testing."""
    doc = docx.Document()
    doc.add_heading(title, level=1)
    if paragraphs:
        for p in paragraphs:
            doc.add_paragraph(p)
    else:
        doc.add_paragraph(
            "Quantum mechanics is a fundamental theory in physics that provides a description of the "
            "physical properties of nature at the scale of atoms and subatomic particles. It is the "
            "foundation of all quantum physics including quantum chemistry and quantum information science."
        )
        doc.add_paragraph(
            "Wave particle duality is the concept in quantum mechanics that every particle or quantum entity "
            "may be described as either a particle or a wave. It expresses the inability of classical concepts "
            "like particle or wave to fully describe the behavior of quantum-scale objects."
        )
    doc.save(str(file_path))


async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    file_path: str,
    file_type: str = "docx",
    status: str = "pending",
) -> Tuple[User, Document]:
    """Create test User and Document records in database."""
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Pipeline Tester",
        hashed_password="hashed_pw_test",
    )
    session.add(user)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename=Path(file_path).name,
        original_filename=Path(file_path).name,
        file_path=str(file_path),
        file_type=file_type,
        file_size=Path(file_path).stat().st_size if Path(file_path).exists() else 1024,
        processing_status=status,
    )
    session.add(doc)
    await session.commit()
    return user, doc


# ==============================================================================
# Pipeline Integration Tests
# ==============================================================================

async def test_pipeline_end_to_end_success(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify complete pipeline: Upload -> Extract -> Clean -> Chunk -> Embed -> Index -> Promote -> Searchable."""
    docx_file = tmp_path / "quantum.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "e2e_student@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_e2e"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    indexing_svc = VectorIndexingService(
        embedding_provider=mock_provider,
        chroma_manager=chroma_manager,
    )

    pipeline_svc = DocumentPipelineService(
        indexing_service=indexing_svc,
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # Execute complete pipeline
    result = await pipeline_svc.process_document(
        session=db_session,
        document_id=doc.id,
        user_id=user.id,
    )

    assert result.status == "completed"
    assert result.active_version == 1
    assert result.total_chunks > 0

    # Verify Document state in PostgreSQL
    await db_session.refresh(doc)
    assert doc.processing_status == "completed"

    # Verify DocumentIndexState in PostgreSQL
    res_idx = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    state = res_idx.scalar_one_or_none()
    assert state is not None
    assert state.status == "indexed"
    assert state.active_version == 1
    assert state.target_version is None
    assert state.stale_cleanup_version is None
    assert state.last_error is None

    # Verify vectors in ChromaDB
    col = chroma_manager.get_or_create_collection(settings.CHROMA_COLLECTION_NAME)
    chroma_res = col.get(
        where={
            "$and": [
                {"document_id": str(doc.id)},
                {"user_id": str(user.id)},
                {"index_version": 1},
            ]
        }
    )
    assert len(chroma_res["ids"]) == result.total_chunks

    # Verify semantic search retrieval
    search_svc = SemanticSearchService(
        embedding_provider=mock_provider,
        chroma_manager=chroma_manager,
    )
    search_res = await search_svc.search(
        session=db_session,
        user_id=user.id,
        query="Wave particle duality in quantum mechanics",
        top_k=5,
    )
    assert len(search_res) > 0
    assert search_res[0].document_id == doc.id
    assert search_res[0].index_version == 1


async def test_pipeline_extraction_failure_preserves_active_version(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify text extraction failure records failure without losing previously active version."""
    docx_file = tmp_path / "valid.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "extract_fail@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_extract_fail"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # 1. First run: successful indexing (version 1)
    await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)

    # 2. Corrupt physical file on disk to trigger extraction error
    docx_file.write_bytes(b"Corrupted non-zip content")

    # 3. Second run: extraction failure
    with pytest.raises(DocumentExtractionPipelineError):
        await pipeline_svc.process_document(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
        )

    # 4. Invariant: active_version must remain 1, status marked failed
    res_idx = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    state = res_idx.scalar_one_or_none()
    assert state.active_version == 1
    assert state.status == "failed"
    assert "Extraction failed" in state.last_error

    await db_session.refresh(doc)
    assert doc.processing_status == "failed"


async def test_pipeline_chunking_failure_preserves_active_version(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify semantic chunking failure records failure and preserves prior active version."""
    docx_file = tmp_path / "chunk_fail.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "chunk_fail@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_chunk_fail"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # 1. First run: success
    await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)

    # 2. Mock chunking to raise error
    with patch("app.services.pipeline_service.chunk_text_extraction", side_effect=RuntimeError("Token engine crashed")):
        with pytest.raises(DocumentChunkingPipelineError):
            await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)

    # 3. Invariant check
    res_idx = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    state = res_idx.scalar_one_or_none()
    assert state.active_version == 1
    assert state.status == "failed"


async def test_pipeline_embedding_failure_rolls_back_target_vectors(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify embedding failure rolls back partial target vectors without losing active version."""
    docx_file = tmp_path / "embed_fail.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "embed_fail@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_embed_fail"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # 1. First run: successful promotion to version 1
    await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)

    # 2. Re-indexing: force failure during embedding of target version 2
    failing_provider = MockEmbeddingProvider(dimension=768)
    pipeline_svc.indexing_service.embedding_provider = failing_provider

    with patch.object(failing_provider, "embed_documents", side_effect=Exception("Gemini quota exceeded")):
        with pytest.raises(DocumentIndexingPipelineError):
            await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)

    # 3. Verify target version 2 was NOT promoted, active_version remains 1
    res_idx = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    state = res_idx.scalar_one_or_none()
    assert state.active_version == 1
    assert state.status == "failed"

    # 4. Verify no v2 vectors exist in ChromaDB
    col = chroma_manager.get_or_create_collection(settings.CHROMA_COLLECTION_NAME)
    v2_res = col.get(
        where={
            "$and": [
                {"document_id": str(doc.id)},
                {"index_version": 2},
            ]
        }
    )
    assert len(v2_res["ids"]) == 0

    # 5. Verify v1 vectors still exist in ChromaDB
    v1_res = col.get(
        where={
            "$and": [
                {"document_id": str(doc.id)},
                {"index_version": 1},
            ]
        }
    )
    assert len(v1_res["ids"]) > 0


async def test_pipeline_reconcile_interrupted_indexing(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify recovery cleans up interrupted target vectors and resets indexing status to failed."""
    docx_file = tmp_path / "interrupted.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "interrupted@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_interrupted"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    col = chroma_manager.get_or_create_collection(settings.CHROMA_COLLECTION_NAME)

    # Simulate interrupted indexing at target_version 2 (prior active_version 1)
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=1,
        target_version=2,
        status="indexing",
        total_chunks=10,
        batches_total=2,
        batches_completed=1,
    )
    doc.processing_status = "indexing"
    db_session.add(state)
    await db_session.commit()

    # Insert fake orphaned target version 2 vectors in ChromaDB
    col.upsert(
        ids=[f"doc_{doc.id}_v2_0001", f"doc_{doc.id}_v2_0002"],
        embeddings=[[0.1] * 768, [0.2] * 768],
        documents=["Interrupted chunk 1", "Interrupted chunk 2"],
        metadatas=[
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 2, "chunk_index": 1},
            {"document_id": str(doc.id), "user_id": str(user.id), "index_version": 2, "chunk_index": 2},
        ],
    )

    pipeline_svc = DocumentPipelineService(chroma_manager=chroma_manager)

    # Run crash recovery reconciliation
    stats = await pipeline_svc.reconcile_intermediate_states(session=db_session)
    assert stats["recovered_indexing"] == 1

    # Verify target vectors were cleaned up
    v2_res = col.get(where={"$and": [{"document_id": str(doc.id)}, {"index_version": 2}]})
    assert len(v2_res["ids"]) == 0

    # Verify state reset in PostgreSQL
    await db_session.refresh(state)
    assert state.status == "failed"
    assert state.target_version is None
    assert state.active_version == 1
    assert "Recovered from unexpected shutdown" in state.last_error

    await db_session.refresh(doc)
    assert doc.processing_status == "failed"


async def test_pipeline_reconcile_interrupted_stale_cleanup(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify recovery cleans up stale old version vectors when interrupted after promotion."""
    docx_file = tmp_path / "stale.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "stale_rec@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_stale_rec"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)
    col = chroma_manager.get_or_create_collection(
        collection_name=settings.CHROMA_COLLECTION_NAME,
        metadata={
            "description": "LearnMate AI student document chunks",
            "embedding_provider": mock_provider.provider_name,
            "embedding_model": mock_provider.model_name,
            "embedding_dimension": mock_provider.dimension,
            "hnsw:space": "cosine",
        },
    )

    # Insert stale version 1 vectors in ChromaDB
    col.upsert(
        ids=[f"doc_{doc.id}_v1_0001"],
        embeddings=[[0.1] * 768],
        documents=["Stale chunk 1"],
        metadatas=[{"document_id": str(doc.id), "user_id": str(user.id), "index_version": 1, "chunk_index": 1}],
    )

    # Simulate crash right after promoting to v2, before stale v1 was cleaned
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=2,
        stale_cleanup_version=1,
        status="indexed",
        total_chunks=5,
    )
    doc.processing_status = "completed"
    db_session.add(state)
    await db_session.commit()

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    stats = await pipeline_svc.reconcile_intermediate_states(session=db_session)
    assert stats["recovered_stale_cleanup"] == 1

    # Verify stale vectors were deleted
    v1_res = col.get(where={"$and": [{"document_id": str(doc.id)}, {"index_version": 1}]})
    assert len(v1_res["ids"]) == 0

    # Verify durable state cleared
    await db_session.refresh(state)
    assert state.stale_cleanup_version is None
    assert state.active_version == 2


async def test_pipeline_reconcile_interrupted_deletion(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify recovery completes interrupted deletion of vectors, physical file, and DB record."""
    docx_file = tmp_path / "deleting.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "interrupted_del@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_interrupted_del"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    col = chroma_manager.get_or_create_collection(settings.CHROMA_COLLECTION_NAME)

    # Insert vectors
    col.upsert(
        ids=[f"doc_{doc.id}_v1_0001"],
        embeddings=[[0.1] * 768],
        documents=["Deleting chunk 1"],
        metadatas=[{"document_id": str(doc.id), "user_id": str(user.id), "index_version": 1}],
    )

    # Simulate crash during deletion
    state = DocumentIndexState(
        document_id=doc.id,
        active_version=1,
        status="deleting",
    )
    db_session.add(state)
    await db_session.commit()

    pipeline_svc = DocumentPipelineService(chroma_manager=chroma_manager)

    stats = await pipeline_svc.reconcile_intermediate_states(session=db_session)
    assert stats["recovered_deletions"] == 1

    # Verify vectors deleted
    v_res = col.get(where={"document_id": str(doc.id)})
    assert len(v_res["ids"]) == 0

    # Verify physical file deleted
    assert not docx_file.exists()

    # Verify DB record deleted
    doc_res = await db_session.execute(select(Document).where(Document.id == doc.id))
    assert doc_res.scalar_one_or_none() is None


async def test_pipeline_retry_success(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify retry recovers a document from failed state and promotes it to active."""
    docx_file = tmp_path / "retry.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "retry_doc@example.com", str(docx_file), status="failed")

    chroma_dir = tmp_path / "chroma_retry"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    state = DocumentIndexState(
        document_id=doc.id,
        active_version=0,
        status="failed",
        last_error="Simulated prior extraction crash",
    )
    db_session.add(state)
    await db_session.commit()

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # Retry processing
    result = await pipeline_svc.retry_document_processing(
        session=db_session,
        document_id=doc.id,
        user_id=user.id,
    )

    assert result.status == "completed"
    assert result.active_version == 1

    await db_session.refresh(doc)
    assert doc.processing_status == "completed"

    await db_session.refresh(state)
    assert state.status == "indexed"
    assert state.active_version == 1
    assert state.last_error is None


async def test_pipeline_retry_conflict_when_already_indexing(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify retry rejects documents that are currently in progress."""
    docx_file = tmp_path / "conflict.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "conflict@example.com", str(docx_file), status="indexing")

    pipeline_svc = DocumentPipelineService()

    with pytest.raises(PipelineConflictError):
        await pipeline_svc.retry_document_processing(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
        )


async def test_delete_document_pipeline_removes_db_vectors_and_file(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify safe multi-phase deletion removes vectors from ChromaDB, physical file, and PostgreSQL."""
    docx_file = tmp_path / "to_delete.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "delete_full@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_del_full"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    # 1. Process document to active state
    await pipeline_svc.process_document(session=db_session, document_id=doc.id, user_id=user.id)
    assert docx_file.exists()

    col = chroma_manager.get_or_create_collection(settings.CHROMA_COLLECTION_NAME)
    assert len(col.get(where={"document_id": str(doc.id)})["ids"]) > 0

    # 2. Delete document via pipeline
    success = await pipeline_svc.delete_document(
        session=db_session,
        document_id=doc.id,
        user_id=user.id,
    )
    assert success is True

    # 3. Verify PostgreSQL record is gone
    check_doc = await db_session.execute(select(Document).where(Document.id == doc.id))
    assert check_doc.scalar_one_or_none() is None

    # 4. Verify DocumentIndexState is cascaded
    check_state = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    assert check_state.scalar_one_or_none() is None

    # 5. Verify physical file is gone
    assert not docx_file.exists()

    # 6. Verify ChromaDB vectors are gone
    assert len(col.get(where={"document_id": str(doc.id)})["ids"]) == 0


async def test_delete_document_pipeline_user_isolation(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify another user cannot delete a document belonging to another user."""
    docx_file = tmp_path / "isolated.docx"
    create_sample_docx(docx_file)

    owner, doc = await create_user_and_doc(db_session, "owner@example.com", str(docx_file))

    other_user = User(
        id=uuid.uuid4(),
        email="attacker@example.com",
        name="Attacker",
        hashed_password="pw",
    )
    db_session.add(other_user)
    await db_session.commit()

    pipeline_svc = DocumentPipelineService()

    with pytest.raises(DocumentNotFoundError):
        await pipeline_svc.delete_document(
            session=db_session,
            document_id=doc.id,
            user_id=other_user.id,
        )

    # Verify document and file remain intact
    await db_session.refresh(doc)
    assert doc is not None
    assert docx_file.exists()


async def test_pipeline_empty_document_0_chunks_handling(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify documents producing 0 chunks complete safely without error."""
    docx_file = tmp_path / "empty_chunks.docx"
    create_sample_docx(docx_file)

    user, doc = await create_user_and_doc(db_session, "empty_chunks@example.com", str(docx_file))

    chroma_dir = tmp_path / "chroma_empty"
    chroma_manager = ChromaClientManager(persist_directory=str(chroma_dir))
    mock_provider = MockEmbeddingProvider(dimension=768)

    pipeline_svc = DocumentPipelineService(
        chroma_manager=chroma_manager,
        embedding_provider=mock_provider,
    )

    from app.schemas.chunk import ChunkingResult
    empty_result = ChunkingResult(
        document_id=doc.id,
        user_id=user.id,
        chunks=[],
        total_chunks=0,
        total_tokens=0,
        total_characters=0,
    )

    with patch("app.services.pipeline_service.chunk_text_extraction", return_value=empty_result):
        result = await pipeline_svc.process_document(
            session=db_session,
            document_id=doc.id,
            user_id=user.id,
        )

    assert result.status == "completed"
    assert result.total_chunks == 0
    assert result.active_version == 0

    await db_session.refresh(doc)
    assert doc.processing_status == "completed"

    res_idx = await db_session.execute(
        select(DocumentIndexState).where(DocumentIndexState.document_id == doc.id)
    )
    state = res_idx.scalar_one_or_none()
    assert state is not None
    assert state.status == "indexed"
    assert state.total_chunks == 0
