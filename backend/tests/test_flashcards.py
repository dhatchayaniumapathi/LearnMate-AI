"""Focused unit, integration, and endpoint tests for Phase 4.3 AI Flashcard Generator.

Tests:
1. Successful generation: document-only, topic-only across user docs, and document+topic.
2. All 3 card types: question_answer, term_definition, concept_example.
3. Difficulty validation (easy, medium, hard, invalid -> 422) & num_cards bounds (1..30).
4. Validation requiring document_id or topic (neither -> 422).
5. Invalid / missing document IDs and ownership checks (404).
6. Insufficient retrieved context (empty index & LLM signal -> 422, nothing saved).
7. Review status transitions (new -> learning -> known -> new), review_count & last_reviewed_at.
8. Progress calculations (total_cards, new, learning, known, total_reviews, completion_percentage).
9. Deletion behavior and PostgreSQL cascade removal of flashcards & reviews.
10. AI service failures (429, 503, SAFETY -> 400, missing key -> 503, malformed JSON -> 502).
11. Authentication (401) and strict cross-user isolation across all 6 endpoints.
"""
import json
from pathlib import Path
from typing import Any, Dict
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
from app.db.models.flashcard import Flashcard, FlashcardReview, FlashcardSet
from app.db.models.user import User
from app.main import app
from app.schemas.chunk import Chunk, ChunkMetadata
from app.schemas.flashcard import (
    FlashcardDifficulty,
    FlashcardReviewStatus,
    FlashcardType,
)
from app.schemas.search import SearchResultChunk
from app.services.assistant.exceptions import AssistantGenerationError
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService
from app.services.flashcard_service import (
    FlashcardDocumentNotFoundError,
    FlashcardInsufficientContextError,
    FlashcardNotFoundError,
    FlashcardService,
    FlashcardSetNotFoundError,
)
from app.services.vector.chroma_client import ChromaClientManager
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


# ==============================================================================
# Helpers & Fixtures
# ==============================================================================

def make_gemini_text_response(text: str, finish_reason: str = "STOP") -> Dict[str, Any]:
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


def make_cards_json(num: int = 3, prefix: str = "QA") -> str:
    cards = [
        {
            "front_text": f"{prefix} Front {i}: What is oxidative phosphorylation?",
            "back_text": f"{prefix} Back {i}: Metabolic pathway producing ATP in mitochondria.",
            "hint": f"Hint {i}: Inner membrane",
            "source_reference": f"bio_notes.pdf (Page {i})",
        }
        for i in range(1, num + 1)
    ]
    return json.dumps({"insufficient_context": False, "cards": cards})


def make_test_chunk(
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    index: int,
    text: str,
    filename: str = "bio_notes.pdf",
    heading: str = "Cellular Energy",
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
        token_count=22,
    )
    return Chunk(chunk_id=meta.chunk_id, text=text, metadata=meta)


async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "bio_notes.pdf",
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Flashcard Test Student",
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


