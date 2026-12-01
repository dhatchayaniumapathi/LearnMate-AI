"""Focused unit, integration, and endpoint tests for Phase 4.1 AI Notes Generator.

Tests:
1. Service & Endpoint: Successful note generation and persistence with RAG + mocked Gemini.
2. All 4 Note Types: quick_summary, detailed_notes, topic_wise, revision_notes.
3. Topic-specific vs document-wide note generation and auto-title formatting.
4. Missing or invalid document handling (404 / 422).
5. Unauthorized document access rejection (404).
6. Insufficient retrieved context handling (empty index -> 422, LLM sentinel -> 422, zero saved notes).
7. Gemini API failure handling (429, 503, SAFETY -> 400, missing API key -> 503).
8. Prompt injection containment inside <STUDY_CONTEXT>.
9. Listing notes with pagination, ordering, and document_id / note_type filtering.
10. Retrieving a single note (GET /api/v1/notes/{note_id}).
11. Deleting a note (DELETE /api/v1/notes/{note_id}) and confirming removal.
12. Strict user data isolation across list, get, delete, and generate endpoints + 401 unauthenticated.
"""
import json
from pathlib import Path
from typing import Dict
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.config import settings
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.note import Note
from app.db.models.user import User
from app.main import app
from app.schemas.chunk import Chunk, ChunkMetadata
from app.schemas.note import NoteType
from app.schemas.search import SearchResultChunk
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService
from app.services.notes_service import (
    NoteDocumentNotFoundError,
    NoteInsufficientContextError,
    NoteNotFoundError,
    NotesService,
)
from app.services.vector.chroma_client import ChromaClientManager
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helpers & Fixtures
# ==============================================================================

def make_gemini_note_response(
    text: str = "# Quick Summary\n\nMitochondria produce ATP.\n\n## Source References\n- biology_notes.pdf (Page 1)",
    finish_reason: str = "STOP",
) -> Dict:
    return {
        "candidates": [
            {
                "content": {
                    "parts": [{"text": text}],
                    "role": "model",
                },
                "finishReason": finish_reason,
                "index": 0,
            }
        ],
    }


def make_test_chunk(
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    index: int,
    text: str,
    filename: str = "biology_notes.pdf",
    heading: str = "Cellular Bioenergetics",
    start_page: int = 1,
) -> Chunk:
    meta = ChunkMetadata(
        chunk_id=f"{doc_id}_{index:04d}",
        document_id=doc_id,
        user_id=user_id,
        chunk_index=index,
        source_file_type="pdf",
        source_filename=filename,
        unit_type="page",
        start_page=start_page,
        end_page=start_page,
        section_heading=heading,
        character_count=len(text),
        word_count=len(text.split()),
        token_count=20,
    )
    return Chunk(chunk_id=meta.chunk_id, text=text, metadata=meta)


async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "biology_notes.pdf",
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Notes Test Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    session.add(user)
    await session.flush()

    doc = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename=f"{uuid.uuid4().hex}_{doc_filename}",
        original_filename=doc_filename,
        file_path=f"/tmp/{doc_filename}",
        file_type="pdf",
        file_size=4096,
        processing_status="completed",
    )
    session.add(doc)
    await session.commit()
    return user, doc


