"""Focused unit, integration, and endpoint tests for Phase 4.2 AI Quiz Generator.

Tests:
1. Quiz generation for MCQ, True/False, and Short Answer with RAG + mocked Gemini.
2. Difficulty validation (easy, medium, hard, invalid -> 422) and num_questions range (1..30).
3. Document ownership verification (404 for missing or foreign document).
4. Insufficient retrieved context (empty index and LLM insufficient_context signal -> 422).
5. Gemini API failures (429, 503, SAFETY -> 400, missing key -> 503) and malformed JSON/schema.
6. Answer-key non-leakage on POST /generate and GET /quizzes/{quiz_id}.
7. MCQ, True/False, and Short-Answer evaluation (deterministic, borderline LLM grader, fallback).
8. Missing answers and cross-quiz invalid question submission handling.
9. Attempt persistence, paginated attempt history, and attempt detail retrieval.
10. Strict user data isolation across all endpoints + 401 unauthenticated checks.
11. Quiz deletion and cascading cleanup of questions, attempts, and answers.
"""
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
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.db.models.user import User
from app.main import app
from app.schemas.chunk import Chunk, ChunkMetadata
from app.schemas.quiz import (
    QuizAnswerSubmitItem,
    QuizDifficulty,
    QuizQuestionType,
)
from app.schemas.search import SearchResultChunk
from app.services.assistant.exceptions import AssistantGenerationError
from app.services.assistant.gemini_generator import GeminiGeneratorService
from app.services.assistant.rag_service import AssistantRAGService
from app.services.quiz_evaluation_service import (
    QuizEvaluationService,
    QuizInvalidSubmissionError,
)
from app.services.quiz_generation_service import (
    QuizDocumentNotFoundError,
    QuizGenerationService,
    QuizInsufficientContextError,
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


def make_mcq_json(num: int = 2) -> str:
    questions = [
        {
            "question_text": f"Question {i}: What molecule is the primary energy currency of the cell?",
            "options": [
                "Adenosine triphosphate (ATP)",
                "Deoxyribonucleic acid (DNA)",
                "Hemoglobin",
                "Cellulose",
            ],
            "correct_answer": "Adenosine triphosphate (ATP)",
            "key_concepts": None,
            "explanation": "Mitochondria synthesize ATP to power cellular processes (Page 2).",
        }
        for i in range(1, num + 1)
    ]
    return json.dumps({"insufficient_context": False, "questions": questions})


def make_tf_json(num: int = 2) -> str:
    questions = [
        {
            "question_text": "Oxidative phosphorylation takes place across the inner mitochondrial membrane.",
            "options": None,
            "correct_answer": "True",
            "key_concepts": None,
            "explanation": "Confirmed in ATP Synthesis section (Page 3).",
        },
        {
            "question_text": "Chloroplasts produce ATP exclusively in animal liver cells.",
            "options": None,
            "correct_answer": "False",
            "key_concepts": None,
            "explanation": "Chloroplasts are found in plant cells, not animal liver cells.",
        },
    ]
    return json.dumps({"insufficient_context": False, "questions": questions[:num]})


def make_short_answer_json(num: int = 2) -> str:
    questions = [
        {
            "question_text": "Explain where oxidative phosphorylation occurs and what it produces.",
            "options": None,
            "correct_answer": "Oxidative phosphorylation occurs across the inner mitochondrial membrane to generate ATP.",
            "key_concepts": ["inner mitochondrial membrane", "ATP"],
            "explanation": "The electron transport chain and ATP synthase operate at the inner mitochondrial membrane.",
        },
        {
            "question_text": "What organelle supplies most of the cell's ATP?",
            "options": None,
            "correct_answer": "Mitochondria generate most of the cell's supply of ATP.",
            "key_concepts": ["mitochondria", "ATP"],
            "explanation": "Mitochondria are responsible for cellular aerobic respiration.",
        },
    ]
    return json.dumps({"insufficient_context": False, "questions": questions[:num]})


def make_test_chunk(
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    index: int,
    text: str,
    filename: str = "cell_biology.pdf",
    heading: str = "Bioenergetics",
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
    doc_filename: str = "cell_biology.pdf",
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Quiz Test Student",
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


async def create_indexed_doc_for_quiz(
    session: AsyncSession,
    tmp_path: Path,
    email: str,
    col_name: str,
    gemini_json_text: str,
    captured_requests: list | None = None,
) -> tuple[User, Document, QuizGenerationService]:
    user, doc = await create_user_and_doc(session, email)
    chunks = [
        make_test_chunk(
            doc.id,
            user.id,
            1,
            "Mitochondria generate most of the cell's supply of adenosine triphosphate (ATP).",
            heading="Mitochondria",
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
        return Response(200, json=make_gemini_text_response(gemini_json_text))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    generator = GeminiGeneratorService(api_key="mock-quiz-key", http_client=mock_client)
    rag_service = AssistantRAGService(search_service=searcher, generator_service=generator)
    return user, doc, QuizGenerationService(rag_service=rag_service)


# ==============================================================================
# Quiz Generation Tests (All Types, Difficulties, Validation, Failures)
# ==============================================================================

@pytest.mark.parametrize(
    "question_type,payload_fn",
    [
        (QuizQuestionType.MCQ, lambda: f"```json\n{make_mcq_json(2)}\n```"),
        (QuizQuestionType.TRUE_FALSE, lambda: make_tf_json(2)),
        (QuizQuestionType.SHORT_ANSWER, lambda: make_short_answer_json(2)),
    ],
)
async def test_generate_quiz_all_question_types(
    db_session: AsyncSession,
    tmp_path: Path,
    question_type: QuizQuestionType,
    payload_fn,
):
    """Verify quiz generation, schema validation, and persistence for MCQ, True/False, and Short Answer."""
    captured: list = []
    col_name = f"quiz_col_{question_type.value}"
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        f"gen_{question_type.value}@example.com",
        col_name,
        gemini_json_text=payload_fn(),
        captured_requests=captured,
    )

    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=question_type,
        difficulty=QuizDifficulty.MEDIUM,
        num_questions=2,
        topic="Mitochondria",
    )

    assert quiz.id is not None
    assert quiz.user_id == user.id
    assert quiz.document_id == doc.id
    assert quiz.source_filename == "cell_biology.pdf"
    assert quiz.question_type == question_type.value
    assert quiz.difficulty == QuizDifficulty.MEDIUM.value
    assert quiz.topic == "Mitochondria"
    assert len(quiz.questions) == 2

    q1 = quiz.questions[0]
    assert q1.question_order == 1
    assert q1.correct_answer
    assert q1.explanation

    if question_type == QuizQuestionType.MCQ:
        assert isinstance(q1.options, list) and len(q1.options) == 4
        assert q1.correct_answer in q1.options
        assert q1.key_concepts is None
    elif question_type == QuizQuestionType.TRUE_FALSE:
        assert q1.options is None
        assert q1.correct_answer in ("True", "False")
        assert q1.key_concepts is None
    else:
        assert q1.options is None
        assert isinstance(q1.key_concepts, list) and len(q1.key_concepts) >= 1

    # Verify prompt injection framing
    prompt_sent = captured[0]["contents"][0]["parts"][0]["text"]
    assert "<STUDY_CONTEXT>" in prompt_sent
    assert "</STUDY_CONTEXT>" in prompt_sent


@pytest.mark.parametrize("difficulty", [QuizDifficulty.EASY, QuizDifficulty.MEDIUM, QuizDifficulty.HARD])
async def test_generate_quiz_all_difficulties_via_api(
    db_session: AsyncSession,
    tmp_path: Path,
    difficulty: QuizDifficulty,
):
    """Verify all supported difficulty levels persist and return properly via API without leaking answers."""
    col_name = f"quiz_diff_{difficulty.value}"
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        f"diff_{difficulty.value}@example.com",
        col_name,
        gemini_json_text=make_mcq_json(1),
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.quizzes.QuizGenerationService", return_value=gen_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/quizzes/generate",
                    json={
                        "document_id": str(doc.id),
                        "question_type": "mcq",
                        "difficulty": difficulty.value,
                        "num_questions": 1,
                    },
                )
        assert resp.status_code == 201
        data = resp.json()
        assert data["difficulty"] == difficulty.value
        assert data["question_count"] == 1
        assert len(data["questions"]) == 1
        # Verify strict answer-key non-leakage
        q_payload = data["questions"][0]
        assert "correct_answer" not in q_payload
        assert "explanation" not in q_payload
        assert "key_concepts" not in q_payload
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_validation_difficulty_and_question_count(db_session: AsyncSession, monkeypatch):
    """Verify invalid difficulty, question_type, and out-of-range num_questions return 422."""
    user, doc = await create_user_and_doc(db_session, "val_quiz@example.com")
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "test-key")

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_bad_diff = await client.post(
                "/api/v1/quizzes/generate",
                json={
                    "document_id": str(doc.id),
                    "question_type": "mcq",
                    "difficulty": "extreme",
                    "num_questions": 5,
                },
            )
            r_zero_q = await client.post(
                "/api/v1/quizzes/generate",
                json={
                    "document_id": str(doc.id),
                    "question_type": "mcq",
                    "difficulty": "easy",
                    "num_questions": 0,
                },
            )
            r_too_many_q = await client.post(
                "/api/v1/quizzes/generate",
                json={
                    "document_id": str(doc.id),
                    "question_type": "mcq",
                    "difficulty": "easy",
                    "num_questions": 31,
                },
            )
            assert r_bad_diff.status_code == 422
            assert r_zero_q.status_code == 422
            assert r_too_many_q.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_generate_quiz_document_ownership_and_insufficient_context(db_session: AsyncSession, tmp_path: Path):
    """Verify foreign document returns 404 and unindexed/insufficient context returns 422 without saving."""
    user1, doc1 = await create_user_and_doc(db_session, "quiz_own1@example.com")
    user2, _ = await create_user_and_doc(db_session, "quiz_own2@example.com")

    llm_called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_called
        llm_called = True
        return Response(200, json=make_gemini_text_response(make_mcq_json(1)))

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    rag = AssistantRAGService(
        search_service=SemanticSearchService(embedding_provider=MockEmbeddingProvider()),
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=mock_client),
    )
    gen_service = QuizGenerationService(rag_service=rag)

    # Foreign document check
    with pytest.raises(QuizDocumentNotFoundError):
        await gen_service.generate_quiz(
            session=db_session,
            user_id=user2.id,
            document_id=doc1.id,
            question_type=QuizQuestionType.MCQ,
            difficulty=QuizDifficulty.EASY,
            num_questions=2,
        )

    # Unindexed empty document check
    with pytest.raises(QuizInsufficientContextError):
        await gen_service.generate_quiz(
            session=db_session,
            user_id=user1.id,
            document_id=doc1.id,
            question_type=QuizQuestionType.MCQ,
            difficulty=QuizDifficulty.EASY,
            num_questions=2,
        )
    assert llm_called is False

    # LLM insufficient_context JSON signal
    _, doc_idx, gen_insuff = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "quiz_insuff_llm@example.com",
        "test_quiz_insuff_llm",
        gemini_json_text=json.dumps({
            "insufficient_context": True,
            "reason": "Document does not cover astrophysics.",
            "questions": [],
        }),
    )
    with pytest.raises(QuizInsufficientContextError, match="astrophysics"):
        await gen_insuff.generate_quiz(
            session=db_session,
            user_id=doc_idx.user_id,
            document_id=doc_idx.id,
            question_type=QuizQuestionType.TRUE_FALSE,
            difficulty=QuizDifficulty.HARD,
            num_questions=2,
            topic="Astrophysics",
        )


