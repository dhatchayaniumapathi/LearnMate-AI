"""Comprehensive tests for Phase 5.5 Next-Step Learning Recommendations & Daily Study Plans.

Tests:
1. Weak topic remediation priority & avoiding redundant note/quiz/deck creation.
2. Unfinished quiz and pending flashcard deck detection with existing_resource_id.
3. Repeated flashcard struggles routing to resume_tutor_session / tutor_session.
4. Uncovered indexed document detection (ignoring unindexed pending/failed docs).
5. Recent LearningSession follow-up recommendations.
6. Goal/subject alignment scoring bonus, profile integration, and missing-profile fallback.
7. Daily study plan budget packing (daily_study_goal_minutes & available_minutes override + validation).
8. Brand-new user onboarding (upload_document) and document_id filtering.
9. Executable target_endpoint & suggested_payload validation against real Pydantic request schemas.
10. Authentication (401) and strict cross-user data isolation.
"""
from typing import List
import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.flashcard import Flashcard, FlashcardReview, FlashcardSet
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.learning_session import LearningMessage, LearningSession
from app.db.models.note import Note
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.db.models.user import User
from app.main import app
from app.schemas.adaptive import AdaptivePracticeQuizRequest
from app.schemas.learning_session import LearningSessionMessageCreateRequest
from app.schemas.note import NoteGenerateRequest
from app.schemas.recommendations import NextStepActionType, RecommendationPriority
from app.schemas.tutor import TutorAskRequest

pytestmark = pytest.mark.anyio


# ==============================================================================
# Database Test Helpers
# ==============================================================================

async def create_user_and_doc(
    session: AsyncSession,
    email: str,
    doc_filename: str = "biology_101.pdf",
    indexed: bool = True,
) -> tuple[User, Document]:
    user = User(
        id=uuid.uuid4(),
        email=email,
        name="Recommendations Test Student",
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
        processing_status="completed" if indexed else "pending",
    )
    session.add(doc)
    await session.flush()

    if indexed:
        session.add(
            DocumentIndexState(
                document_id=doc.id,
                active_version=1,
                status="indexed",
            )
        )
    await session.commit()
    return user, doc


async def create_quiz_with_optional_attempt(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    topic: str | None,
    outcomes: List[bool] | None,
    title: str = "Topic Quiz",
    num_questions: int = 3,
) -> Quiz:
    quiz = Quiz(
        user_id=user_id,
        document_id=document_id,
        title=title,
        topic=topic,
        difficulty="medium",
        question_type="mcq",
    )
    count = len(outcomes) if outcomes is not None else num_questions
    qs: List[QuizQuestion] = []
    for idx in range(1, count + 1):
        q = QuizQuestion(
            question_text=f"Question {idx}",
            options=["A", "B", "C", "D"],
            correct_answer="A",
            explanation="Explanation",
            question_order=idx,
        )
        quiz.questions.append(q)
        qs.append(q)
    session.add(quiz)
    await session.flush()

    if outcomes is not None:
        score = sum(1 for ok in outcomes if ok)
        att = QuizAttempt(
            quiz_id=quiz.id,
            user_id=user_id,
            score=score,
            total_questions=count,
            percentage=round((score / count) * 100.0, 2),
        )
        for q, ok in zip(qs, outcomes):
            att.answers.append(
                QuizAnswer(
                    question_id=q.id,
                    student_answer="A" if ok else "B",
                    is_correct=ok,
                    feedback="OK",
                )
            )
        session.add(att)
    await session.commit()
    return quiz


async def create_deck(
    session: AsyncSession,
    user_id: uuid.UUID,
    document_id: uuid.UUID | None,
    topic: str | None,
    card_states: List[tuple[str, int]],
    title: str = "Study Deck",
) -> FlashcardSet:
    fc_set = FlashcardSet(
        user_id=user_id,
        document_id=document_id,
        title=title,
        topic=topic,
        card_type="term_definition",
        difficulty="medium",
    )
    for idx, (st, rc) in enumerate(card_states, start=1):
        c = Flashcard(front_text=f"Front {idx}", back_text=f"Back {idx}", card_order=idx)
        c.review = FlashcardReview(user_id=user_id, status=st, review_count=rc)
        fc_set.cards.append(c)
    session.add(fc_set)
    await session.commit()
    return fc_set


# ==============================================================================
# Prioritization, Artifact Reuse, & Payload Validation Tests
# ==============================================================================

