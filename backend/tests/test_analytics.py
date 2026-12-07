"""Tests for Phase 6.1 — Learning Performance Analytics (Option A, zero migrations).

Covers:
1. Authentication (401), document ownership validation (404), and strict cross-user isolation.
2. Empty-user analytics without auto-creating StudentLearningProfile.
3. Quiz accuracy, difficulty/type breakdowns, and recent-vs-prior window accuracy_delta.
4. Study streak and daily activity calculations across UTC vs America/New_York timezones + validation (422).
5. SM-2 health, ease-factor buckets, and 7-day upcoming review forecast.
6. Topic aggregation enrichment and per-document mastery metrics.
7. Study planner adherence metrics, goal_hit_days, and strict date-window boundaries.
"""
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional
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
from app.db.models.study_planner import (
    StudySchedule,
    StudyScheduleDay,
    StudyScheduleItem,
)
from app.db.models.user import User
from app.main import app
from app.schemas.flashcard import FlashcardDifficulty, FlashcardReviewStatus, FlashcardType
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty
from app.schemas.quiz import QuizDifficulty, QuizQuestionType

pytestmark = pytest.mark.anyio


async def _create_user_and_doc(
    db_session: AsyncSession,
    email: str,
    filename: str = "genetics.pdf",
    indexed: bool = True,
) -> tuple[User, Document]:
    user = User(
        email=email,
        name="Analytics Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    doc = Document(
        user_id=user.id,
        filename=f"{uuid.uuid4()}.pdf",
        original_filename=filename,
        file_path=f"/tmp/{uuid.uuid4()}.pdf",
        file_type="pdf",
        file_size=4096,
        processing_status="completed",
    )
    db_session.add(doc)
    await db_session.flush()

    if indexed:
        db_session.add(
            DocumentIndexState(
                document_id=doc.id,
                active_version=1,
                status="indexed",
                total_chunks=24,
            )
        )
        await db_session.flush()

    return user, doc


async def _add_quiz_with_attempt(
    db_session: AsyncSession,
    user_id: uuid.UUID,
    doc_id: uuid.UUID,
    topic: str,
    difficulty: str,
    question_type: str,
    correct_flags: List[bool],
    submitted_at: datetime,
) -> Quiz:
    quiz = Quiz(
        user_id=user_id,
        document_id=doc_id,
        title=f"{topic} ({difficulty})",
        topic=topic,
        difficulty=difficulty,
        question_type=question_type,
    )
    db_session.add(quiz)
    await db_session.flush()

    questions: List[QuizQuestion] = []
    for idx, _ in enumerate(correct_flags, start=1):
        q = QuizQuestion(
            quiz_id=quiz.id,
            question_text=f"Question {idx}?",
            correct_answer="A",
            explanation="Explanation",
            question_order=idx,
        )
        db_session.add(q)
        questions.append(q)
    await db_session.flush()

    score = sum(1 for ok in correct_flags if ok)
    total_q = len(correct_flags)
    pct = round((score / total_q) * 100.0, 2)
    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=user_id,
        score=score,
        total_questions=total_q,
        percentage=pct,
        submitted_at=submitted_at,
    )
    db_session.add(attempt)
    await db_session.flush()

    for q, ok in zip(questions, correct_flags):
        db_session.add(
            QuizAnswer(
                attempt_id=attempt.id,
                question_id=q.id,
                student_answer="A" if ok else "B",
                is_correct=ok,
            )
        )
    await db_session.flush()
    return quiz


# ==============================================================================
# 1. Authentication, Document Ownership & Empty-User Analytics
# ==============================================================================