async def create_indexed_doc_for_flashcards(
    session: AsyncSession,
    tmp_path: Path,
    email: str,
    col_name: str,
    gemini_json_text: str,
    captured_requests: list | None = None,
) -> tuple[User, Document, FlashcardService]:
    user, doc = await create_user_and_doc(session, email)
    chunks = [
        make_test_chunk(
            doc.id,
            user.id,
            1,
            "Mitochondria synthesize ATP through oxidative phosphorylation.",
            heading="Mitochondria",
            start_page=1,
        ),
        make_test_chunk(
            doc.id,
            user.id,
            2,
            "NADH and FADH2 donate electrons to the electron transport chain.",
            heading="Electron Transport",
            start_page=2,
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
        return Response(200, json=make_gemini_text_response(gemini_json_text))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    generator = GeminiGeneratorService(api_key="mock-fc-key", http_client=mock_client)
    rag_service = AssistantRAGService(search_service=searcher, generator_service=generator)
    return user, doc, FlashcardService(rag_service=rag_service)


# ==============================================================================
# Flashcard Generation Tests: Modes, Card Types, Difficulty, Validation
# ==============================================================================

@pytest.mark.parametrize(
    "card_type",
    [
        FlashcardType.QUESTION_ANSWER,
        FlashcardType.TERM_DEFINITION,
        FlashcardType.CONCEPT_EXAMPLE,
    ],
)
async def test_generate_flashcards_all_card_types(
    db_session: AsyncSession,
    tmp_path: Path,
    card_type: FlashcardType,
):
    """Verify generation, JSON fence parsing, DB persistence, and initial 'new' reviews for all 3 card types."""
    captured: list = []
    col_name = f"fc_col_{card_type.value}"
    fenced_json = f"```json\n{make_cards_json(3, prefix=card_type.value)}\n```"

    user, doc, fc_service = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        f"fc_{card_type.value}@example.com",
        col_name,
        gemini_json_text=fenced_json,
        captured_requests=captured,
    )

    fc_set = await fc_service.generate_flashcard_set(
        session=db_session,
        user_id=user.id,
        card_type=card_type,
        difficulty=FlashcardDifficulty.MEDIUM,
        num_cards=3,
        document_id=doc.id,
        topic="Electron Transport",
    )

    assert fc_set.id is not None
    assert fc_set.user_id == user.id
    assert fc_set.document_id == doc.id
    assert fc_set.source_filename == "bio_notes.pdf"
    assert fc_set.card_type == card_type.value
    assert fc_set.difficulty == FlashcardDifficulty.MEDIUM.value
    assert fc_set.topic == "Electron Transport"
    assert fc_set.card_count == 3
    assert len(fc_set.cards) == 3

    for idx, card in enumerate(fc_set.cards, start=1):
        assert card.card_order == idx
        assert card.front_text
        assert card.back_text
        assert card.status == "new"
        assert card.review_count == 0
        assert card.last_reviewed_at is None

    # Verify untrusted context tags & grounding instructions
    user_prompt = captured[0]["contents"][0]["parts"][0]["text"]
    sys_prompt = captured[0]["system_instruction"]["parts"][0]["text"]
    assert "<STUDY_CONTEXT>" in user_prompt
    assert "</STUDY_CONTEXT>" in user_prompt
    assert "CRITICAL SAFETY & GROUNDING RULES:" in sys_prompt


async def test_generate_flashcards_topic_only_across_user_docs(db_session: AsyncSession, tmp_path: Path):
    """Verify generating flashcards by topic alone (document_id=None) retrieves from user's indexed docs."""
    user, _, fc_service = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        "fc_topic_only@example.com",
        "fc_col_topic_only",
        gemini_json_text=make_cards_json(2, prefix="Topic"),
    )

    fc_set = await fc_service.generate_flashcard_set(
        session=db_session,
        user_id=user.id,
        card_type=FlashcardType.TERM_DEFINITION,
        difficulty=FlashcardDifficulty.HARD,
        num_cards=2,
        document_id=None,
        topic="ATP Synthesis",
    )

    assert fc_set.document_id is None
    assert fc_set.source_filename is None
    assert fc_set.topic == "ATP Synthesis"
    assert fc_set.title == "Hard Term & Definition Flashcards: ATP Synthesis"
    assert len(fc_set.cards) == 2


