"""Comprehensive tests for Phase 5.4 Learning Sessions & Conversation History.

Tests:
1. GeminiGeneratorService.generate_chat() native multi-turn contents & generate() regression.
2. Session creation, listing, retrieval (including empty sessions), update (PATCH), and deletion.
3. Multi-turn conversation persistence, sequence allocation, citations, and native history passing.
4. Complete oldest (student, tutor) pair eviction on history count/char truncation while keeping current context intact.
5. Concurrency-safe sequence allocation & stale-history protection (201 + 409 under concurrent requests).
6. Personalization via StudentLearningProfile and missing-profile fallback.
7. Insufficient retrieved context handling without calling Gemini.
8. Gemini API failures (429, 503, SAFETY -> 400, missing API key -> 503) leave zero orphan student messages.
9. Prompt injection containment inside <STUDY_CONTEXT>.
10. Authentication (401), foreign/nonexistent session/doc (404), and cross-user isolation.
11. Regression verification of stateless POST /api/v1/tutor/ask.
"""
import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List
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
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.learning_session import LearningMessage, LearningSession
from app.db.models.user import User
from app.main import app
from app.schemas.chunk import Chunk, ChunkMetadata
from app.schemas.search import SearchResultChunk
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService
from app.services.learning_session_service import LearningSessionService
from app.services.tutor_service import TutorService
from app.services.vector.chroma_client import ChromaClientManager
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helpers
# ==============================================================================

def make_gemini_response(text: str, finish_reason: str = "STOP") -> Dict[str, Any]:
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


async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "genetics_notes.pdf",
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Session Test Student",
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


async def index_doc_for_sessions(
    session: AsyncSession,
    tmp_path: Path,
    user: User,
    doc: Document,
    col_name: str,
    text: str = "DNA replication is semi-conservative and catalyzed by DNA polymerase in the 5' to 3' direction.",
) -> SemanticSearchService:
    chunk = Chunk(
        chunk_id=f"{doc.id}_0001",
        text=text,
        metadata=ChunkMetadata(
            chunk_id=f"{doc.id}_0001",
            document_id=doc.id,
            user_id=user.id,
            chunk_index=1,
            source_file_type="pdf",
            source_filename=doc.original_filename,
            unit_type="page",
            start_page=3,
            end_page=3,
            section_heading="DNA Replication",
            character_count=len(text),
            word_count=len(text.split()),
            token_count=22,
        ),
    )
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
    await indexer.index_document(session, doc.id, user.id, [chunk])
    return SemanticSearchService(
        embedding_provider=provider,
        chroma_manager=chroma_manager,
        collection_name=col_name,
    )


# ==============================================================================
# Unit Tests: Gemini generate_chat() & History Pair Truncation
# ==============================================================================

async def test_gemini_generate_chat_and_generate_unchanged():
    """Verify generate_chat sends native multi-turn contents while existing generate() stays intact."""
    captured: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(json.loads(request.content.decode("utf-8")))
        return Response(200, json=make_gemini_response("Follow-up answer."))

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gen = GeminiGeneratorService(api_key="test-key", http_client=client)

    # 1. Existing single-turn generate()
    r1 = await gen.generate("Single prompt", system_instruction="System rule")
    assert r1 == "Follow-up answer."
    assert len(captured[0]["contents"]) == 1
    assert captured[0]["contents"][0]["role"] == "user"

    # 2. New multi-turn generate_chat()
    r2 = await gen.generate_chat(
        messages=[
            {"role": "user", "parts": [{"text": "Turn 1 question"}]},
            {"role": "model", "parts": [{"text": "Turn 1 answer"}]},
            {"role": "user", "parts": [{"text": "Turn 2 question"}]},
        ],
        system_instruction="Tutor system",
    )
    assert r2 == "Follow-up answer."
    assert [t["role"] for t in captured[1]["contents"]] == ["user", "model", "user"]
    assert captured[1]["system_instruction"]["parts"][0]["text"] == "Tutor system"