async def test_analytics_auth_empty_user_and_cross_user_isolation(db_session: AsyncSession):
    """Verify 401 unauthenticated, empty user defaults (no profile auto-created), and 404/isolation."""
    user_a, doc_a = await _create_user_and_doc(db_session, "ana_iso_a@example.com", "a_doc.pdf")
    user_b = User(
        email="ana_iso_b@example.com",
        name="Empty Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    db_session.add(user_b)
    await db_session.flush()

    # Give User A rich data across quizzes, flashcards, notes, sessions
    await _add_quiz_with_attempt(
        db_session,
        user_a.id,
        doc_a.id,
        "CRISPR",
        QuizDifficulty.HARD.value,
        QuizQuestionType.MCQ.value,
        [True, True],
        datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc),
    )
    db_session.add(
        Note(
            user_id=user_a.id,
            document_id=doc_a.id,
            title="A Note",
            note_type="quick_summary",
            content="Summary",
        )
    )
    await db_session.commit()

    transport = ASGITransport(app=app)
    # 1. Unauthenticated -> 401
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        for ep in ("/overview", "/trends", "/topics", "/documents"):
            assert (await client.get(f"/api/v1/analytics{ep}")).status_code == 401

    # 2. Empty User B cannot access User A's document_id (404) and sees empty own analytics
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            for ep in ("/overview", "/trends", "/topics"):
                r_foreign = await client.get(f"/api/v1/analytics{ep}?document_id={doc_a.id}")
                assert r_foreign.status_code == 404

            # Invalid timezone & window bounds -> 422
            assert (await client.get("/api/v1/analytics/overview?timezone_name=Invalid/Zone")).status_code == 422
            assert (await client.get("/api/v1/analytics/trends?window_days=0")).status_code == 422
            assert (await client.get("/api/v1/analytics/trends?window_days=400")).status_code == 422

            r_ov = await client.get("/api/v1/analytics/overview?window_days=7&reference_date=2026-12-05")
            assert r_ov.status_code == 200
            ov = r_ov.json()
            assert ov["profile_found"] is False
            assert ov["daily_study_goal_minutes"] == 30
            assert ov["quiz_summary"]["total_attempts"] == 0
            assert ov["quiz_summary"]["overall_accuracy"] is None
            assert ov["flashcard_sm2_summary"]["total_cards"] == 0
            assert ov["topic_summary"]["total_topics"] == 0
            assert ov["engagement_summary"]["current_streak_days"] == 0
            assert ov["planner_summary"]["total_schedules"] == 0

            r_tr = await client.get("/api/v1/analytics/trends?window_days=7&reference_date=2026-12-05")
            assert r_tr.status_code == 200
            assert len(r_tr.json()["daily_activity"]) == 7
            assert len(r_tr.json()["upcoming_sm2_forecast"]) == 7
            assert all(p["is_active_day"] is False for p in r_tr.json()["daily_activity"])

            r_tp = await client.get("/api/v1/analytics/topics")
            assert r_tp.status_code == 200
            assert r_tp.json()["total_topics"] == 0

            r_dc = await client.get("/api/v1/analytics/documents")
            assert r_dc.status_code == 200
            assert r_dc.json()["total_documents"] == 0
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    prof_b = (
        await db_session.execute(
            select(StudentLearningProfile).where(StudentLearningProfile.user_id == user_b.id)
        )
    ).scalar_one_or_none()
    assert prof_b is None


# ==============================================================================
# 2. Quiz Deltas, Timezone Streaks, SM-2 Forecast, Topics, Planner & Documents
# ==============================================================================