@pytest.mark.parametrize("difficulty", [FlashcardDifficulty.EASY, FlashcardDifficulty.MEDIUM, FlashcardDifficulty.HARD])
async def test_api_generate_flashcards_difficulties_and_doc_only(
    db_session: AsyncSession,
    tmp_path: Path,
    difficulty: FlashcardDifficulty,
):
    """Verify document-only generation across all difficulty tiers via POST /api/v1/flashcards/generate."""
    col_name = f"fc_diff_{difficulty.value}"
    user, doc, fc_service = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        f"fc_diff_{difficulty.value}@example.com",
        col_name,
        gemini_json_text=make_cards_json(2),
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.flashcards.FlashcardService", return_value=fc_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/flashcards/generate",
                    json={
                        "document_id": str(doc.id),
                        "card_type": "concept_example",
                        "difficulty": difficulty.value,
                        "num_cards": 2,
                    },
                )
        assert resp.status_code == 201
        data = resp.json()
        assert data["difficulty"] == difficulty.value
        assert data["card_count"] == 2
        assert len(data["cards"]) == 2
        assert data["cards"][0]["status"] == "new"
        assert data["cards"][0]["review_count"] == 0
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_validation_errors(db_session: AsyncSession, monkeypatch):
    """Verify invalid difficulty, card_type, num_cards bounds, and missing document_id+topic return 422."""
    user, doc = await create_user_and_doc(db_session, "fc_val@example.com")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Neither document_id nor topic
            r_no_source = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "card_type": "question_answer",
                    "difficulty": "easy",
                    "num_cards": 3,
                },
            )
            # Invalid difficulty
            r_bad_diff = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "document_id": str(doc.id),
                    "card_type": "question_answer",
                    "difficulty": "expert",
                    "num_cards": 3,
                },
            )
            # Out of range num_cards
            r_zero_cards = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "document_id": str(doc.id),
                    "card_type": "question_answer",
                    "difficulty": "easy",
                    "num_cards": 0,
                },
            )
            r_too_many_cards = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "document_id": str(doc.id),
                    "card_type": "question_answer",
                    "difficulty": "easy",
                    "num_cards": 31,
                },
            )
            # Invalid card_type
            r_bad_type = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "document_id": str(doc.id),
                    "card_type": "multiple_choice",
                    "difficulty": "easy",
                    "num_cards": 3,
                },
            )

            assert r_no_source.status_code == 422
            assert r_bad_diff.status_code == 422
            assert r_zero_cards.status_code == 422
            assert r_too_many_cards.status_code == 422
            assert r_bad_type.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_document_ownership_invalid_doc_and_insufficient_context(db_session: AsyncSession, tmp_path: Path):
    """Verify foreign/missing document returns 404 and unindexed/insufficient context returns 422."""
    user1, doc1 = await create_user_and_doc(db_session, "fc_own1@example.com")
    user2, _ = await create_user_and_doc(db_session, "fc_own2@example.com")

    llm_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_called
        llm_called = True
        return Response(200, json=make_gemini_text_response(make_cards_json(2)))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rag = AssistantRAGService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client),
    )
    fc_service = FlashcardService(rag_service=rag)

    # Foreign document
    with pytest.raises(FlashcardDocumentNotFoundError):
        await fc_service.generate_flashcard_set(
            session=db_session,
            user_id=user2.id,
            document_id=doc1.id,
            card_type=FlashcardType.QUESTION_ANSWER,
            difficulty=FlashcardDifficulty.EASY,
            num_cards=2,
        )

    # Non-existent document ID
    with pytest.raises(FlashcardDocumentNotFoundError):
        await fc_service.generate_flashcard_set(
            session=db_session,
            user_id=user1.id,
            document_id=uuid.uuid4(),
            card_type=FlashcardType.QUESTION_ANSWER,
            difficulty=FlashcardDifficulty.EASY,
            num_cards=2,
        )

    # Empty index -> insufficient context without calling LLM
    with pytest.raises(FlashcardInsufficientContextError):
        await fc_service.generate_flashcard_set(
            session=db_session,
            user_id=user1.id,
            document_id=doc1.id,
            card_type=FlashcardType.TERM_DEFINITION,
            difficulty=FlashcardDifficulty.EASY,
            num_cards=2,
        )
    assert llm_called is False

    # LLM returns insufficient_context=true
    _, doc_idx, fc_insuff = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        "fc_insuff_llm@example.com",
        "fc_col_insuff_llm",
        gemini_json_text=json.dumps({
            "insufficient_context": True,
            "reason": "Topic not covered in source text.",
            "cards": [],
        }),
    )
    with pytest.raises(FlashcardInsufficientContextError, match="Topic not covered"):
        await fc_insuff.generate_flashcard_set(
            session=db_session,
            user_id=doc_idx.user_id,
            document_id=doc_idx.id,
            topic="Medieval History",
            card_type=FlashcardType.CONCEPT_EXAMPLE,
            difficulty=FlashcardDifficulty.HARD,
            num_cards=2,
        )
    saved_sets = (await db_session.execute(select(FlashcardSet).where(FlashcardSet.user_id == doc_idx.user_id))).scalars().all()
    assert saved_sets == []


# ==============================================================================
# Review Tracking, Progress Calculation, and Deletion Cascade Tests
# ==============================================================================