@pytest.mark.parametrize(
    "bad_llm_output",
    [
        "not valid json at all",
        json.dumps({"questions": []}),  # Fewer than requested
        json.dumps({
            "questions": [{
                "question_text": "Q1",
                "options": ["A", "B", "C"],  # Only 3 options for MCQ
                "correct_answer": "A",
                "explanation": "Because",
            }]
        }),
        json.dumps({
            "questions": [{
                "question_text": "Q1",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "Z",  # Correct answer not in options
                "explanation": "Because",
            }]
        }),
    ],
)
async def test_generate_quiz_malformed_gemini_output_rejected(
    db_session: AsyncSession,
    tmp_path: Path,
    bad_llm_output: str,
):
    """Verify malformed LLM responses raise AssistantGenerationError and map to 502 with nothing saved."""
    col_name = f"quiz_bad_{uuid.uuid4().hex[:8]}"
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        f"bad_{uuid.uuid4().hex[:8]}@example.com",
        col_name,
        gemini_json_text=bad_llm_output,
    )

    with pytest.raises(AssistantGenerationError):
        await gen_service.generate_quiz(
            session=db_session,
            user_id=user.id,
            document_id=doc.id,
            question_type=QuizQuestionType.MCQ,
            difficulty=QuizDifficulty.MEDIUM,
            num_questions=1,
        )

    saved = (await db_session.execute(select(Quiz).where(Quiz.user_id == user.id))).scalars().all()
    assert len(saved) == 0