async def test_next_steps_weak_topics_unfinished_artifacts_and_payload_validity(db_session: AsyncSession):
    """Verify weak topic prioritization, preference for existing artifacts, uncovered docs, and valid payloads."""
    user, doc1 = await create_user_and_doc(db_session, "rec_main@example.com", "genetics.pdf", indexed=True)
    doc2 = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename="uncovered_physics.pdf",
        original_filename="uncovered_physics.pdf",
        file_path="/tmp/uncovered_physics.pdf",
        file_type="pdf",
        file_size=2048,
        processing_status="completed",
    )
    doc_pending = Document(
        id=uuid.uuid4(),
        user_id=user.id,
        filename="unindexed.pdf",
        original_filename="unindexed.pdf",
        file_path="/tmp/unindexed.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="pending",
    )
    db_session.add_all([doc2, doc_pending])
    await db_session.flush()
    db_session.add(DocumentIndexState(document_id=doc2.id, active_version=1, status="indexed"))
    await session_commit(db_session)

    # 1. Weak topic 'DNA Replication' (0/3 correct) with NO revision notes -> suggests GENERATE_NOTES
    await create_quiz_with_optional_attempt(db_session, user.id, doc1.id, "DNA Replication", [False, False, False])

    # 2. Weak topic 'Transcription' (0/2) WITH an existing unattempted quiz -> suggests COMPLETE_EXISTING_QUIZ
    await create_quiz_with_optional_attempt(db_session, user.id, doc1.id, "Transcription", [False, False])
    unattempted_quiz = await create_quiz_with_optional_attempt(
        db_session, user.id, doc1.id, "Transcription", outcomes=None, title="Transcription Retake", num_questions=4
    )

    # 3. Repeated flashcard struggle on 'Translation' + active LearningSession -> suggests RESUME_TUTOR_SESSION
    await create_deck(db_session, user.id, doc1.id, "Translation", [("learning", 3), ("learning", 2)], title="Translation Deck")
    sess = LearningSession(user_id=user.id, title="Translation Help", topic="Translation", document_ids=[str(doc1.id)])
    sess.messages.append(LearningMessage(role="student", content="Why does translation need tRNA?", sequence_number=1))
    sess.messages.append(LearningMessage(role="tutor", content="tRNA carries amino acids.", context_found=True, sequence_number=2))
    db_session.add(sess)
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/recommendations/next-steps")
        assert resp.status_code == 200
        data = resp.json()
        assert data["profile_found"] is False
        assert data["daily_study_goal_minutes"] == 30

        recs = data["recommendations"]
        actions = {r["action_type"]: r for r in recs}

        # Validate expected action types surfaced
        assert NextStepActionType.COMPLETE_EXISTING_QUIZ.value in actions
        assert actions[NextStepActionType.COMPLETE_EXISTING_QUIZ.value]["existing_resource_id"] == str(unattempted_quiz.id)
        assert actions[NextStepActionType.COMPLETE_EXISTING_QUIZ.value]["target_endpoint"] == f"/api/v1/quizzes/{unattempted_quiz.id}"

        assert NextStepActionType.GENERATE_NOTES.value in actions
        notes_recs = [r for r in recs if r["action_type"] == NextStepActionType.GENERATE_NOTES.value]
        # Both weak-topic revision notes (DNA Replication) AND uncovered doc summary (uncovered_physics.pdf)
        topics_for_notes = {r["topic"] for r in notes_recs}
        files_for_notes = {r["source_filename"] for r in notes_recs}
        assert "DNA Replication" in topics_for_notes
        assert "uncovered_physics.pdf" in files_for_notes
        assert "unindexed.pdf" not in files_for_notes  # Unindexed doc ignored

        # Validate suggested_payload against real Pydantic schemas
        for nr in notes_recs:
            assert nr["target_endpoint"] == "/api/v1/notes/generate"
            NoteGenerateRequest.model_validate(nr["suggested_payload"])

        assert NextStepActionType.RESUME_TUTOR_SESSION.value in actions
        resume_rec = actions[NextStepActionType.RESUME_TUTOR_SESSION.value]
        assert resume_rec["existing_resource_id"] == str(sess.id)
        assert resume_rec["target_endpoint"] == f"/api/v1/tutor/sessions/{sess.id}/messages"
        LearningSessionMessageCreateRequest.model_validate(resume_rec["suggested_payload"])
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def session_commit(session: AsyncSession) -> None:
    await session.commit()