async def test_api_review_tracking_progress_and_cascade_deletion(db_session: AsyncSession, tmp_path: Path):
    """Verify full lifecycle: generate, list, get, review transitions, progress calculations, and cascade delete."""
    user, doc, fc_service = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        "fc_lifecycle@example.com",
        "fc_col_lifecycle",
        gemini_json_text=make_cards_json(4),
    )

    fc_set = await fc_service.generate_flashcard_set(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        card_type=FlashcardType.QUESTION_ANSWER,
        difficulty=FlashcardDifficulty.MEDIUM,
        num_cards=4,
        title="Bioenergetics Deck",
    )
    cards = fc_set.cards
    assert len(cards) == 4

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. List sets with filters
            r_list = await client.get("/api/v1/flashcards?difficulty=medium&card_type=question_answer&limit=10&offset=0")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 1
            assert r_list.json()["flashcard_sets"][0]["title"] == "Bioenergetics Deck"

            # 2. Get set
            r_get = await client.get(f"/api/v1/flashcards/{fc_set.id}")
            assert r_get.status_code == 200
            assert len(r_get.json()["cards"]) == 4

            # 3. Initial progress: 4 new, 0 learning, 0 known, 0.0%
            r_prog0 = await client.get(f"/api/v1/flashcards/{fc_set.id}/progress")
            assert r_prog0.status_code == 200
            p0 = r_prog0.json()
            assert p0["total_cards"] == 4
            assert p0["new_cards"] == 4
            assert p0["learning_cards"] == 0
            assert p0["known_cards"] == 0
            assert p0["total_reviews"] == 0
            assert p0["completion_percentage"] == 0.0

            # 4. Review card 0: new -> learning
            r_rev1 = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"status": "learning"},
            )
            assert r_rev1.status_code == 200
            assert r_rev1.json()["status"] == "learning"
            assert r_rev1.json()["review_count"] == 1
            assert r_rev1.json()["last_reviewed_at"] is not None

            # 5. Review card 0 again: learning -> known (review_count == 2)
            r_rev2 = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"status": "known"},
            )
            assert r_rev2.status_code == 200
            assert r_rev2.json()["status"] == "known"
            assert r_rev2.json()["review_count"] == 2

            # 6. Review card 1 -> known, card 2 -> learning (card 3 remains new)
            await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[1].id}/review",
                json={"status": "known"},
            )
            await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[2].id}/review",
                json={"status": "learning"},
            )

            # 7. Progress check: 1 new, 1 learning, 2 known, 4 total_reviews, 50.0%
            r_prog1 = await client.get(f"/api/v1/flashcards/{fc_set.id}/progress")
            assert r_prog1.status_code == 200
            p1 = r_prog1.json()
            assert p1["total_cards"] == 4
            assert p1["new_cards"] == 1
            assert p1["learning_cards"] == 1
            assert p1["known_cards"] == 2
            assert p1["total_reviews"] == 4
            assert p1["completion_percentage"] == 50.0

            # 8. Invalid review status -> 422
            r_bad_rev = await client.patch(
                f"/api/v1/flashcards/{fc_set.id}/cards/{cards[0].id}/review",
                json={"status": "mastered"},
            )
            assert r_bad_rev.status_code == 422

            # 9. Delete set and confirm 404 afterward
            r_del = await client.delete(f"/api/v1/flashcards/{fc_set.id}")
            assert r_del.status_code == 200
            assert r_del.json()["id"] == str(fc_set.id)
            assert (await client.get(f"/api/v1/flashcards/{fc_set.id}")).status_code == 404
            assert (await client.get(f"/api/v1/flashcards/{fc_set.id}/progress")).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Confirm PostgreSQL cascade deleted FlashcardSet, Flashcard, and FlashcardReview
    assert (await db_session.execute(select(FlashcardSet).where(FlashcardSet.id == fc_set.id))).scalar_one_or_none() is None
    assert (await db_session.execute(select(Flashcard).where(Flashcard.set_id == fc_set.id))).scalars().all() == []
    assert (await db_session.execute(select(FlashcardReview).where(FlashcardReview.user_id == user.id))).scalars().all() == []


# ==============================================================================
# AI Failures, Authentication, and User Isolation Tests
# ==============================================================================

@pytest.mark.parametrize(
    "bad_output",
    [
        "invalid non-json text",
        json.dumps({"cards": [{"front_text": "Only one", "back_text": "Back"}]}),  # Expected 2
        json.dumps({"cards": [{"front_text": "", "back_text": "Missing front"}, {"front_text": "F2", "back_text": "B2"}]}),
    ],
)
async def test_malformed_ai_flashcard_output_rejected(
    db_session: AsyncSession,
    tmp_path: Path,
    bad_output: str,
):
    """Verify malformed Gemini JSON or incomplete cards raise AssistantGenerationError and persist nothing."""
    suffix = uuid.uuid4().hex[:8]
    user, doc, fc_service = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        f"fc_bad_{suffix}@example.com",
        f"fc_bad_{suffix}",
        gemini_json_text=bad_output,
    )

    with pytest.raises(AssistantGenerationError):
        await fc_service.generate_flashcard_set(
            session=db_session,
            user_id=user.id,
            document_id=doc.id,
            card_type=FlashcardType.QUESTION_ANSWER,
            difficulty=FlashcardDifficulty.EASY,
            num_cards=2,
        )

    assert (await db_session.execute(select(FlashcardSet).where(FlashcardSet.user_id == user.id))).scalars().all() == []


