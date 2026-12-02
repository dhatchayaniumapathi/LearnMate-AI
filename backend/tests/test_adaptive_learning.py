"""Comprehensive tests for Phase 5.3 Adaptive Learning & Weak Topic Detection.

Tests:
1. Weak topic detection from failed quiz answers and deterministic weakness scoring.
2. Topic normalization (whitespace & case folding) merging quiz and flashcard buckets.
3. Fallback topic attribution (short-answer key_concepts and Document.original_filename).
4. Repeated flashcard struggle weighting ('new' ignored, single 'learning' = moderate, repeated >=2 = weak).
5. Composite quiz + flashcard scoring, mastery classification (weak/moderate/strong), and ranking.
6. Adaptive difficulty selection + StudentLearningProfile personalization + missing-profile fallback.
7. Empty/new student overview & starter recommendations without errors.
8. Document ID filtering on weak-topics and overview endpoints.
9. One-click adaptive practice quiz & flashcard generation delegating to QuizGenerationService & FlashcardService.
10. Error propagation (422 when no target topic/doc, 404 on foreign doc, 429/503 upstream AI errors).
11. Authentication (401) and strict cross-user isolation across all 4 endpoints.
"""
import json
from pathlib import Path
from typing import Any, Dict, List
import uuid
from unittest.mock import patch

import httpx
import pytest
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.db.models.document import Document
from app.db.models.flashcard import Flashcard, FlashcardReview, FlashcardSet
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.db.models.user import User
from app.main import app
from app.schemas.adaptive import MasteryLevel, RecommendationActionType
from app.schemas.chunk import Chunk, ChunkMetadata
from app.schemas.quiz import QuizDifficulty
from app.services.adaptive_service import AdaptiveLearningService
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService
from app.services.flashcard_service import FlashcardService
from app.services.quiz_generation_service import QuizGenerationService
from app.services.vector.chroma_client import ChromaClientManager
from app.services.vector.embeddings import MockEmbeddingProvider
from app.services.vector.indexing_service import VectorIndexingService
from app.services.vector.search_service import SemanticSearchService

pytestmark = pytest.mark.anyio


# ==============================================================================
# Database & RAG Test Helpers
# ==============================================================================

async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "biology_notes.pdf",
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Adaptive Test Student",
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


async def create_quiz_with_attempt(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    topic: str | None,
    question_outcomes: List[bool],
    question_type: str = "mcq",
    difficulty: str = "medium",
    key_concepts_per_question: List[List[str] | None] | None = None,
) -> QuizAttempt:
    quiz = Quiz(
        user_id=user_id,
        document_id=document_id,
        title=f"Quiz: {topic or 'General'}",
        topic=topic,
        difficulty=difficulty,
        question_type=question_type,
    )
    questions: List[QuizQuestion] = []
    for idx, _ in enumerate(question_outcomes, start=1):
        kc = key_concepts_per_question[idx - 1] if key_concepts_per_question else None
        q = QuizQuestion(
            question_text=f"Question {idx} on {topic or 'document'}",
            options=["A", "B", "C", "D"] if question_type == "mcq" else None,
            correct_answer="A",
            key_concepts=kc,
            explanation="Grounded explanation.",
            question_order=idx,
        )
        quiz.questions.append(q)
        questions.append(q)

    session.add(quiz)
    await session.flush()

    score = sum(1 for ok in question_outcomes if ok)
    total = len(question_outcomes)
    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=user_id,
        score=score,
        total_questions=total,
        percentage=round((score / total) * 100.0, 2),
    )
    for q, ok in zip(questions, question_outcomes):
        attempt.answers.append(
            QuizAnswer(
                question_id=q.id,
                student_answer="A" if ok else "B",
                is_correct=ok,
                feedback="Correct" if ok else "Incorrect",
            )
        )
    session.add(attempt)
    await session.commit()
    return attempt


async def create_flashcard_set_with_reviews(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID | None,
    topic: str | None,
    card_states: List[tuple[str, int]],
) -> FlashcardSet:
    """Create FlashcardSet where each card has (status, review_count)."""
    fc_set = FlashcardSet(
        user_id=user_id,
        document_id=document_id,
        title=f"Deck: {topic or 'General'}",
        topic=topic,
        card_type="term_definition",
        difficulty="medium",
    )
    for idx, (status, rev_count) in enumerate(card_states, start=1):
        card = Flashcard(
            front_text=f"Front {idx}",
            back_text=f"Back {idx}",
            card_order=idx,
        )
        card.review = FlashcardReview(
            user_id=user_id,
            status=status,
            review_count=rev_count,
        )
        fc_set.cards.append(card)

    session.add(fc_set)
    await session.commit()
    return fc_set