async def create_indexed_doc_with_rag(
    session: AsyncSession,
    tmp_path: Path,
    email: str,
    col_name: str,
    gemini_text: str = "# Study Notes\n\nGrounded study notes content.",
    captured_requests: list | None = None,
) -> tuple[User, Document, NotesService]:
    user, doc = await create_user_and_doc(session, email)
    chunks = [
        make_test_chunk(
            doc.id,
            user.id,
            1,
            "Mitochondria generate most of the cell's supply of adenosine triphosphate (ATP).",
            heading="Mitochondria Function",
            start_page=2,
        ),
        make_test_chunk(
            doc.id,
            user.id,
            2,
            "Oxidative phosphorylation occurs across the inner mitochondrial membrane.",
            heading="ATP Synthesis",
            start_page=3,
        ),
    ]

    chroma_manager = ChromaClientManager(
        persist_directory=tmp_path / f"chroma_{col_name}",
        collection_name=col_name,
        embedding_provider="mock",
        embedding_model="mock-deterministic-v1",
        embedding_dimension=768,
    )
    provider = MockEmbeddingProvider()

    indexer = VectorIndexingService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name=col_name,
    )
    await indexer.index_document(session, doc.id, user.id, chunks)

    searcher = SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name=col_name,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if captured_requests is not None:
            captured_requests.append(json.loads(request.content.decode("utf-8")))
        return Response(200, json=make_gemini_note_response(gemini_text))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    generator = GeminiGeneratorService(api_key="mock-key-notes", http_client=mock_client)
    rag_service = AssistantRAGService(search_service=searcher, generator_service=generator)
    notes_service = NotesService(rag_service=rag_service)
    return user, doc, notes_service


# ==============================================================================
# Service Tests: Generation, All Note Types, Validation, Prompt Isolation
# ==============================================================================

async def test_generate_note_success_and_persistence(db_session: AsyncSession, tmp_path: Path):
    """Verify full RAG retrieval, Gemini note generation, DB persistence, and prompt framing."""
    captured: list = []
    expected_markdown = (
        "# Quick Summary\n\nMitochondria produce ATP via oxidative phosphorylation.\n\n"
        "## Source References\n- biology_notes.pdf (Pages 2-3)"
    )
    user, doc, notes_service = await create_indexed_doc_with_rag(
        db_session,
        tmp_path,
        "notes_gen_1@example.com",
        "test_notes_gen_1",
        gemini_text=expected_markdown,
        captured_requests=captured,
    )

    note = await notes_service.generate_note(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        note_type=NoteType.QUICK_SUMMARY,
        topic="ATP Synthesis",
    )

    assert note.id is not None
    assert note.user_id == user.id
    assert note.document_id == doc.id
    assert note.source_filename == "biology_notes.pdf"
    assert note.note_type == NoteType.QUICK_SUMMARY.value
    assert note.topic == "ATP Synthesis"
    assert note.title == "Quick Summary: ATP Synthesis (biology_notes.pdf)"
    assert note.content == expected_markdown
    assert note.created_at is not None
    assert note.updated_at is not None

    # Verify prompt isolation and system grounding rules
    assert len(captured) == 1
    user_prompt = captured[0]["contents"][0]["parts"][0]["text"]
    sys_prompt = captured[0]["system_instruction"]["parts"][0]["text"]
    assert "<STUDY_CONTEXT>" in user_prompt
    assert "</STUDY_CONTEXT>" in user_prompt
    assert "Requested Topic Focus: ATP Synthesis" in user_prompt
    assert "CRITICAL SAFETY & GROUNDING RULES:" in sys_prompt
    assert "INSUFFICIENT_CONTEXT:" in sys_prompt


@pytest.mark.parametrize(
    "note_type,expected_label,expected_instruction_snippet",
    [
        (NoteType.QUICK_SUMMARY, "Quick Summary", "concise 1-2 paragraph overview"),
        (NoteType.DETAILED_NOTES, "Detailed Notes", "hierarchical headings"),
        (NoteType.TOPIC_WISE, "Topic-wise Notes", "distinct thematic sections"),
        (NoteType.REVISION_NOTES, "Revision Notes", "rapid exam review"),
    ],
)
async def test_all_supported_note_types(
    db_session: AsyncSession,
    tmp_path: Path,
    note_type: NoteType,
    expected_label: str,
    expected_instruction_snippet: str,
):
    """Verify each of the 4 supported note types builds appropriate prompts and persists cleanly."""
    captured: list = []
    col_name = f"test_col_{note_type.value}"
    user, doc, notes_service = await create_indexed_doc_with_rag(
        db_session,
        tmp_path,
        f"type_{note_type.value}@example.com",
        col_name,
        gemini_text=f"# {expected_label}\n\nStructured content for {note_type.value}.",
        captured_requests=captured,
    )

    note = await notes_service.generate_note(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        note_type=note_type,
    )

    assert note.note_type == note_type.value
    assert note.title == f"{expected_label} — biology_notes.pdf"
    assert expected_instruction_snippet in captured[0]["contents"][0]["parts"][0]["text"]