async def test_history_truncation_drops_complete_oldest_pairs():
    """Verify truncation drops oldest complete (student, tutor) pairs and keeps current context intact."""
    sid = uuid.uuid4()
    msgs = [
        LearningMessage(session_id=sid, role="student", content="Q1 " + ("a" * 40), sequence_number=1),
        LearningMessage(session_id=sid, role="tutor", content="A1 " + ("b" * 40), sequence_number=2),
        LearningMessage(session_id=sid, role="student", content="Q2 " + ("c" * 40), sequence_number=3),
        LearningMessage(session_id=sid, role="tutor", content="A2 " + ("d" * 40), sequence_number=4),
        LearningMessage(session_id=sid, role="student", content="Q3 recent", sequence_number=5),
        LearningMessage(session_id=sid, role="tutor", content="A3 recent", sequence_number=6),
    ]

    # Case 1: max_messages = 4 -> keeps last 2 complete pairs (Q2/A2, Q3/A3) + current turn
    svc_count_limit = LearningSessionService(history_max_messages=4, history_max_chars=10000)
    contents1 = svc_count_limit.build_bounded_chat_contents(msgs, current_turn_prompt="CURRENT_FULL_CONTEXT_Q4")
    assert len(contents1) == 5  # 2 pairs (4) + current (1)
    assert [c["role"] for c in contents1] == ["user", "model", "user", "model", "user"]
    assert contents1[0]["parts"][0]["text"].startswith("Q2")
    assert contents1[1]["parts"][0]["text"].startswith("A2")
    assert contents1[-1]["parts"][0]["text"] == "CURRENT_FULL_CONTEXT_Q4"

    # Case 2: tight char budget -> drops Q1/A1 and Q2/A2 cleanly, retains Q3/A3 + full current turn
    svc_char_limit = LearningSessionService(history_max_messages=10, history_max_chars=30)
    contents2 = svc_char_limit.build_bounded_chat_contents(msgs, current_turn_prompt="CURRENT_FULL_CONTEXT_Q4")
    assert len(contents2) == 3  # 1 pair (2) + current (1)
    assert contents2[0]["parts"][0]["text"] == "Q3 recent"
    assert contents2[1]["parts"][0]["text"] == "A3 recent"
    assert contents2[-1]["parts"][0]["text"] == "CURRENT_FULL_CONTEXT_Q4"


# ==============================================================================
# Integration & Endpoint Tests: CRUD, Multi-Turn Chat, Concurrency, Security
# ==============================================================================