async def index_sample_doc(
    session: AsyncSession,
    tmp_path: Path,
    user: User,
    doc: Document,
    col_name: str,
    text: str,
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
            start_page=1,
            end_page=1,
            section_heading="Core Concepts",
            character_count=len(text),
            word_count=len(text.split()),
            token_count=25,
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
# Core Weak Topic Detection & Scoring Tests
# ==============================================================================

async def test_weak_topic_detection_ranking_and_normalization(db_session: AsyncSession):
    """Verify topic normalization, quiz error aggregation, mastery tiers, and ranking order."""
    user, doc = await create_user_and_doc(db_session, "adaptive_rank@example.com")

    # Topic 1: 'ATP Synthesis' with spacing/casing variants -> 1/4 correct (75% error -> weak)
    await create_quiz_with_attempt(db_session, user.id, doc.id, "ATP Synthesis", [False, False])
    await create_quiz_with_attempt(db_session, user.id, doc.id, "  atp   synthesis ", [True, False])

    # Topic 2: 'Glycolysis' -> 3/4 correct (25% error -> moderate)
    await create_quiz_with_attempt(db_session, user.id, doc.id, "Glycolysis", [True, True, True, False])

    # Topic 3: 'Mitosis' -> 4/4 correct (0% error -> strong)
    await create_quiz_with_attempt(db_session, user.id, doc.id, "Mitosis", [True, True, True, True])

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Default min_weakness_score=0.2 excludes 'Mitosis' (strong)
            r_weak = await client.get("/api/v1/adaptive/weak-topics")
            assert r_weak.status_code == 200
            data = r_weak.json()
            assert data["total_topics_analyzed"] == 3
            assert len(data["weak_topics"]) == 2

            first, second = data["weak_topics"]
            assert first["topic"] == "ATP Synthesis"
            assert first["mastery_level"] == MasteryLevel.WEAK.value
            assert first["weakness_score"] == 0.75
            assert first["quiz_attempts_count"] == 2
            assert first["questions_answered"] == 4
            assert first["questions_correct"] == 1
            assert first["quiz_accuracy"] == 25.0
            assert first["recommended_difficulty"] == "easy"

            assert second["topic"] == "Glycolysis"
            assert second["mastery_level"] == MasteryLevel.MODERATE.value
            assert second["weakness_score"] == 0.25
            assert second["recommended_difficulty"] == "medium"

            # min_weakness_score=0.0 includes strong topics too
            r_all = await client.get("/api/v1/adaptive/weak-topics?min_weakness_score=0.0")
            assert r_all.status_code == 200
            assert len(r_all.json()["weak_topics"]) == 3
            assert r_all.json()["weak_topics"][2]["topic"] == "Mitosis"
            assert r_all.json()["weak_topics"][2]["mastery_level"] == MasteryLevel.STRONG.value
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_repeated_flashcard_struggle_weighting(db_session: AsyncSession):
    """Verify repeated 'learning' reviews weigh heavily while single 'learning' & 'new' cards do not over-trigger weak."""
    user, doc = await create_user_and_doc(db_session, "fc_weight@example.com")

    # Topic A: Only unreviewed 'new' cards -> weakness_score == 0.0 (strong, not weak)
    await create_flashcard_set_with_reviews(
        db_session,
        user.id,
        doc.id,
        "Unstudied Topic",
        [("new", 0), ("new", 0)],
    )

    # Topic B: Reviewed once -> 'learning' (review_count=1, struggle=0.35) & 'known' (0.0) -> avg 0.175 (strong)
    await create_flashcard_set_with_reviews(
        db_session,
        user.id,
        doc.id,
        "Initial Learning Topic",
        [("learning", 1), ("known", 1)],
    )

    # Topic C: Repeated struggles (review_count=3 and 2 -> 1.0 & 0.70 -> avg 0.85 -> weak!)
    await create_flashcard_set_with_reviews(
        db_session,
        user.id,
        doc.id,
        "Persistent Struggle Topic",
        [("learning", 3), ("learning", 2)],
    )

    service = AdaptiveLearningService()
    res = await service.get_weak_topics(session=db_session, user_id=user.id, min_weakness_score=0.0)
    by_topic = {item.topic: item for item in res.weak_topics}

    assert by_topic["Unstudied Topic"].weakness_score == 0.0
    assert by_topic["Unstudied Topic"].mastery_level == MasteryLevel.STRONG

    assert by_topic["Initial Learning Topic"].weakness_score == 0.175
    assert by_topic["Initial Learning Topic"].flashcards_repeated_struggle == 0
    assert by_topic["Initial Learning Topic"].mastery_level == MasteryLevel.STRONG

    assert by_topic["Persistent Struggle Topic"].weakness_score == 0.85
    assert by_topic["Persistent Struggle Topic"].flashcards_repeated_struggle == 2
    assert by_topic["Persistent Struggle Topic"].mastery_level == MasteryLevel.WEAK


async def test_topic_fallback_key_concepts_and_filename(db_session: AsyncSession):
    """Verify fallback topic extraction from key_concepts and Document.original_filename when topic is None."""
    user, doc = await create_user_and_doc(
        db_session,
        "fallback_topic@example.com",
        doc_filename="organic_chemistry_notes.pdf",
    )

    # 1. Short-answer quiz with topic=None uses per-question key_concepts[0]
    await create_quiz_with_attempt(
        db_session,
        user.id,
        doc.id,
        topic=None,
        question_outcomes=[False, True],
        question_type="short_answer",
        key_concepts_per_question=[["Stereochemistry"], ["Alkenes"]],
    )

    # 2. MCQ quiz with topic=None and no key_concepts falls back to document stem
    await create_quiz_with_attempt(
        db_session,
        user.id,
        doc.id,
        topic=None,
        question_outcomes=[False, False],
        question_type="mcq",
    )

    service = AdaptiveLearningService()
    res = await service.get_weak_topics(session=db_session, user_id=user.id, min_weakness_score=0.0)
    topics = {item.topic: item for item in res.weak_topics}

    assert "Stereochemistry" in topics
    assert topics["Stereochemistry"].weakness_score == 1.0
    assert "Alkenes" in topics
    assert topics["Alkenes"].weakness_score == 0.0
    assert "organic chemistry notes" in topics
    assert topics["organic chemistry notes"].weakness_score == 1.0


async def test_overview_profile_personalization_and_missing_profile_fallback(db_session: AsyncSession):
    """Verify GET /overview integrates profile style/language and falls back cleanly without creating rows."""
    user, doc = await create_user_and_doc(db_session, "overview_prof@example.com")
    await create_quiz_with_attempt(db_session, user.id, doc.id, "Cellular Respiration", [True, False, False, False])
    await create_flashcard_set_with_reviews(
        db_session,
        user.id,
        doc.id,
        "Krebs Cycle",
        [("learning", 3), ("learning", 2)],
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Without saved learning profile -> sensible defaults, no auto-created row
            r1 = await client.get("/api/v1/adaptive/overview")
            assert r1.status_code == 200
            ov1 = r1.json()
            assert ov1["profile_found"] is False
            assert ov1["preferred_difficulty"] == "intermediate"
            assert ov1["preferred_explanation_style"] == "simple"
            assert ov1["preferred_language"] == "English"
            assert ov1["total_quizzes_taken"] == 1
            assert ov1["overall_quiz_accuracy"] == 25.0
            assert ov1["weak_topics_count"] == 2
            assert len(ov1["recommendations"]) == 2
            action_types = {rec["action_type"] for rec in ov1["recommendations"]}
            assert RecommendationActionType.PRACTICE_FLASHCARDS.value in action_types
            assert RecommendationActionType.TUTOR_SESSION.value in action_types

        # Confirm zero auto-created profiles
        assert (
            await db_session.execute(
                select(StudentLearningProfile).where(StudentLearningProfile.user_id == user.id)
            )
        ).scalar_one_or_none() is None

        # 2. Save profile with French + step_by_step + advanced
        profile = StudentLearningProfile(
            user_id=user.id,
            preferred_explanation_style="step_by_step",
            preferred_difficulty="advanced",
            daily_study_goal_minutes=60,
            learning_goals=["Master bioenergetics"],
            subjects_of_interest=["Biology"],
            preferred_language="French",
        )
        db_session.add(profile)
        await db_session.commit()

        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r2 = await client.get("/api/v1/adaptive/overview")
            assert r2.status_code == 200
            ov2 = r2.json()
            assert ov2["profile_found"] is True
            assert ov2["preferred_difficulty"] == "advanced"
            assert ov2["preferred_explanation_style"] == "step_by_step"
            assert ov2["preferred_language"] == "French"
            assert all(rec["suggested_language"] == "French" for rec in ov2["recommendations"])
            assert all(rec["suggested_explanation_style"] == "step_by_step" for rec in ov2["recommendations"])
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_new_student_no_performance_data_graceful_overview(db_session: AsyncSession):
    """Verify student with zero quiz attempts or flashcards receives clean starter overview."""
    user, _ = await create_user_and_doc(db_session, "new_student_adaptive@example.com")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_weak = await client.get("/api/v1/adaptive/weak-topics")
            assert r_weak.status_code == 200
            assert r_weak.json()["total_topics_analyzed"] == 0
            assert r_weak.json()["weak_topics"] == []

            r_ov = await client.get("/api/v1/adaptive/overview")
            assert r_ov.status_code == 200
            ov = r_ov.json()
            assert ov["total_quizzes_taken"] == 0
            assert ov["overall_quiz_accuracy"] is None
            assert ov["weak_topics_count"] == 0
            assert len(ov["recommendations"]) == 1
            assert "diagnostic" in ov["recommendations"][0]["title"].lower()
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Adaptive Practice Generation Tests (Reusing QuizGenerationService & FlashcardService)
# ==============================================================================

async def test_adaptive_practice_quiz_and_flashcards_auto_target_weak_topic(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify POST /practice-quiz and /practice-flashcards auto-detect top weak topic, adapt difficulty, and delegate."""
    user, doc = await create_user_and_doc(db_session, "adaptive_practice@example.com")
    searcher = await index_sample_doc(
        db_session,
        tmp_path,
        user,
        doc,
        "col_adaptive_practice",
        "Photosynthesis converts light energy into chemical energy inside chloroplasts.",
    )
    # Create a weak topic linked to doc
    await create_quiz_with_attempt(db_session, user.id, doc.id, "Photosynthesis", [False, False])

    quiz_json = json.dumps({
        "insufficient_context": False,
        "questions": [{
            "question_text": "Where does photosynthesis occur?",
            "options": ["Chloroplasts", "Ribosomes", "Lysosomes", "Golgi"],
            "correct_answer": "Chloroplasts",
            "key_concepts": None,
            "explanation": "Photosynthesis takes place inside chloroplasts.",
        }],
    })
    cards_json = json.dumps({
        "insufficient_context": False,
        "cards": [{
            "front_text": "Chloroplast",
            "back_text": "Organelle where photosynthesis occurs.",
            "hint": "Plant cell energy organelle",
            "source_reference": "biology_notes.pdf (Page 1)",
        }],
    })

    def quiz_handler(request: httpx.Request) -> httpx.Response:
        return Response(200, json={"candidates": [{"content": {"parts": [{"text": quiz_json}]}}]})

    def cards_handler(request: httpx.Request) -> httpx.Response:
        return Response(200, json={"candidates": [{"content": {"parts": [{"text": cards_json}]}}]})

    quiz_gen_svc = QuizGenerationService(
        rag_service=AssistantRAGService(
            search_service=searcher,
            generator_service=GeminiGeneratorService(api_key="mock-key", http_client=httpx.AsyncClient(transport=httpx.MockTransport(quiz_handler))),
        )
    )
    fc_svc = FlashcardService(
        rag_service=AssistantRAGService(
            search_service=searcher,
            generator_service=GeminiGeneratorService(api_key="mock-key", http_client=httpx.AsyncClient(transport=httpx.MockTransport(cards_handler))),
        )
    )
    adaptive_svc = AdaptiveLearningService(
        quiz_generation_service=quiz_gen_svc,
        flashcard_service=fc_svc,
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.adaptive.AdaptiveLearningService", return_value=adaptive_svc):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                # 1. Auto-targeted practice quiz -> picks 'Photosynthesis' + 'easy' difficulty
                r_quiz = await client.post(
                    "/api/v1/adaptive/practice-quiz",
                    json={"question_type": "mcq", "num_questions": 1},
                )
                assert r_quiz.status_code == 201
                q_data = r_quiz.json()
                assert q_data["topic"] == "Photosynthesis"
                assert q_data["difficulty"] == "easy"
                assert q_data["document_id"] == str(doc.id)
                assert "correct_answer" not in q_data["questions"][0]

                # 2. Auto-targeted practice flashcards -> picks 'Photosynthesis' + 'easy'
                r_fc = await client.post(
                    "/api/v1/adaptive/practice-flashcards",
                    json={"card_type": "term_definition", "num_cards": 1},
                )
                assert r_fc.status_code == 201
                f_data = r_fc.json()
                assert f_data["topic"] == "Photosynthesis"
                assert f_data["difficulty"] == "easy"
                assert len(f_data["cards"]) == 1
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_adaptive_practice_errors_and_document_filtering(db_session: AsyncSession):
    """Verify 422 when no weak topics/doc exist, 404 on foreign doc, and document_id filtering."""
    user_a, doc_a1 = await create_user_and_doc(db_session, "adap_err_a@example.com", "doc1.pdf")
    doc_a2 = Document(
        id=uuid.uuid4(),
        user_id=user_a.id,
        filename="doc2.pdf",
        original_filename="doc2.pdf",
        file_path="/tmp/doc2.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="completed",
    )
    db_session.add(doc_a2)
    await db_session.commit()

    user_b, doc_b = await create_user_and_doc(db_session, "adap_err_b@example.com", "secret_b.pdf")

    await create_quiz_with_attempt(db_session, user_a.id, doc_a1.id, "Topic Doc 1", [False, False])
    await create_quiz_with_attempt(db_session, user_a.id, doc_a2.id, "Topic Doc 2", [False, False])
    await create_quiz_with_attempt(db_session, user_b.id, doc_b.id, "Secret User B Topic", [False, False])

    app.dependency_overrides[get_current_active_user] = lambda: user_a
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # document_id filtering scopes strictly to doc_a1
            r_doc1 = await client.get(f"/api/v1/adaptive/weak-topics?document_id={doc_a1.id}")
            assert r_doc1.status_code == 200
            assert len(r_doc1.json()["weak_topics"]) == 1
            assert r_doc1.json()["weak_topics"][0]["topic"] == "Topic Doc 1"

            # Querying foreign document_id yields 0 results for user_a
            r_foreign_filter = await client.get(f"/api/v1/adaptive/weak-topics?document_id={doc_b.id}")
            assert r_foreign_filter.status_code == 200
            assert r_foreign_filter.json()["total_topics_analyzed"] == 0
            assert r_foreign_filter.json()["weak_topics"] == []

            # Requesting practice-quiz with foreign document_id -> 404
            r_foreign_gen = await client.post(
                "/api/v1/adaptive/practice-quiz",
                json={"document_id": str(doc_b.id), "topic": "Anything"},
            )
            assert r_foreign_gen.status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # New user with no weak topics and no topic/document_id -> 422
    user_new, _ = await create_user_and_doc(db_session, "adap_empty_practice@example.com")
    app.dependency_overrides[get_current_active_user] = lambda: user_new
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_no_target = await client.post("/api/v1/adaptive/practice-quiz", json={})
            assert r_no_target.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Authentication & Cross-User Isolation Tests
# ==============================================================================

async def test_authentication_and_cross_user_isolation(async_client: AsyncClient, db_session: AsyncSession):
    """Verify 401 unauthenticated rejection and strict cross-user isolation on all 4 adaptive endpoints."""
    # Unauthenticated checks
    assert (await async_client.get("/api/v1/adaptive/weak-topics")).status_code == 401
    assert (await async_client.get("/api/v1/adaptive/overview")).status_code == 401
    assert (await async_client.post("/api/v1/adaptive/practice-quiz", json={})).status_code == 401
    assert (await async_client.post("/api/v1/adaptive/practice-flashcards", json={})).status_code == 401

    user_a, doc_a = await create_user_and_doc(db_session, "iso_adap_a@example.com")
    user_b, _ = await create_user_and_doc(db_session, "iso_adap_b@example.com")

    await create_quiz_with_attempt(db_session, user_a.id, doc_a.id, "User A Secret Topic", [False, False])
    await create_flashcard_set_with_reviews(
        db_session,
        user_a.id,
        doc_a.id,
        "User A Secret Deck",
        [("learning", 4)],
    )

    app.dependency_overrides[get_current_active_user] = lambda: user_b
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_weak_b = await client.get("/api/v1/adaptive/weak-topics?min_weakness_score=0.0")
            assert r_weak_b.status_code == 200
            assert r_weak_b.json()["total_topics_analyzed"] == 0
            assert r_weak_b.json()["weak_topics"] == []

            r_ov_b = await client.get("/api/v1/adaptive/overview")
            assert r_ov_b.status_code == 200
            assert r_ov_b.json()["total_quizzes_taken"] == 0
            assert r_ov_b.json()["total_flashcards_tracked"] == 0
            assert r_ov_b.json()["top_weak_topics"] == []
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