async def test_goal_alignment_bonus_pending_deck_and_no_duplicate_notes(db_session: AsyncSession):
    """Verify goal/subject bonus boosts score, existing revision notes avoid duplicate note suggestion,
    and pending flashcard decks surface cleanly.
    """
    user, doc = await create_user_and_doc(db_session, "rec_bonus@example.com", "biochem.pdf", indexed=True)
    db_session.add(
        StudentLearningProfile(
            user_id=user.id,
            preferred_explanation_style="step_by_step",
            preferred_difficulty="advanced",
            daily_study_goal_minutes=45,
            learning_goals=["Master Enzyme Kinetics"],
            subjects_of_interest=["Enzymes"],
            preferred_language="Spanish",
        )
    )
    # Weak topic matching subject/goal ('Enzyme Kinetics', 1/2 = 50% error -> weak) AND already has revision_notes!
    await create_quiz_with_optional_attempt(db_session, user.id, doc.id, "Enzyme Kinetics", [True, False])
    db_session.add(
        Note(
            user_id=user.id,
            document_id=doc.id,
            title="Revision Notes — Enzyme Kinetics",
            note_type="revision_notes",
            content="# Revision Notes",
            topic="Enzyme Kinetics",
        )
    )
    # Weak topic NOT matching goals ('Membrane Transport', 1/2 = 50% error -> weak) + also has revision_notes
    await create_quiz_with_optional_attempt(db_session, user.id, doc.id, "Membrane Transport", [True, False])
    db_session.add(
        Note(
            user_id=user.id,
            document_id=doc.id,
            title="Revision Notes — Membrane Transport",
            note_type="revision_notes",
            content="# Revision Notes",
            topic="Membrane Transport",
        )
    )
    # Unstarted pending flashcard deck
    deck = await create_deck(db_session, user.id, doc.id, "Metabolism", [("new", 0), ("new", 0)], title="Metabolism Deck")
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/recommendations/next-steps")
        assert resp.status_code == 200
        data = resp.json()
        assert data["profile_found"] is True
        assert data["daily_study_goal_minutes"] == 45
        assert data["preferred_language"] == "Spanish"
        assert data["preferred_explanation_style"] == "step_by_step"

        recs = data["recommendations"]
        # Should suggest PRACTICE_QUIZ (not GENERATE_NOTES since revision notes already exist)
        assert not any(r["action_type"] == NextStepActionType.GENERATE_NOTES.value for r in recs)

        by_topic = {r["topic"]: r for r in recs if r["topic"]}
        assert by_topic["Enzyme Kinetics"]["priority_score"] > by_topic["Membrane Transport"]["priority_score"]
        assert by_topic["Enzyme Kinetics"]["action_type"] == NextStepActionType.PRACTICE_QUIZ.value
        assert by_topic["Enzyme Kinetics"]["target_endpoint"] == "/api/v1/adaptive/practice-quiz"
        AdaptivePracticeQuizRequest.model_validate(by_topic["Enzyme Kinetics"]["suggested_payload"])

        assert by_topic["Metabolism"]["action_type"] == NextStepActionType.REVIEW_EXISTING_FLASHCARDS.value
        assert by_topic["Metabolism"]["existing_resource_id"] == str(deck.id)
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_tutor_session_suggestion_when_no_existing_session(db_session: AsyncSession):
    """Verify repeated flashcard struggle with no active LearningSession routes to /api/v1/tutor/ask."""
    user, doc = await create_user_and_doc(db_session, "rec_tutor_new@example.com")
    await create_deck(db_session, user.id, doc.id, "Neurotransmission", [("learning", 3), ("learning", 2)])

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/recommendations/next-steps")
        assert resp.status_code == 200
        rec = resp.json()["recommendations"][0]
        assert rec["action_type"] == NextStepActionType.TUTOR_SESSION.value
        assert rec["target_endpoint"] == "/api/v1/tutor/ask"
        TutorAskRequest.model_validate(rec["suggested_payload"])
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# Daily Study Plan & Empty State Tests
# ==============================================================================