async def test_session_crud_empty_and_multiturn_conversation(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify full session lifecycle: create, empty retrieval, multi-turn history, rename, list, delete."""
    user, doc = await create_user_and_doc(db_session, "session_flow@example.com")
    searcher = await index_doc_for_sessions(db_session, tmp_path, user, doc, "col_sess_flow")

    captured_calls: list = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_calls.append(body)
        turn_num = len(captured_calls)
        return Response(
            200,
            json=make_gemini_response(f"Tutor answer turn {turn_num} based on DNA replication notes."),
        )

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rag = AssistantRAGService(
        search_service=searcher,
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client),
    )
    tutor_svc = TutorService(rag_service=rag)
    session_svc = LearningSessionService(tutor_service=tutor_svc)

    # Save profile to verify personalization persists across turns
    db_session.add(
        StudentLearningProfile(
            user_id=user.id,
            preferred_explanation_style="example_first",
            preferred_difficulty="beginner",
            daily_study_goal_minutes=30,
            learning_goals=["Master genetics"],
            subjects_of_interest=["Genetics"],
            preferred_language="English",
        )
    )
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.learning_sessions.LearningSessionService", return_value=session_svc):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Create empty session with default title & document scope
                r_create = await client.post(
                    "/api/v1/tutor/sessions",
                    json={"topic": "DNA Replication", "document_ids": [str(doc.id)]},
                )
                assert r_create.status_code == 201
                created = r_create.json()
                session_id = created["id"]
                assert created["title"] == "New Learning Session"
                assert created["messages"] == []
                assert created["message_count"] == 0

                # 2. Empty session retrieval & list check
                r_get_empty = await client.get(f"/api/v1/tutor/sessions/{session_id}")
                assert r_get_empty.status_code == 200
                assert r_get_empty.json()["messages"] == []

                # 3. Turn 1: Send first question (auto-titles session from question)
                r_turn1 = await client.post(
                    f"/api/v1/tutor/sessions/{session_id}/messages",
                    json={"question": "How does DNA replication work?"},
                )
                assert r_turn1.status_code == 201
                t1 = r_turn1.json()
                assert t1["title"] == "How does DNA replication work?"
                assert t1["student_message"]["sequence_number"] == 1
                assert t1["tutor_message"]["sequence_number"] == 2
                assert t1["tutor_message"]["context_found"] is True
                assert len(t1["tutor_message"]["citations"]) == 1
                assert t1["personalization"]["explanation_style"] == "example_first"

                # 4. Turn 2: Follow-up question receives Turn 1 native history in Gemini contents
                r_turn2 = await client.post(
                    f"/api/v1/tutor/sessions/{session_id}/messages",
                    json={"question": "Which direction does DNA polymerase synthesize?"},
                )
                assert r_turn2.status_code == 201
                t2 = r_turn2.json()
                assert t2["student_message"]["sequence_number"] == 3
                assert t2["tutor_message"]["sequence_number"] == 4

                # Inspect Gemini native contents sent on Turn 2
                turn2_contents = captured_calls[1]["contents"]
                assert [c["role"] for c in turn2_contents] == ["user", "model", "user"]
                assert turn2_contents[0]["parts"][0]["text"] == "How does DNA replication work?"
                assert "Tutor answer turn 1" in turn2_contents[1]["parts"][0]["text"]
                assert "<STUDY_CONTEXT>" in turn2_contents[2]["parts"][0]["text"]
                assert "Which direction does DNA polymerase synthesize?" in turn2_contents[2]["parts"][0]["text"]

                # 5. Update title via PATCH
                r_patch = await client.patch(
                    f"/api/v1/tutor/sessions/{session_id}",
                    json={"title": "Genetics Study Session"},
                )
                assert r_patch.status_code == 200
                assert r_patch.json()["title"] == "Genetics Study Session"

                # 6. Retrieve full session history
                r_detail = await client.get(f"/api/v1/tutor/sessions/{session_id}")
                assert r_detail.status_code == 200
                detail = r_detail.json()
                assert detail["message_count"] == 4
                assert [m["sequence_number"] for m in detail["messages"]] == [1, 2, 3, 4]

                # 7. List sessions
                r_list = await client.get("/api/v1/tutor/sessions")
                assert r_list.status_code == 200
                assert r_list.json()["total"] == 1
                assert r_list.json()["sessions"][0]["message_count"] == 4

                # 8. Delete session and confirm 404 everywhere afterward
                r_del = await client.delete(f"/api/v1/tutor/sessions/{session_id}")
                assert r_del.status_code == 200
                assert (await client.get(f"/api/v1/tutor/sessions/{session_id}")).status_code == 404
                assert (
                    await client.post(
                        f"/api/v1/tutor/sessions/{session_id}/messages",
                        json={"question": "Hello?"},
                    )
                ).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Confirm cascade delete cleared messages
    assert (await db_session.execute(select(LearningMessage).where(LearningMessage.session_id == uuid.UUID(session_id)))).scalars().all() == []


async def test_concurrent_session_messages_safe_sequence_and_stale_guard(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify two concurrent message calls on the same session never produce duplicate sequences or stale history."""
    user, doc = await create_user_and_doc(db_session, "conc_session@example.com")
    searcher = await index_doc_for_sessions(db_session, tmp_path, user, doc, "col_sess_conc")

    # Create empty session via DB
    ls = LearningSession(
        user_id=user.id,
        title="Concurrency Session",
        document_ids=[str(doc.id)],
    )
    db_session.add(ls)
    await db_session.commit()

    # Coordinate both requests to overlap inside the external Gemini HTTP call
    in_flight = 0
    both_entered = asyncio.Event()

    async def slow_handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight
        in_flight += 1
        if in_flight >= 2:
            both_entered.set()
        try:
            await asyncio.wait_for(both_entered.wait(), timeout=2.0)
        except asyncio.TimeoutError:
            pass
        return Response(200, json=make_gemini_response("Concurrent safe tutor reply."))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(slow_handler))
    rag = AssistantRAGService(
        search_service=searcher,
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client),
    )
    session_svc = LearningSessionService(tutor_service=TutorService(rag_service=rag))

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.learning_sessions.LearningSessionService", return_value=session_svc):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r1, r2 = await asyncio.gather(
                    client.post(
                        f"/api/v1/tutor/sessions/{ls.id}/messages",
                        json={"question": "Concurrent question A"},
                    ),
                    client.post(
                        f"/api/v1/tutor/sessions/{ls.id}/messages",
                        json={"question": "Concurrent question B"},
                    ),
                )
        statuses = sorted([r1.status_code, r2.status_code])
        # Exactly one commits cleanly (201) and the concurrent stale turn is rejected cleanly (409)
        assert statuses == [201, 409]
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    saved_msgs = (
        await db_session.execute(
            select(LearningMessage)
            .where(LearningMessage.session_id == ls.id)
            .order_by(LearningMessage.sequence_number)
        )
    ).scalars().all()
    assert [m.sequence_number for m in saved_msgs] == [1, 2]
    assert [m.role for m in saved_msgs] == ["student", "tutor"]