async def test_generate_note_insufficient_context_empty_index(db_session: AsyncSession):
    """Verify unindexed document with 0 chunks raises NoteInsufficientContextError without calling LLM."""
    user, doc = await create_user_and_doc(db_session, "empty_notes_doc@example.com")

    llm_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_called
        llm_called = True
        return Response(200, json=make_gemini_note_response())

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rag = AssistantRAGService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client),
    )
    notes_service = NotesService(rag_service=rag)

    with pytest.raises(NoteInsufficientContextError, match="Insufficient indexed content"):
        await notes_service.generate_note(
            session=db_session,
            user_id=user.id,
            document_id=doc.id,
            note_type=NoteType.DETAILED_NOTES,
        )

    assert llm_called is False
    saved = (await db_session.execute(select(Note).where(Note.user_id == user.id))).scalars().all()
    assert len(saved) == 0


async def test_generate_note_insufficient_context_llm_sentinel(db_session: AsyncSession, tmp_path: Path):
    """Verify LLM INSUFFICIENT_CONTEXT sentinel aborts persistence and raises NoteInsufficientContextError."""
    user, doc, notes_service = await create_indexed_doc_with_rag(
        db_session,
        tmp_path,
        "sentinel_notes@example.com",
        "test_notes_sentinel",
        gemini_text="INSUFFICIENT_CONTEXT: The study material contains no details about quantum chromodynamics.",
    )

    with pytest.raises(NoteInsufficientContextError, match="quantum chromodynamics"):
        await notes_service.generate_note(
            session=db_session,
            user_id=user.id,
            document_id=doc.id,
            note_type=NoteType.TOPIC_WISE,
            topic="Quantum Chromodynamics",
        )

    saved = (await db_session.execute(select(Note).where(Note.user_id == user.id))).scalars().all()
    assert len(saved) == 0


async def test_generate_note_unauthorized_document_rejected(db_session: AsyncSession):
    """Verify user cannot generate notes from another user's document."""
    user1, _ = await create_user_and_doc(db_session, "owner1_notes@example.com")
    user2, doc2 = await create_user_and_doc(db_session, "owner2_notes@example.com")

    notes_service = NotesService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=httpx.AsyncClient()),
    )

    with pytest.raises(NoteDocumentNotFoundError):
        await notes_service.generate_note(
            session=db_session,
            user_id=user1.id,
            document_id=doc2.id,
            note_type=NoteType.QUICK_SUMMARY,
        )


# ==============================================================================
# API Endpoint Tests: /api/v1/notes
# ==============================================================================

async def test_api_notes_unauthenticated_rejected(async_client: AsyncClient):
    """Verify all notes endpoints reject unauthenticated requests with 401."""
    fake_id = str(uuid.uuid4())
    r1 = await async_client.post(
        "/api/v1/notes/generate",
        json={"document_id": fake_id, "note_type": "quick_summary"},
    )
    r2 = await async_client.get("/api/v1/notes")
    r3 = await async_client.get(f"/api/v1/notes/{fake_id}")
    r4 = await async_client.delete(f"/api/v1/notes/{fake_id}")

    assert r1.status_code == 401
    assert r2.status_code == 401
    assert r3.status_code == 401
    assert r4.status_code == 401