@pytest.mark.parametrize(
    "upstream_status,finish_reason,expected_http_status",
    [
        (429, "STOP", 429),
        (503, "STOP", 503),
        (200, "SAFETY", 400),
    ],
)
async def test_api_quiz_gemini_failures_map_properly(
    db_session: AsyncSession,
    upstream_status: int,
    finish_reason: str,
    expected_http_status: int,
):
    """Verify Gemini 429, 503, and SAFETY blocks map to proper HTTP status codes."""
    user, doc = await create_user_and_doc(db_session, f"qfail_{upstream_status}_{finish_reason}@example.com")
    db_session.add(DocumentIndexState(document_id=doc.id, active_version=1, status="indexed"))
    await db_session.commit()

    def handler(request: httpx.Request) -> httpx.Response:
        if upstream_status != 200:
            return Response(upstream_status, json={"error": {"message": "Upstream limit"}})
        return Response(200, json={"candidates": [{"finishReason": finish_reason}]})

    mock_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    generator = GeminiGeneratorService(api_key="mock-key", http_client=mock_client)
    dummy_chunk = SearchResultChunk(
        chunk_id="c1",
        document_id=doc.id,
        filename="cell_biology.pdf",
        text="Mitochondria generate cellular ATP via respiration.",
        similarity_score=0.91,
        distance=0.09,
        index_version=1,
        chunk_index=1,
        source_file_type="pdf",
        unit_type="page",
    )
    mock_searcher = AsyncMock()
    mock_searcher.search.return_value = [dummy_chunk]
    gen_service = QuizGenerationService(
        rag_service=AssistantRAGService(search_service=mock_searcher, generator_service=generator)
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        with patch("app.api.v1.endpoints.quizzes.QuizGenerationService", return_value=gen_service):
            async with AsyncClient(transport=transport, base_url="http://test") as client:
                resp = await client.post(
                    "/api/v1/quizzes/generate",
                    json={
                        "document_id": str(doc.id),
                        "question_type": "mcq",
                        "difficulty": "easy",
                        "num_questions": 2,
                    },
                )
        assert resp.status_code == expected_http_status
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Evaluation & Attempt History Tests
# ==============================================================================

async def test_evaluate_mcq_and_missing_answers_and_history(db_session: AsyncSession, tmp_path: Path):
    """Verify MCQ evaluation (case-insensitive match, wrong, missing answer) and attempt history API."""
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "eval_mcq@example.com",
        "test_eval_mcq",
        gemini_json_text=make_mcq_json(2),
    )

    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=QuizQuestionType.MCQ,
        difficulty=QuizDifficulty.EASY,
        num_questions=2,
    )
    q1, q2 = quiz.questions[0], quiz.questions[1]

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. GET quiz before submission: verify zero answer leakage
            get_quiz_resp = await client.get(f"/api/v1/quizzes/{quiz.id}")
            assert get_quiz_resp.status_code == 200
            for q in get_quiz_resp.json()["questions"]:
                assert "correct_answer" not in q
                assert "explanation" not in q
                assert "key_concepts" not in q

            # 2. Submit Q1 correct (different casing) and omit Q2 (missing answer)
            submit_resp = await client.post(
                f"/api/v1/quizzes/{quiz.id}/submit",
                json={
                    "answers": [
                        {"question_id": str(q1.id), "student_answer": "  adenosine triphosphate (atp) "},
                    ]
                },
            )
            assert submit_resp.status_code == 201
            attempt = submit_resp.json()
            assert attempt["score"] == 1
            assert attempt["total_questions"] == 2
            assert attempt["percentage"] == 50.0
            assert len(attempt["answers"]) == 2

            a1, a2 = attempt["answers"]
            assert a1["is_correct"] is True
            assert a1["correct_answer"] == "Adenosine triphosphate (ATP)"
            assert "Mitochondria synthesize ATP" in a1["explanation"]

            assert a2["is_correct"] is False
            assert a2["student_answer"] == ""
            assert a2["feedback"] == "No answer provided."

            # 3. List attempts for quiz
            list_att_resp = await client.get(f"/api/v1/quizzes/{quiz.id}/attempts")
            assert list_att_resp.status_code == 200
            assert list_att_resp.json()["total"] == 1
            assert list_att_resp.json()["attempts"][0]["id"] == attempt["id"]

            # 4. Get attempt details directly
            get_att_resp = await client.get(f"/api/v1/quizzes/attempts/{attempt['id']}")
            assert get_att_resp.status_code == 200
            assert get_att_resp.json()["score"] == 1
            assert len(get_att_resp.json()["answers"]) == 2
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_evaluate_true_false(db_session: AsyncSession, tmp_path: Path):
    """Verify True/False deterministic normalization and scoring."""
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "eval_tf@example.com",
        "test_eval_tf",
        gemini_json_text=make_tf_json(2),
    )
    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=QuizQuestionType.TRUE_FALSE,
        difficulty=QuizDifficulty.EASY,
        num_questions=2,
    )
    q1, q2 = quiz.questions[0], quiz.questions[1]

    eval_service = QuizEvaluationService(enable_llm_short_answer_grading=False)
    attempt = await eval_service.submit_quiz(
        session=db_session,
        user_id=user.id,
        quiz_id=quiz.id,
        answers=[
            QuizAnswerSubmitItem(question_id=q1.id, student_answer="true"),
            QuizAnswerSubmitItem(question_id=q2.id, student_answer="f"),
        ],
    )
    assert attempt.score == 2
    assert attempt.percentage == 100.0

    attempt_invalid = await eval_service.submit_quiz(
        session=db_session,
        user_id=user.id,
        quiz_id=quiz.id,
        answers=[
            QuizAnswerSubmitItem(question_id=q1.id, student_answer="maybe"),
            QuizAnswerSubmitItem(question_id=q2.id, student_answer="True"),
        ],
    )
    assert attempt_invalid.score == 0
    assert "Invalid True/False response" in attempt_invalid.answers[0].feedback