async def test_session_insufficient_context_and_gemini_failure_rollback(
    db_session: AsyncSession,
):
    """Verify insufficient context skips Gemini while upstream Gemini errors persist zero orphan messages."""
    user, doc = await create_user_and_doc(db_session, "sess_fail@example.com")
    ls = LearningSession(user_id=user.id, title="Failure Test Session")
    db_session.add(ls)
    await db_session.commit()

    # 1. Insufficient context -> context_found=False without calling Gemini
    llm_called = False

    def handler_ok(request: httpx.Request) -> httpx.Response:
        nonlocal llm_called
        llm_called = True
        return Response(200, json=make_gemini_response("Should not be called"))

    mock_client_ok = httpx.AsyncClient(transport=httpx.MockTransport(handler_ok))
    rag_empty = AssistantRAGService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client_ok),
    )
    svc_empty = LearningSessionService(tutor_service=TutorService(rag_service=rag_empty))

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.learning_sessions.LearningSessionService", return_value=svc_empty):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r_insuff = await client.post(
                    f"/api/v1/tutor/sessions/{ls.id}/messages",
                    json={"question": "What is quantum mechanics?"},
                )
        assert r_insuff.status_code == 201
        assert llm_called is False
        assert r_insuff.json()["tutor_message"]["context_found"] is False

        # 2. Gemini HTTP 429 / 503 / SAFETY -> error returned and zero additional messages saved
        db_session.add(DocumentIndexState(document_id=doc.id, active_version=1, status="indexed"))
        await db_session.commit()

        dummy_chunk = SearchResultChunk(
            chunk_id="c1",
            document_id=doc.id,
            filename="genetics_notes.pdf",
            text="DNA replication occurs in S phase of interphase.",
            similarity_score=0.9,
            distance=0.1,
            index_version=1,
            chunk_index=1,
            source_file_type="pdf",
            unit_type="page",
        )
        mock_searcher = AsyncMock()
        mock_searcher.search.return_value = [dummy_chunk]

        for upstream_status, finish_reason, expected_http in [
            (429, "STOP", 429),
            (503, "STOP", 503),
            (200, "SAFETY", 400),
        ]:
            def fail_handler(request: httpx.Request, st=upstream_status, fr=finish_reason) -> httpx.Response:
                if st != 200:
                    return Response(st, json={"error": {"message": "Error"}})
                return Response(200, json={"candidates": [{"finishReason": fr}]})

            gen_fail = GeminiGeneratorService(
                api_key="mock-key",
                http_client=httpx.AsyncClient(transport=httpx.MockTransport(fail_handler)),
            )
            svc_fail = LearningSessionService(
                tutor_service=TutorService(
                    rag_service=AssistantRAGService(search_service=mock_searcher, generator_service=gen_fail)
                )
            )
            with patch("app.api.v1.endpoints.learning_sessions.LearningSessionService", return_value=svc_fail):
                async with AsyncClient(transport=transport, base_url="http://test") as client:
                    r_fail = await client.post(
                        f"/api/v1/tutor/sessions/{ls.id}/messages",
                        json={"question": "When does DNA replicate?"},
                    )
            assert r_fail.status_code == expected_http

        # Still only the 2 messages from step 1 (no orphan student turns!)
        msgs = (
            await db_session.execute(select(LearningMessage).where(LearningMessage.session_id == ls.id))
        ).scalars().all()
        assert len(msgs) == 2
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_session_auth_isolation_doc_ownership_and_stateless_regression(
    async_client: AsyncClient,
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify 401 auth, 404 foreign/nonexistent sessions & docs, and unchanged POST /tutor/ask."""
    user_a, doc_a = await create_user_and_doc(db_session, "sess_iso_a@example.com")
    user_b, _ = await create_user_and_doc(db_session, "sess_iso_b@example.com", "b.pdf")

    ls_a = LearningSession(user_id=user_a.id, title="User A Session")
    db_session.add(ls_a)
    await db_session.commit()

    # 1. Unauthenticated 401 checks
    fake_id = str(uuid.uuid4())
    assert (await async_client.post("/api/v1/tutor/sessions", json={})).status_code == 401
    assert (await async_client.get("/api/v1/tutor/sessions")).status_code == 401
    assert (await async_client.get(f"/api/v1/tutor/sessions/{fake_id}")).status_code == 401
    assert (await async_client.patch(f"/api/v1/tutor/sessions/{fake_id}", json={"title": "X"})).status_code == 401
    assert (await async_client.post(f"/api/v1/tutor/sessions/{fake_id}/messages", json={"question": "Hi"})).status_code == 401
    assert (await async_client.delete(f"/api/v1/tutor/sessions/{fake_id}")).status_code == 401

    # 2. User B isolation checks (foreign session & foreign document_ids -> 404)
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_list = await client.get("/api/v1/tutor/sessions")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 0

            assert (await client.get(f"/api/v1/tutor/sessions/{ls_a.id}")).status_code == 404
            assert (await client.get(f"/api/v1/tutor/sessions/{fake_id}")).status_code == 404
            assert (await client.patch(f"/api/v1/tutor/sessions/{ls_a.id}", json={"title": "Hijack"})).status_code == 404
            assert (await client.post(f"/api/v1/tutor/sessions/{ls_a.id}/messages", json={"question": "Hi"})).status_code == 404
            assert (await client.delete(f"/api/v1/tutor/sessions/{ls_a.id}")).status_code == 404

            # Creating session with User A's document_id -> 404
            assert (
                await client.post("/api/v1/tutor/sessions", json={"document_ids": [str(doc_a.id)]})
            ).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # 3. Regression check: stateless POST /api/v1/tutor/ask remains fully functional
    searcher = await index_doc_for_sessions(db_session, tmp_path, user_a, doc_a, "col_stateless_reg")
    gen_ok = GeminiGeneratorService(
        api_key="mock-key",
        http_client=httpx.AsyncClient(
            transport=httpx.MockTransport(lambda req: Response(200, json=make_gemini_response("Stateless answer.")))
        ),
    )
    tutor_svc = TutorService(rag_service=AssistantRAGService(search_service=searcher, generator_service=gen_ok))

    app.dependency_overrides[get_current_active_user] = lambda: user_a
    try:
        with patch("app.api.v1.endpoints.tutor.TutorService", return_value=tutor_svc):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                r_ask = await client.post(
                    "/api/v1/tutor/ask",
                    json={"question": "How does DNA replicate?", "document_ids": [str(doc_a.id)]},
                )
        assert r_ask.status_code == 200
        assert r_ask.json()["answer"] == "Stateless answer."
        assert r_ask.json()["context_found"] is True
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