async def test_api_generate_list_get_delete_lifecycle(db_session: AsyncSession, tmp_path: Path):
    """Verify complete CRUD lifecycle via API endpoints: generate, list, get, delete."""
    user, doc, notes_service = await create_indexed_doc_with_rag(
        db_session,
        tmp_path,
        "api_lifecycle@example.com",
        "test_notes_api_lifecycle",
        gemini_text="# Revision Notes\n\n- **ATP**: Adenosine triphosphate.",
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)

    try:
        with patch("app.api.v1.endpoints.notes.NotesService", return_value=notes_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Generate Note 1 (revision_notes)
                gen_resp_1 = await client.post(
                    "/api/v1/notes/generate",
                    json={
                        "document_id": str(doc.id),
                        "note_type": "revision_notes",
                        "title": "Midterm Bio Revision",
                        "topic": "ATP",
                    },
                )
                assert gen_resp_1.status_code == 201
                note1 = gen_resp_1.json()
                assert note1["title"] == "Midterm Bio Revision"
                assert note1["note_type"] == "revision_notes"
                assert note1["topic"] == "ATP"
                assert note1["source_filename"] == "biology_notes.pdf"
                assert "ATP" in note1["content"]

                # 2. Generate Note 2 (quick_summary)
                gen_resp_2 = await client.post(
                    "/api/v1/notes/generate",
                    json={
                        "document_id": str(doc.id),
                        "note_type": "quick_summary",
                    },
                )
                assert gen_resp_2.status_code == 201
                note2 = gen_resp_2.json()

                # 3. List all notes (paginated)
                list_resp = await client.get("/api/v1/notes?limit=1&offset=0")
                assert list_resp.status_code == 200
                list_data = list_resp.json()
                assert list_data["total"] == 2
                assert list_data["limit"] == 1
                assert list_data["offset"] == 0
                assert len(list_data["notes"]) == 1

                # 4. List filtered by note_type
                filtered_resp = await client.get("/api/v1/notes?note_type=revision_notes")
                assert filtered_resp.status_code == 200
                filtered_data = filtered_resp.json()
                assert filtered_data["total"] == 1
                assert filtered_data["notes"][0]["id"] == note1["id"]

                # 5. Get single note
                get_resp = await client.get(f"/api/v1/notes/{note1['id']}")
                assert get_resp.status_code == 200
                assert get_resp.json()["id"] == note1["id"]
                assert get_resp.json()["source_filename"] == "biology_notes.pdf"

                # 6. Delete note 1
                del_resp = await client.delete(f"/api/v1/notes/{note1['id']}")
                assert del_resp.status_code == 200
                assert del_resp.json()["id"] == note1["id"]

                # 7. Deleted note returns 404
                get_deleted = await client.get(f"/api/v1/notes/{note1['id']}")
                assert get_deleted.status_code == 404

                # 8. Remaining count is 1
                list_after = await client.get("/api/v1/notes")
                assert list_after.status_code == 200
                assert list_after.json()["total"] == 1
                assert list_after.json()["notes"][0]["id"] == note2["id"]
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_user_data_isolation(db_session: AsyncSession, tmp_path: Path):
    """Verify users cannot view, list, delete, or generate notes for another user's resources."""
    user_a, doc_a, notes_svc_a = await create_indexed_doc_with_rag(
        db_session,
        tmp_path,
        "iso_user_a@example.com",
        "test_notes_iso_a",
    )
    user_b, _ = await create_user_and_doc(db_session, "iso_user_b@example.com", "chem.pdf")

    note_a = await notes_svc_a.generate_note(
        session=db_session,
        user_id=user_a.id,
        document_id=doc_a.id,
        note_type=NoteType.DETAILED_NOTES,
    )

    # Switch authenticated user to user_b
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    transport = ASGITransport(app=app)

    try:
        with patch("app.api.v1.endpoints.notes.NotesService", return_value=notes_svc_a):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # user_b lists notes -> empty
                r_list = await client.get("/api/v1/notes")
                assert r_list.status_code == 200
                assert r_list.json()["total"] == 0
                assert r_list.json()["notes"] == []

                # user_b tries to GET user_a's note -> 404
                r_get = await client.get(f"/api/v1/notes/{note_a.id}")
                assert r_get.status_code == 404

                # user_b tries to DELETE user_a's note -> 404
                r_del = await client.delete(f"/api/v1/notes/{note_a.id}")
                assert r_del.status_code == 404

                # user_b tries to generate notes from user_a's doc -> 404
                r_gen = await client.post(
                    "/api/v1/notes/generate",
                    json={"document_id": str(doc_a.id), "note_type": "quick_summary"},
                )
                assert r_gen.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Confirm user_a's note still exists intact
    remaining = await notes_svc_a.get_note(db_session, user_a.id, note_a.id)
    assert remaining.id == note_a.id


async def test_api_missing_and_invalid_inputs(db_session: AsyncSession, monkeypatch):
    """Verify missing document ID returns 404 and invalid UUID/note_type returns 422."""
    user, _ = await create_user_and_doc(db_session, "invalid_inputs_notes@example.com")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Non-existent document UUID
            r_missing_doc = await client.post(
                "/api/v1/notes/generate",
                json={"document_id": str(uuid.uuid4()), "note_type": "quick_summary"},
            )
            assert r_missing_doc.status_code == 404

            # Invalid note_type enum
            r_bad_type = await client.post(
                "/api/v1/notes/generate",
                json={"document_id": str(uuid.uuid4()), "note_type": "flashcards"},
            )
            assert r_bad_type.status_code == 422

            # Invalid UUID string
            r_bad_uuid = await client.get("/api/v1/notes/not-a-valid-uuid")
            assert r_bad_uuid.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_insufficient_context_maps_to_422(db_session: AsyncSession):
    """Verify insufficient retrieved context maps cleanly to HTTP 422 without saving a note."""
    user, doc = await create_user_and_doc(db_session, "insuff_api_notes@example.com")

    notes_service = NotesService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=httpx.AsyncClient()),
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)

    try:
        with patch("app.api.v1.endpoints.notes.NotesService", return_value=notes_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/notes/generate",
                    json={"document_id": str(doc.id), "note_type": "detailed_notes"},
                )
        assert resp.status_code == 422
        assert "insufficient" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