async def test_daily_study_plan_budget_packing_and_validation(db_session: AsyncSession):
    """Verify study-plan respects profile daily_study_goal_minutes and available_minutes query override."""
    user, doc = await create_user_and_doc(db_session, "rec_plan@example.com")
    db_session.add(
        StudentLearningProfile(
            user_id=user.id,
            preferred_explanation_style="simple",
            preferred_difficulty="intermediate",
            daily_study_goal_minutes=15,
            learning_goals=[],
            subjects_of_interest=[],
            preferred_language="English",
        )
    )
    # Create multiple 10-minute recommendations
    await create_quiz_with_optional_attempt(db_session, user.id, doc.id, "Topic Alpha", [False, False])
    await create_quiz_with_optional_attempt(db_session, user.id, doc.id, "Topic Beta", [False, False])
    await create_quiz_with_optional_attempt(db_session, user.id, doc.id, "Topic Gamma", [False, False])
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Uses profile's 15 min -> fits 1 step (10 min <= 15)
            r_default = await client.get("/api/v1/recommendations/study-plan")
            assert r_default.status_code == 200
            p1 = r_default.json()
            assert p1["target_minutes"] == 15
            assert p1["total_estimated_minutes"] <= 15
            assert p1["total_steps"] == 1

            # 2. Override available_minutes=25 -> fits 2 steps (20 min <= 25)
            r_25 = await client.get("/api/v1/recommendations/study-plan?available_minutes=25")
            assert r_25.status_code == 200
            p2 = r_25.json()
            assert p2["target_minutes"] == 25
            assert p2["total_estimated_minutes"] == 20
            assert p2["total_steps"] == 2

            # 3. Minimum budget=5 still includes top single step so plan isn't empty
            r_5 = await client.get("/api/v1/recommendations/study-plan?available_minutes=5")
            assert r_5.status_code == 200
            assert r_5.json()["total_steps"] == 1

            # 4. Out-of-bounds available_minutes -> 422
            assert (await client.get("/api/v1/recommendations/study-plan?available_minutes=4")).status_code == 422
            assert (await client.get("/api/v1/recommendations/study-plan?available_minutes=721")).status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


async def test_brand_new_user_onboarding_and_no_auto_profile_creation(db_session: AsyncSession):
    """Verify student with zero indexed documents receives UPLOAD_DOCUMENT without auto-creating profile."""
    user = User(
        id=uuid.uuid4(),
        email="brand_new_rec@example.com",
        name="New User",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_steps = await client.get("/api/v1/recommendations/next-steps")
            assert r_steps.status_code == 200
            d = r_steps.json()
            assert d["profile_found"] is False
            assert d["total_recommendations"] == 1
            assert d["recommendations"][0]["action_type"] == NextStepActionType.UPLOAD_DOCUMENT.value
            assert d["recommendations"][0]["priority"] == RecommendationPriority.LOW.value
            assert d["recommendations"][0]["target_endpoint"] == "/api/v1/documents/upload"
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    assert (
        await db_session.execute(
            select(StudentLearningProfile).where(StudentLearningProfile.user_id == user.id)
        )
    ).scalar_one_or_none() is None


# ==============================================================================
# Authentication, Document Filtering, and Cross-User Isolation Tests
# ==============================================================================

async def test_authentication_and_cross_user_isolation(async_client: AsyncClient, db_session: AsyncSession):
    """Verify 401 on unauthenticated calls and zero leakage across users."""
    assert (await async_client.get("/api/v1/recommendations/next-steps")).status_code == 401
    assert (await async_client.get("/api/v1/recommendations/study-plan")).status_code == 401

    user_a, doc_a = await create_user_and_doc(db_session, "rec_iso_a@example.com", "secret_a.pdf", indexed=True)
    user_b, doc_b = await create_user_and_doc(db_session, "rec_iso_b@example.com", "own_b.pdf", indexed=True)

    await create_quiz_with_optional_attempt(db_session, user_a.id, doc_a.id, "User A Weak Topic", [False, False])
    await create_deck(db_session, user_a.id, doc_a.id, "User A Deck", [("learning", 4)])

    app.dependency_overrides[get_current_active_user] = lambda: user_b
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # User B sees only own_b.pdf uncovered recommendation, never User A's topics/docs
            r_b = await client.get("/api/v1/recommendations/next-steps")
            assert r_b.status_code == 200
            topics_b = {r["topic"] for r in r_b.json()["recommendations"]}
            files_b = {r["source_filename"] for r in r_b.json()["recommendations"]}
            assert "User A Weak Topic" not in topics_b
            assert "User A Deck" not in topics_b
            assert "secret_a.pdf" not in files_b
            assert "own_b.pdf" in files_b

            # Filtering by User A's document_id returns empty recommendations cleanly
            r_foreign_filter = await client.get(f"/api/v1/recommendations/next-steps?document_id={doc_a.id}")
            assert r_foreign_filter.status_code == 200
            assert r_foreign_filter.json()["total_recommendations"] == 0
            assert r_foreign_filter.json()["recommendations"] == []

            r_plan_foreign = await client.get(f"/api/v1/recommendations/study-plan?document_id={doc_a.id}")
            assert r_plan_foreign.status_code == 200
            assert r_plan_foreign.json()["total_steps"] == 0
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