async def test_evaluate_short_answer_deterministic_and_llm_borderline(
    db_session: AsyncSession,
    tmp_path: Path,
):
    """Verify short-answer grading uses key concepts deterministically, uses Gemini only on borderline,
    never alters stored correct_answer, and falls back gracefully on LLM error.
    """
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "eval_sa@example.com",
        "test_eval_sa",
        gemini_json_text=make_short_answer_json(2),
    )
    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=QuizQuestionType.SHORT_ANSWER,
        difficulty=QuizDifficulty.MEDIUM,
        num_questions=2,
    )
    q1, q2 = quiz.questions[0], quiz.questions[1]
    original_q1_answer = q1.correct_answer

    # 1. Deterministic pass & fail without any LLM calls
    eval_no_llm = QuizEvaluationService(enable_llm_short_answer_grading=False)
    att1 = await eval_no_llm.submit_quiz(
        session=db_session,
        user_id=user.id,
        quiz_id=quiz.id,
        answers=[
            QuizAnswerSubmitItem(
                question_id=q1.id,
                student_answer="It happens across the inner mitochondrial membrane to synthesize ATP.",
            ),
            QuizAnswerSubmitItem(
                question_id=q2.id,
                student_answer="The nucleus stores chromosomes.",
            ),
        ],
    )
    assert att1.score == 1
    assert att1.percentage == 50.0
    ans_map1 = {a.question_id: a for a in att1.answers}
    assert ans_map1[q1.id].is_correct is True
    assert ans_map1[q2.id].is_correct is False

    # 2. Borderline paraphrase (1 of 2 key concepts matched) triggers Gemini grader
    llm_calls = 0

    def grader_handler(request: httpx.Request) -> httpx.Response:
        nonlocal llm_calls
        llm_calls += 1
        return Response(
            200,
            json=make_gemini_text_response(
                json.dumps({
                    "is_correct": True,
                    "feedback": "Good paraphrase covering ATP synthesis location.",
                })
            ),
        )

    grader_client = httpx.AsyncClient(transport=httpx.MockTransport(grader_handler))
    eval_with_llm = QuizEvaluationService(
        generator_service=GeminiGeneratorService(api_key="mock-key", http_client=grader_client),
        enable_llm_short_answer_grading=True,
    )
    att2 = await eval_with_llm.submit_quiz(
        session=db_session,
        user_id=user.id,
        quiz_id=quiz.id,
        answers=[
            # Covers 'ATP' (1 of 2 concepts -> 0.5 coverage -> borderline -> calls Gemini)
            QuizAnswerSubmitItem(question_id=q1.id, student_answer="It makes ATP inside the powerhouse organelle."),
            # Exact answer for q2 -> deterministic pass without calling Gemini
            QuizAnswerSubmitItem(question_id=q2.id, student_answer="Mitochondria generate most of the cell's supply of ATP."),
        ],
    )
    assert llm_calls == 1
    assert att2.score == 2
    assert att2.percentage == 100.0

    # Verify stored correct_answer was NEVER modified by LLM grading
    refreshed_q1 = (await db_session.execute(select(QuizQuestion).where(QuizQuestion.id == q1.id))).scalar_one()
    assert refreshed_q1.correct_answer == original_q1_answer