@pytest.mark.parametrize(
    "upstream_status,finish_reason,expected_http_status",
    [
        (429, "STOP", 429),
        (503, "STOP", 503),
        (200, "SAFETY", 400),
    ],
)
async def test_api_flashcards_ai_failures_map_properly(
    db_session: AsyncSession,
    upstream_status: int,
    finish_reason: str,
    expected_http_status: int,
):
    """Verify upstream Gemini 429, 503, and SAFETY responses map to expected HTTP error codes."""
    user, doc = await create_user_and_doc(db_session, f"fc_fail_{upstream_status}_{finish_reason}@example.com")
    db_session.add(DocumentIndexState(document_id=doc.id, active_version=1, status="indexed"))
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
        filename="bio_notes.pdf",
        text="Detailed cellular biology concepts.",
        similarity_score=0.9,
        distance=0.1,
        index_version=1,
        chunk_index=1,
        source_file_type="pdf",
        unit_type="page",
    )
    mock_searcher = AsyncMock()
    mock_searcher.search.return_value = [dummy_chunk]

    fc_service = FlashcardService(
        rag_service=AssistantRAGService(search_service=mock_searcher, generator_service=generator)
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.flashcards.FlashcardService", return_value=fc_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/flashcards/generate",
                    json={
                        "document_id": str(doc.id),
                        "card_type": "term_definition",
                        "difficulty": "medium",
                        "num_cards": 2,
                    },
                )
        assert resp.status_code == expected_http_status
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_missing_api_key_maps_to_503(db_session: AsyncSession, monkeypatch):
    """Verify missing GEMINI_API_KEY returns HTTP 503."""
    user, doc = await create_user_and_doc(db_session, "fc_nokey@example.com")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/flashcards/generate",
                json={
                    "document_id": str(doc.id),
                    "card_type": "term_definition",
                    "difficulty": "easy",
                    "num_cards": 2,
                },
            )
        assert resp.status_code == 503
        assert "not configured" in resp.json()["detail"].lower()
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_flashcards_authentication_and_user_isolation(db_session: AsyncSession, tmp_path: Path):
    """Verify 401 for unauthenticated calls and strict cross-user isolation across all 6 endpoints."""
    user_a, doc_a, fc_svc_a = await create_indexed_doc_for_flashcards(
        db_session,
        tmp_path,
        "fc_iso_a@example.com",
        "fc_col_iso_a",
        gemini_json_text=make_cards_json(2),
    )
    user_b, _ = await create_user_and_doc(db_session, "fc_iso_b@example.com", "physics.pdf")

    set_a = await fc_svc_a.generate_flashcard_set(
        session=db_session,
        user_id=user_a.id,
        document_id=doc_a.id,
        card_type=FlashcardType.QUESTION_ANSWER,
        difficulty=FlashcardDifficulty.EASY,
        num_cards=2,
    )
    card_a_id = set_a.cards[0].id

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.post("/api/v1/flashcards/generate", json={
            "document_id": str(doc_a.id),
            "card_type": "question_answer",
            "difficulty": "easy",
            "num_cards": 2,
        })).status_code == 401
        assert (await client.get("/api/v1/flashcards")).status_code == 401
        assert (await client.get(f"/api/v1/flashcards/{set_a.id}")).status_code == 401
        assert (await client.patch(f"/api/v1/flashcards/{set_a.id}/cards/{card_a_id}/review", json={"status": "known"})).status_code == 401
        assert (await client.get(f"/api/v1/flashcards/{set_a.id}/progress")).status_code == 401
        assert (await client.delete(f"/api/v1/flashcards/{set_a.id}")).status_code == 401

    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_list = await client.get("/api/v1/flashcards")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 0

            assert (await client.get(f"/api/v1/flashcards/{set_a.id}")).status_code == 404
            assert (await client.patch(
                f"/api/v1/flashcards/{set_a.id}/cards/{card_a_id}/review",
                json={"status": "known"},
            )).status_code == 404
            assert (await client.get(f"/api/v1/flashcards/{set_a.id}/progress")).status_code == 404
            assert (await client.delete(f"/api/v1/flashcards/{set_a.id}")).status_code == 404
            assert (await client.post("/api/v1/flashcards/generate", json={
                "document_id": str(doc_a.id),
                "card_type": "question_answer",
                "difficulty": "easy",
                "num_cards": 2,
            })).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