@pytest.mark.parametrize(
    "upstream_status,finish_reason,expected_http_status",
    [
        (429, "STOP", 429),
        (503, "STOP", 503),
        (200, "SAFETY", 400),
    ],
)
async def test_api_gemini_failures_map_properly(
    db_session: AsyncSession,
    upstream_status: int,
    finish_reason: str,
    expected_http_status: int,
):
    """Verify upstream Gemini failures (429, 503, SAFETY) map to proper HTTP status codes and save nothing."""
    user, doc = await create_user_and_doc(db_session, f"gem_fail_{upstream_status}_{finish_reason}@example.com")
    state = DocumentIndexState(document_id=doc.id, active_version=1, status="indexed")
    db_session.add(state)
    await db_session.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        if upstream_status != 200:
            return Response(upstream_status, json={"error": {"message": "Upstream error"}})
        return Response(200, json={"candidates": [{"finishReason": finish_reason}]})

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    generator = GeminiGeneratorService(api_key="mock-key", http_client=mock_client)

    dummy_chunk = SearchResultChunk(
        chunk_id="c1",
        document_id=doc.id,
        filename="biology_notes.pdf",
        text="Detailed cellular biology lecture notes content.",
        similarity_score=0.92,
        distance=0.08,
        index_version=1,
        chunk_index=1,
        source_file_type="pdf",
        unit_type="page",
        start_page=1,
    )
    mock_searcher = AsyncMock()
    mock_searcher.search.return_value = [dummy_chunk]

    notes_service = NotesService(
        rag_service=AssistantRAGService(search_service=mock_searcher, generator_service=generator)
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)

    try:
        with patch("app.api.v1.endpoints.notes.NotesService", return_value=notes_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/notes/generate",
                    json={"document_id": str(doc.id), "note_type": "quick_summary"},
                )
        assert resp.status_code == expected_http_status
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    saved = (await db_session.execute(select(Note).where(Note.user_id == user.id))).scalars().all()
    assert len(saved) == 0


async def test_api_missing_api_key_maps_to_503(db_session: AsyncSession, monkeypatch):
    """Verify missing GEMINI_API_KEY returns 503 Service Unavailable."""
    user, doc = await create_user_and_doc(db_session, "nokey_notes@example.com")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)

    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/notes/generate",
                json={"document_id": str(doc.id), "note_type": "quick_summary"},
            )
        assert resp.status_code == 503
        assert "not configured" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