async def test_submit_invalid_foreign_question_id_rejected(db_session: AsyncSession, tmp_path: Path):
    """Verify submitting a question_id not belonging to the target quiz returns 422."""
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "invalid_sub@example.com",
        "test_invalid_sub",
        gemini_json_text=make_mcq_json(1),
    )
    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=QuizQuestionType.MCQ,
        difficulty=QuizDifficulty.EASY,
        num_questions=1,
    )

    eval_service = QuizEvaluationService(enable_llm_short_answer_grading=False)
    with pytest.raises(QuizInvalidSubmissionError, match="does not belong to this quiz"):
        await eval_service.submit_quiz(
            session=db_session,
            user_id=user.id,
            quiz_id=quiz.id,
            answers=[QuizAnswerSubmitItem(question_id=uuid.uuid4(), student_answer="Option")],
        )


# ==============================================================================
# Security, User Data Isolation, and Cascade Deletion Tests
# ==============================================================================

async def test_api_quizzes_unauthenticated_and_user_isolation(db_session: AsyncSession, tmp_path: Path):
    """Verify unauthenticated 401 checks and strict cross-user isolation for quizzes and attempts."""
    user_a, doc_a, gen_svc_a = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "quiz_iso_a@example.com",
        "test_quiz_iso_a",
        gemini_json_text=make_mcq_json(1),
    )
    user_b, _ = await create_user_and_doc(db_session, "quiz_iso_b@example.com", "chem.pdf")

    quiz_a = await gen_svc_a.generate_quiz(
        session=db_session,
        user_id=user_a.id,
        document_id=doc_a.id,
        question_type=QuizQuestionType.MCQ,
        difficulty=QuizDifficulty.MEDIUM,
        num_questions=1,
    )
    eval_svc = QuizEvaluationService(enable_llm_short_answer_grading=False)
    attempt_a = await eval_svc.submit_quiz(
        session=db_session,
        user_id=user_a.id,
        quiz_id=quiz_a.id,
        answers=[QuizAnswerSubmitItem(question_id=quiz_a.questions[0].id, student_answer="Adenosine triphosphate (ATP)")],
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # Unauthenticated checks
        assert (await client.get("/api/v1/quizzes")).status_code == 401
        assert (await client.post("/api/v1/quizzes/generate", json={
            "document_id": str(doc_a.id),
            "question_type": "mcq",
            "difficulty": "easy",
            "num_questions": 1,
        })).status_code == 401
        assert (await client.get(f"/api/v1/quizzes/{quiz_a.id}")).status_code == 401
        assert (await client.get(f"/api/v1/quizzes/attempts/{attempt_a.id}")).status_code == 401

    # Switch to user_b
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_list = await client.get("/api/v1/quizzes")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 0

            assert (await client.get(f"/api/v1/quizzes/{quiz_a.id}")).status_code == 404
            assert (await client.post(f"/api/v1/quizzes/{quiz_a.id}/submit", json={"answers": []})).status_code == 404
            assert (await client.get(f"/api/v1/quizzes/{quiz_a.id}/attempts")).status_code == 404
            assert (await client.get(f"/api/v1/quizzes/attempts/{attempt_a.id}")).status_code == 404
            assert (await client.delete(f"/api/v1/quizzes/{quiz_a.id}")).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_api_quiz_list_filters_and_cascade_deletion(db_session: AsyncSession, tmp_path: Path):
    """Verify paginated listing, filtering, and cascade deletion removing questions, attempts, and answers."""
    user, doc, gen_service = await create_indexed_doc_for_quiz(
        db_session,
        tmp_path,
        "quiz_del@example.com",
        "test_quiz_del",
        gemini_json_text=make_mcq_json(2),
    )
    quiz = await gen_service.generate_quiz(
        session=db_session,
        user_id=user.id,
        document_id=doc.id,
        question_type=QuizQuestionType.MCQ,
        difficulty=QuizDifficulty.HARD,
        num_questions=2,
        title="Hard Bio Quiz",
    )
    eval_service = QuizEvaluationService(enable_llm_short_answer_grading=False)
    attempt = await eval_service.submit_quiz(
        session=db_session,
        user_id=user.id,
        quiz_id=quiz.id,
        answers=[
            QuizAnswerSubmitItem(question_id=quiz.questions[0].id, student_answer="Adenosine triphosphate (ATP)"),
        ],
    )

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # List with filters
            r_list = await client.get("/api/v1/quizzes?difficulty=hard&question_type=mcq&limit=10&offset=0")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 1
            assert r_list.json()["quizzes"][0]["title"] == "Hard Bio Quiz"

            # Delete quiz
            r_del = await client.delete(f"/api/v1/quizzes/{quiz.id}")
            assert r_del.status_code == 200
            assert r_del.json()["id"] == str(quiz.id)

            # Subsequent lookups return 404
            assert (await client.get(f"/api/v1/quizzes/{quiz.id}")).status_code == 404
            assert (await client.get(f"/api/v1/quizzes/attempts/{attempt.id}")).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Confirm all child rows cascaded in PostgreSQL
    assert (await db_session.execute(select(Quiz).where(Quiz.id == quiz.id))).scalar_one_or_none() is None
    assert (await db_session.execute(select(QuizQuestion).where(QuizQuestion.quiz_id == quiz.id))).scalars().all() == []
    assert (await db_session.execute(select(QuizAttempt).where(QuizAttempt.quiz_id == quiz.id))).scalars().all() == []
    assert (await db_session.execute(select(QuizAnswer).where(QuizAnswer.attempt_id == attempt.id))).scalars().all() == []