async def test_analytics_metrics_streaks_timezones_sm2_forecast_and_windows(
    db_session: AsyncSession,
):
    """Verify quiz accuracy/deltas, timezone streaks, SM-2 forecast, topic enrichment, planner, and doc metrics."""
    user, doc1 = await _create_user_and_doc(db_session, "ana_full@example.com", "molecular.pdf", indexed=True)
    _, doc2 = await _create_user_and_doc(db_session, "ana_extra@example.com", "foreign.pdf")  # diff user ignore
    doc_u2 = Document(
        user_id=user.id,
        filename=f"{uuid.uuid4()}.pdf",
        original_filename="immunology.pdf",
        file_path=f"/tmp/{uuid.uuid4()}.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="completed",
    )
    db_session.add(doc_u2)
    await db_session.flush()

    db_session.add(
        StudentLearningProfile(
            user_id=user.id,
            preferred_explanation_style=ExplanationStyle.DETAILED.value,
            preferred_difficulty=LearningDifficulty.INTERMEDIATE.value,
            daily_study_goal_minutes=20,
            learning_goals=["Master Genetics"],
            subjects_of_interest=["DNA"],
            preferred_language="English",
        )
    )

    # Reference date = 2026-12-05 (10-day window = 2026-11-26 .. 2026-12-05)
    # Prior half: Nov 26..Nov 30; Recent half: Dec 1..Dec 5
    # Attempt outside 10-day window (Nov 20): included in overall total_attempts, excluded from window_days=10!
    await _add_quiz_with_attempt(
        db_session,
        user.id,
        doc1.id,
        "Mitosis",
        QuizDifficulty.EASY.value,
        QuizQuestionType.TRUE_FALSE.value,
        [True, True],  # 2/2 = 100%
        datetime(2026, 11, 20, 12, 0, tzinfo=timezone.utc),
    )
    # Prior half attempt on Nov 28: 1/4 = 25%
    await _add_quiz_with_attempt(
        db_session,
        user.id,
        doc1.id,
        "DNA Replication",
        QuizDifficulty.HARD.value,
        QuizQuestionType.MCQ.value,
        [True, False, False, False],
        datetime(2026, 11, 28, 14, 0, tzinfo=timezone.utc),
    )
    # Recent half attempt on 2026-12-05T02:00:00Z!
    # In UTC -> 2026-12-05; in America/New_York (UTC-5) -> 2026-12-04 21:00!
    await _add_quiz_with_attempt(
        db_session,
        user.id,
        doc1.id,
        "DNA Replication",
        QuizDifficulty.MEDIUM.value,
        QuizQuestionType.SHORT_ANSWER.value,
        [True, True, True, False],  # 3/4 = 75%
        datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc),
    )

    # Tutor session + messages on Dec 3 and Dec 5 15:00Z (so America/New_York has Dec 3, Dec 4, Dec 5 = 3-day streak!
    # Whereas UTC has Dec 3 and Dec 5 -> Dec 4 missing -> 1-day current streak!)
    ls = LearningSession(
        user_id=user.id,
        title="Replication Doubt",
        topic="DNA Replication",
        document_ids=[str(doc1.id)],
    )
    db_session.add(ls)
    await db_session.flush()
    db_session.add_all([
        LearningMessage(
            session_id=ls.id,
            role="student",
            content="What is helicase?",
            sequence_number=1,
            created_at=datetime(2026, 12, 3, 15, 0, tzinfo=timezone.utc),
        ),
        LearningMessage(
            session_id=ls.id,
            role="tutor",
            content="Helicase unwinds DNA.",
            context_found=True,
            sequence_number=2,
            created_at=datetime(2026, 12, 3, 15, 1, tzinfo=timezone.utc),
        ),
        LearningMessage(
            session_id=ls.id,
            role="student",
            content="What about missing topic?",
            sequence_number=3,
            created_at=datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc),
        ),
        LearningMessage(
            session_id=ls.id,
            role="tutor",
            content="Insufficient context.",
            context_found=False,
            sequence_number=4,
            created_at=datetime(2026, 12, 5, 15, 1, tzinfo=timezone.utc),
        ),
    ])

    # Flashcard set with SM-2 states across due/overdue/upcoming + ease buckets
    fc_set = FlashcardSet(
        user_id=user.id,
        document_id=doc1.id,
        title="DNA Deck",
        topic="DNA Replication",
        card_type=FlashcardType.QUESTION_ANSWER.value,
        difficulty=FlashcardDifficulty.MEDIUM.value,
    )
    db_session.add(fc_set)
    await db_session.flush()
    card_specs = [
        # 0: Overdue (Dec 3), hard EF=1.5
        {"status": "learning", "review_count": 2, "ease_factor": 1.5, "interval_days": 1, "repetitions": 0, "next_review_at": datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)},
        # 1: New unscheduled -> due today (Day 0)
        {"status": "new", "review_count": 0, "ease_factor": 2.5, "interval_days": 0, "repetitions": 0, "next_review_at": None},
        # 2: Scheduled earlier today (Dec 5 12:00Z), moderate EF=2.0
        {"status": "learning", "review_count": 1, "ease_factor": 2.0, "interval_days": 1, "repetitions": 1, "next_review_at": datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)},
        # 3: Future in +2 days (Dec 7), easy EF=2.6
        {"status": "known", "review_count": 2, "ease_factor": 2.6, "interval_days": 6, "repetitions": 2, "next_review_at": datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)},
        # 4: Future in +10 days (Dec 15, outside 7-day forecast), easy EF=2.8
        {"status": "known", "review_count": 3, "ease_factor": 2.8, "interval_days": 15, "repetitions": 3, "next_review_at": datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)},
    ]
    for idx, sp in enumerate(card_specs, start=1):
        c = Flashcard(set_id=fc_set.id, front_text=f"F{idx}", back_text=f"B{idx}", card_order=idx)
        c.review = FlashcardReview(user_id=user.id, **sp)
        db_session.add(c)

    # Note on doc1 (Nov 15 — older than 10d window)
    db_session.add(
        Note(
            user_id=user.id,
            document_id=doc1.id,
            title="Old Summary",
            note_type="quick_summary",
            content="Notes",
            created_at=datetime(2026, 11, 15, 10, 0, tzinfo=timezone.utc),
        )
    )

    # Active StudySchedule covering Dec 4..Dec 5 (Dec 4 has 1 missed pending item, Dec 5 has 20m completed -> goal hit!)
    sched = StudySchedule(
        user_id=user.id,
        title="Active Prep",
        status="active",
        start_date=date(2026, 12, 4),
        end_date=date(2026, 12, 5),
        daily_minutes_default=30,
        timezone_name="UTC",
    )
    d4 = StudyScheduleDay(plan_date=date(2026, 12, 4), available_minutes=30, planned_minutes=10, completed_minutes=0)
    d4.items = [
        StudyScheduleItem(
            schedule=sched,
            user_id=user.id,
            item_order=1,
            action_type="practice_quiz",
            title="Missed Task",
            reason="Missed",
            priority="high",
            priority_score=80.0,
            estimated_minutes=10,
            document_id=doc1.id,
            target_endpoint="/api/v1/adaptive/practice-quiz",
            suggested_payload={},
            status="pending",
        )
    ]
    d5 = StudyScheduleDay(plan_date=date(2026, 12, 5), available_minutes=30, planned_minutes=20, completed_minutes=20)
    d5.items = [
        StudyScheduleItem(
            schedule=sched,
            user_id=user.id,
            item_order=1,
            action_type="sm2_due_review",
            title="Done Review",
            reason="SM2",
            priority="high",
            priority_score=90.0,
            estimated_minutes=20,
            document_id=doc1.id,
            flashcard_set_id=fc_set.id,
            target_endpoint="/api/v1/flashcards/due",
            suggested_payload={},
            status="completed",
            completed_at=datetime(2026, 12, 5, 16, 0, tzinfo=timezone.utc),
        ),
        StudyScheduleItem(
            schedule=sched,
            user_id=user.id,
            item_order=2,
            action_type="generate_notes",
            title="Skipped Notes",
            reason="Skip",
            priority="low",
            priority_score=40.0,
            estimated_minutes=10,
            document_id=doc1.id,
            target_endpoint="/api/v1/notes/generate",
            suggested_payload={},
            status="skipped",
            skipped_at=datetime(2026, 12, 5, 16, 5, tzinfo=timezone.utc),
        ),
    ]
    sched.days = [d4, d5]
    db_session.add(sched)
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # 1. Overview in UTC (10-day window ending 2026-12-05)
            r_utc = await client.get(
                "/api/v1/analytics/overview?window_days=10&timezone_name=UTC&reference_date=2026-12-05"
            )
            assert r_utc.status_code == 200
            ov_utc = r_utc.json()
            assert ov_utc["profile_found"] is True
            assert ov_utc["daily_study_goal_minutes"] == 20

            q = ov_utc["quiz_summary"]
            assert q["total_attempts"] == 3
            assert q["attempts_in_window"] == 2  # Nov 20 excluded
            assert q["questions_answered"] == 10
            assert q["questions_correct"] == 6
            assert q["overall_accuracy"] == 60.0
            assert q["recent_accuracy"] == 75.0
            assert q["accuracy_delta"] == 50.0  # 75.0 - 25.0
            assert {b["category"]: b["accuracy_percentage"] for b in q["by_difficulty"]} == {
                "easy": 100.0,
                "medium": 75.0,
                "hard": 25.0,
            }

            sm2 = ov_utc["flashcard_sm2_summary"]
            assert sm2["total_cards"] == 5
            assert sm2["new_cards"] == 1
            assert sm2["learning_cards"] == 2
            assert sm2["known_cards"] == 2
            assert sm2["known_rate_pct"] == 40.0
            assert sm2["due_now"] == 3  # overdue + new + due today
            assert sm2["overdue_now"] == 1
            assert sm2["ease_distribution"] == {"hard": 1, "moderate": 1, "easy": 2}

            eng_utc = ov_utc["engagement_summary"]
            # UTC active dates: Nov 15, Nov 20, Nov 28, Dec 3, Dec 5 -> Dec 4 has NO event in UTC -> current streak = 1
            assert eng_utc["current_streak_days"] == 1
            assert eng_utc["longest_streak_days"] == 1
            assert eng_utc["goal_hit_days_in_window"] == 1  # Dec 5 completed 20m >= 20m goal
            assert eng_utc["tutor_sessions_count"] == 1
            assert eng_utc["tutor_questions_count"] == 2
            assert eng_utc["insufficient_context_count"] == 1
            assert eng_utc["insufficient_context_rate_pct"] == 50.0
            assert eng_utc["documents_indexed_count"] == 1

            pl = ov_utc["planner_summary"]
            assert pl["active_schedule_id"] == str(sched.id)
            assert pl["planned_minutes_in_window"] == 30  # 10 (pending Dec 4) + 20 (completed Dec 5); skipped excluded
            assert pl["completed_minutes_in_window"] == 20
            assert pl["adherence_percentage"] == 66.67
            assert pl["completed_items_in_window"] == 1
            assert pl["skipped_items_in_window"] == 1
            assert pl["missed_items_count"] == 1

            # 2. Same user in America/New_York -> 2026-12-05T02:00Z becomes Dec 4 local -> streak = 3 (Dec 3, Dec 4, Dec 5)!
            r_ny = await client.get(
                "/api/v1/analytics/overview?window_days=10&timezone_name=America/New_York&reference_date=2026-12-05"
            )
            assert r_ny.status_code == 200
            eng_ny = r_ny.json()["engagement_summary"]
            assert eng_ny["current_streak_days"] == 3
            assert eng_ny["longest_streak_days"] == 3

            # 3. Trends & 7-day SM-2 forecast
            r_tr = await client.get(
                "/api/v1/analytics/trends?window_days=10&timezone_name=UTC&reference_date=2026-12-05"
            )
            assert r_tr.status_code == 200
            tr = r_tr.json()
            assert len(tr["daily_activity"]) == 10
            assert len(tr["quiz_score_history"]) == 2  # Nov 20 outside window
            forecast = {f["forecast_date"]: f for f in tr["upcoming_sm2_forecast"]}
            assert len(forecast) == 7
            assert forecast["2026-12-05"]["overdue_carried_count"] == 2  # overdue Dec 3 + unscheduled new
            assert forecast["2026-12-05"]["due_count"] == 3  # + 1 scheduled Dec 5
            assert forecast["2026-12-07"]["due_count"] == 1  # card 3 due +2 days
            # card 4 (Dec 15) is outside 7-day horizon

            # 4. Topics endpoint
            r_tp = await client.get("/api/v1/analytics/topics?reference_date=2026-12-05")
            assert r_tp.status_code == 200
            tp_by_name = {t["topic"]: t for t in r_tp.json()["topics"]}
            assert "DNA Replication" in tp_by_name
            dna = tp_by_name["DNA Replication"]
            assert dna["due_cards"] == 3
            assert dna["overdue_cards"] == 1
            assert dna["mastery_percentage"] == round((1.0 - dna["weakness_score"]) * 100.0, 2)

            # 5. Documents endpoint
            r_docs = await client.get("/api/v1/analytics/documents")
            assert r_docs.status_code == 200
            docs_data = r_docs.json()
            assert docs_data["total_documents"] == 2
            by_file = {d["filename"]: d for d in docs_data["documents"]}
            mol = by_file["molecular.pdf"]
            assert mol["index_status"] == "indexed"
            assert mol["total_chunks"] == 24
            assert mol["notes_count"] == 1
            assert mol["quizzes_count"] == 3
            assert mol["quiz_attempts_count"] == 3
            assert mol["avg_quiz_percentage"] == 60.0
            assert mol["flashcard_sets_count"] == 1
            assert mol["total_flashcards"] == 5
            assert mol["known_flashcards"] == 2
            assert mol["flashcard_mastery_pct"] == 40.0
            assert mol["due_flashcards"] == 3
            assert mol["tutor_sessions_count"] == 1

            imm = by_file["immunology.pdf"]
            assert imm["index_status"] == "idle"
            assert imm["quizzes_count"] == 0
            assert imm["avg_quiz_percentage"] is None
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
