"""Comprehensive tests for Phase 5.7 Dynamic Multi-Day Study Planner.

Covers:
1. Migration 0010 sequential chain & Pydantic request validation (dates, overrides, tz, weights).
2. Exam target CRUD & strict document ownership enforcement.
3. Multi-day scheduling with SM-2 overdue/upcoming next_review_at projection, no duplicate
   flashcard review tasks, rest-day enforcement, exam deadline cutoff, and live SM-2 revalidation.
4. Time accounting invariants (completed consumes capacity, skipped != completed, <= available_minutes).
5. Missed-day detection, rescheduling (with expired exam & already-reviewed SM-2 auto-closure),
   and idempotent reschedule/regeneration preserving completed & skipped items.
6. Graceful handling of users without profiles/history (no auto profile creation).
7. Authentication (401) and cross-user / schedule-item consistency isolation (404).
"""
from datetime import date, datetime, time, timedelta, timezone
import importlib.util
from pathlib import Path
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
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.db.models.user import User
from app.main import app
from app.schemas.flashcard import FlashcardDifficulty, FlashcardReviewStatus, FlashcardType
from app.schemas.quiz import QuizDifficulty, QuizQuestionType

pytestmark = pytest.mark.anyio


async def _create_user_and_doc(
    db_session: AsyncSession,
    email: str,
    filename: str = "biochem.pdf",
    indexed: bool = True,
) -> tuple[User, Document]:
    user = User(
        email=email,
        name="Planner Student",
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
        file_size=2048,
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
            )
        )
        await db_session.flush()

    return user, doc


async def _create_weak_quiz(
    db_session: AsyncSession,
    user_id: uuid.UUID,
    doc_id: uuid.UUID,
    topic: str,
) -> Quiz:
    quiz = Quiz(
        user_id=user_id,
        document_id=doc_id,
        title=f"{topic} Quiz",
        topic=topic,
        difficulty=QuizDifficulty.MEDIUM.value,
        question_type=QuizQuestionType.MCQ.value,
    )
    db_session.add(quiz)
    await db_session.flush()

    q1 = QuizQuestion(
        quiz_id=quiz.id,
        question_text="Q1?",
        correct_answer="A",
        explanation="Exp",
        question_order=1,
    )
    q2 = QuizQuestion(
        quiz_id=quiz.id,
        question_text="Q2?",
        correct_answer="B",
        explanation="Exp",
        question_order=2,
    )
    db_session.add_all([q1, q2])
    await db_session.flush()

    attempt = QuizAttempt(
        quiz_id=quiz.id,
        user_id=user_id,
        score=0,
        total_questions=2,
        percentage=0.0,
    )
    db_session.add(attempt)
    await db_session.flush()

    db_session.add_all([
        QuizAnswer(attempt_id=attempt.id, question_id=q1.id, student_answer="B", is_correct=False),
        QuizAnswer(attempt_id=attempt.id, question_id=q2.id, student_answer="A", is_correct=False),
    ])
    await db_session.flush()
    return quiz


async def _create_flashcard_deck(
    db_session: AsyncSession,
    user_id: uuid.UUID,
    doc_id: uuid.UUID,
    title: str,
    topic: str,
    review_specs: List[dict],
) -> tuple[FlashcardSet, List[Flashcard]]:
    fc_set = FlashcardSet(
        user_id=user_id,
        document_id=doc_id,
        title=title,
        topic=topic,
        card_type=FlashcardType.QUESTION_ANSWER.value,
        difficulty=FlashcardDifficulty.MEDIUM.value,
    )
    db_session.add(fc_set)
    await db_session.flush()

    cards: List[Flashcard] = []
    for idx, spec in enumerate(review_specs, start=1):
        card = Flashcard(
            set_id=fc_set.id,
            front_text=f"Front {idx}",
            back_text=f"Back {idx}",
            card_order=idx,
        )
        card.review = FlashcardReview(
            user_id=user_id,
            status=spec.get("status", FlashcardReviewStatus.NEW.value),
            review_count=spec.get("review_count", 0),
            ease_factor=spec.get("ease_factor", 2.5),
            interval_days=spec.get("interval_days", 0),
            repetitions=spec.get("repetitions", 0),
            next_review_at=spec.get("next_review_at"),
        )
        db_session.add(card)
        cards.append(card)
    await db_session.flush()
    return fc_set, cards


# ==============================================================================
# 1. Migration & Validation Tests
# ==============================================================================

def test_alembic_migration_0010_chain():
    """Verify migration 0010 revises 0009 sequentially."""
    mig_path = (
        Path(__file__).resolve().parent.parent
        / "alembic"
        / "versions"
        / "0010_create_study_planner_tables.py"
    )
    assert mig_path.exists()
    spec = importlib.util.spec_from_file_location("mig_0010", mig_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.revision == "0010_create_study_planner_tables"
    assert mod.down_revision == "0009_add_sm2_flashcard_scheduling"


async def test_study_planner_validation_errors(db_session: AsyncSession):
    """Verify schema validation rejects invalid dates, overrides, timezones, and weights."""
    user, _ = await _create_user_and_doc(db_session, "sp_val@example.com")
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Invalid exam weight
            assert (
                await client.post(
                    "/api/v1/study-planner/exams",
                    json={"title": "Midterm", "subject": "Bio", "exam_date": "2026-12-10", "priority_weight": 6},
                )
            ).status_code == 422

            # end_date < start_date
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={"start_date": "2026-12-10", "end_date": "2026-12-08"},
                )
            ).status_code == 422

            # Span > 90 days
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={"start_date": "2026-01-01", "end_date": "2026-06-01"},
                )
            ).status_code == 422

            # Invalid weekday override key & minutes (1..4 disallowed)
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={
                        "start_date": "2026-12-05",
                        "end_date": "2026-12-08",
                        "weekday_minutes_overrides": {"monday": 30},
                    },
                )
            ).status_code == 422
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={
                        "start_date": "2026-12-05",
                        "end_date": "2026-12-08",
                        "weekday_minutes_overrides": {"mon": 3},
                    },
                )
            ).status_code == 422

            # Unknown timezone
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={
                        "start_date": "2026-12-05",
                        "end_date": "2026-12-08",
                        "timezone_name": "Mars/Olympus",
                    },
                )
            ).status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# 2. SM-2 Projection, Exam Cutoff, Rest Days & Live Revalidation
# ==============================================================================

async def test_multiday_generation_sm2_projection_exam_cutoff_and_live_revalidation(
    db_session: AsyncSession,
):
    """Verify overdue/upcoming SM-2 tasks, rest days, exam cutoff, capacity cap, and SM-2 revalidation."""
    user, doc = await _create_user_and_doc(db_session, "sp_core@example.com")
    ref_day = date(2026, 12, 5)  # Saturday
    ref_dt_start = datetime.combine(ref_day, time(10, 0), tzinfo=timezone.utc)

    # Weak topic matching exam
    await _create_weak_quiz(db_session, user.id, doc.id, "Enzyme Kinetics")

    # Deck 1: overdue SM-2 card (due on Dec 4)
    overdue_deck, overdue_cards = await _create_flashcard_deck(
        db_session,
        user.id,
        doc.id,
        "Enzyme Overdue Deck",
        "Enzyme Kinetics",
        [
            {
                "status": "learning",
                "review_count": 2,
                "repetitions": 0,
                "interval_days": 1,
                "next_review_at": ref_dt_start - timedelta(days=1),
            }
        ],
    )
    # Deck 2: upcoming SM-2 card scheduled specifically for Dec 7 (Monday)
    upcoming_day = date(2026, 12, 7)
    upcoming_deck, _ = await _create_flashcard_deck(
        db_session,
        user.id,
        doc.id,
        "Membrane Future Deck",
        "Membrane Transport",
        [
            {
                "status": "known",
                "review_count": 2,
                "repetitions": 2,
                "interval_days": 6,
                "next_review_at": datetime.combine(upcoming_day, time(12, 0), tzinfo=timezone.utc),
            }
        ],
    )
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Create an exam on Dec 6 (Sunday) with Sunday as a rest day? Make Monday Dec 7 exam!
            r_exam = await client.post(
                "/api/v1/study-planner/exams",
                json={
                    "title": "Enzymology Quiz",
                    "subject": "Enzyme Kinetics",
                    "exam_date": "2026-12-07",
                    "priority_weight": 5,
                    "document_ids": [str(doc.id)],
                    "topics": ["Enzyme Kinetics"],
                },
            )
            assert r_exam.status_code == 201
            exam_id = r_exam.json()["id"]

            # Generate schedule Dec 5..Dec 9 with Sunday (Dec 6) as 0-minute rest day
            r_gen = await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={
                    "title": "Bio 5-Day Plan",
                    "start_date": "2026-12-05",
                    "end_date": "2026-12-09",
                    "daily_minutes_default": 25,
                    "weekday_minutes_overrides": {"sun": 0},
                    "timezone_name": "UTC",
                    "reference_date": "2026-12-05",
                },
            )
            assert r_gen.status_code == 201
            sched = r_gen.json()
            assert sched["total_days"] == 5

            days_by_date = {d["plan_date"]: d for d in sched["days"]}

            # Rest day (Dec 6, sun=0) must have 0 items and 0 planned minutes
            assert days_by_date["2026-12-06"]["available_minutes"] == 0
            assert days_by_date["2026-12-06"]["planned_minutes"] == 0
            assert days_by_date["2026-12-06"]["items"] == []

            # Every day must strictly satisfy completed <= planned <= available
            for day in sched["days"]:
                assert 0 <= day["completed_minutes"] <= day["planned_minutes"] <= day["available_minutes"]

            # Day 0 (Dec 5) should contain SM-2 overdue review for overdue_deck, and NO duplicate review_existing_flashcards
            day0_items = days_by_date["2026-12-05"]["items"]
            assert any(
                i["action_type"] == "sm2_due_review"
                and i["flashcard_set_id"] == str(overdue_deck.id)
                and i["executable"] is True
                and i["live_due_cards"] == 1
                for i in day0_items
            )
            assert not any(
                i["action_type"] == "review_existing_flashcards"
                and i["flashcard_set_id"] in (str(overdue_deck.id), str(upcoming_deck.id))
                for d in sched["days"]
                for i in d["items"]
            )

            # Dec 7 must contain the future SM-2 projection for upcoming_deck
            day7_items = days_by_date["2026-12-07"]["items"]
            assert any(
                i["action_type"] == "sm2_upcoming_review"
                and i["flashcard_set_id"] == str(upcoming_deck.id)
                for i in day7_items
            )

            # Exam-specific tasks (exam_id == exam_id) must NEVER appear after Dec 7 (Dec 8 or Dec 9)
            for post_exam_date in ("2026-12-08", "2026-12-09"):
                assert not any(
                    i["exam_id"] == exam_id and i["action_type"] != "sm2_due_review"
                    for i in days_by_date[post_exam_date]["items"]
                )

            # Live SM-2 revalidation: complete review of overdue card via SM-2 endpoint
            r_rev = await client.patch(
                f"/api/v1/flashcards/{overdue_deck.id}/cards/{overdue_cards[0].id}/review",
                json={"quality": 5},
            )
            assert r_rev.status_code == 200

            # Active schedule GET revalidates live due state -> pending SM-2 task shows executable=False, live_due_cards=0
            r_active = await client.get(
                "/api/v1/study-planner/schedules/active?reference_date=2026-12-05"
            )
            assert r_active.status_code == 200
            reval_item = next(
                i
                for i in r_active.json()["days"][0]["items"]
                if i["flashcard_set_id"] == str(overdue_deck.id)
            )
            assert reval_item["executable"] is False
            assert reval_item["live_due_cards"] == 0
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# 3. Completion/Skip Time Accounting, Missed Rescheduling & Idempotent Regeneration
# ==============================================================================

async def test_completion_skip_missed_reschedule_and_idempotent_regeneration(
    db_session: AsyncSession,
):
    """Verify time accounting, missed-day rollover, expired exam auto-skip, and idempotent regeneration."""
    user, doc = await _create_user_and_doc(db_session, "sp_regen@example.com")
    await _create_weak_quiz(db_session, user.id, doc.id, "Glycolysis")
    await _create_weak_quiz(db_session, user.id, doc.id, "Citric Acid Cycle")
    await _create_weak_quiz(db_session, user.id, doc.id, "Oxidative Phosphorylation")
    await _create_weak_quiz(db_session, user.id, doc.id, "Gluconeogenesis")
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Exam on Dec 2 (will be expired by Dec 4)
            await client.post(
                "/api/v1/study-planner/exams",
                json={
                    "title": "Past Glycolysis Quiz",
                    "subject": "Glycolysis",
                    "exam_date": "2026-12-02",
                    "priority_weight": 5,
                },
            )
            # Exam on Dec 8 (active on Dec 4)
            await client.post(
                "/api/v1/study-planner/exams",
                json={
                    "title": "Citric Acid Exam",
                    "subject": "Citric Acid Cycle",
                    "exam_date": "2026-12-08",
                    "priority_weight": 4,
                },
            )

            # Generate starting Dec 1 with reference_date=Dec 1
            r_gen = await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={
                    "start_date": "2026-12-01",
                    "end_date": "2026-12-06",
                    "daily_minutes_default": 20,
                    "reference_date": "2026-12-01",
                },
            )
            assert r_gen.status_code == 201
            sched = r_gen.json()
            sched_id = sched["id"]

            day1 = sched["days"][0]
            assert len(day1["items"]) >= 2
            item_done = day1["items"][0]
            item_skip = day1["items"][1]

            # Complete first item -> increments completed_minutes
            r_done = await client.patch(
                f"/api/v1/study-planner/schedules/{sched_id}/items/{item_done['id']}",
                json={"status": "completed", "notes": "Finished strong"},
            )
            assert r_done.status_code == 200
            d1_after_done = r_done.json()["days"][0]
            assert d1_after_done["completed_minutes"] == item_done["estimated_minutes"]

            # Skip second item -> does NOT add to completed_minutes, reduces planned_minutes
            r_skip = await client.patch(
                f"/api/v1/study-planner/schedules/{sched_id}/items/{item_skip['id']}",
                json={"status": "skipped", "notes": "Out of time"},
            )
            assert r_skip.status_code == 200
            d1_after_skip = r_skip.json()["days"][0]
            assert d1_after_skip["completed_minutes"] == item_done["estimated_minutes"]
            assert d1_after_skip["planned_minutes"] == item_done["estimated_minutes"]

            # Move clock forward to Dec 4 -> pending items on Dec 2 & Dec 3 are missed
            r_check_missed = await client.get(
                f"/api/v1/study-planner/schedules/{sched_id}?reference_date=2026-12-04"
            )
            assert r_check_missed.status_code == 200
            assert r_check_missed.json()["missed_items_count"] >= 1

            r_resched = await client.post(
                f"/api/v1/study-planner/schedules/{sched_id}/reschedule-missed",
                json={"reference_date": "2026-12-04"},
            )
            assert r_resched.status_code == 200
            res_body = r_resched.json()
            assert (res_body["rescheduled_count"] + res_body["expired_skipped_count"]) >= 1
            assert res_body["schedule"]["missed_items_count"] == 0

            # Calling reschedule-missed again is a no-op
            r_resched2 = await client.post(
                f"/api/v1/study-planner/schedules/{sched_id}/reschedule-missed",
                json={"reference_date": "2026-12-04"},
            )
            assert r_resched2.status_code == 200
            assert r_resched2.json()["rescheduled_count"] == 0

            # Mark an item on Dec 4 completed before regenerating
            dec4_day = next(d for d in res_body["schedule"]["days"] if d["plan_date"] == "2026-12-04")
            if dec4_day["items"]:
                target_dec4_item = dec4_day["items"][0]
                await client.patch(
                    f"/api/v1/study-planner/schedules/{sched_id}/items/{target_dec4_item['id']}",
                    json={"status": "completed"},
                )

                # Updating daily budget below completed work on Dec 4 -> 422
                r_shrink = await client.post(
                    f"/api/v1/study-planner/schedules/{sched_id}/regenerate",
                    json={"daily_minutes_default": 5, "reference_date": "2026-12-04"},
                )
                assert r_shrink.status_code == 422

            # Idempotent regeneration twice with same inputs preserves completed items and yields identical output
            r_reg1 = await client.post(
                f"/api/v1/study-planner/schedules/{sched_id}/regenerate",
                json={"daily_minutes_default": 25, "reference_date": "2026-12-04"},
            )
            assert r_reg1.status_code == 200
            r_reg2 = await client.post(
                f"/api/v1/study-planner/schedules/{sched_id}/regenerate",
                json={"daily_minutes_default": 25, "reference_date": "2026-12-04"},
            )
            assert r_reg2.status_code == 200

            sig1 = [
                (d["plan_date"], [(i["action_type"], i["title"], i["status"], i["estimated_minutes"]) for i in d["items"]])
                for d in r_reg1.json()["days"]
            ]
            sig2 = [
                (d["plan_date"], [(i["action_type"], i["title"], i["status"], i["estimated_minutes"]) for i in d["items"]])
                for d in r_reg2.json()["days"]
            ]
            assert sig1 == sig2
            # Historical completed/skipped items on Dec 1 remain intact
            assert r_reg2.json()["days"][0]["items"][0]["status"] == "completed"
            assert r_reg2.json()["days"][0]["items"][1]["status"] == "skipped"
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)


# ==============================================================================
# 4. Brand-New User Graceful Fallback & Strict Ownership / Auth Isolation
# ==============================================================================

async def test_new_user_no_profile_and_cross_user_isolation(db_session: AsyncSession):
    """Verify onboarding without auto-profile creation, 401 auth guard, and 404 isolation."""
    user_a, doc_a = await _create_user_and_doc(db_session, "sp_iso_a@example.com")
    user_b = User(
        email="sp_iso_b@example.com",
        name="Brand New Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    db_session.add(user_b)
    await db_session.commit()

    transport = ASGITransport(app=app)
    # 1. Unauthenticated -> 401
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        assert (await client.get("/api/v1/study-planner/exams")).status_code == 401
        assert (await client.get("/api/v1/study-planner/schedules/active")).status_code == 401
        assert (
            await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={"start_date": "2026-12-05", "end_date": "2026-12-06"},
            )
        ).status_code == 401

    # 2. User A creates exam & schedule
    app.dependency_overrides[get_current_active_user] = lambda: user_a
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            r_ex_a = await client.post(
                "/api/v1/study-planner/exams",
                json={"title": "A Exam", "subject": "Chem", "exam_date": "2026-12-10"},
            )
            assert r_ex_a.status_code == 201
            exam_a_id = r_ex_a.json()["id"]

            r_sch_a = await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={"start_date": "2026-12-05", "end_date": "2026-12-07", "reference_date": "2026-12-05"},
            )
            assert r_sch_a.status_code == 201
            sched_a_id = r_sch_a.json()["id"]
            item_a_id = r_sch_a.json()["days"][0]["items"][0]["id"]
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # 3. User B (brand new, no profile) generates onboarding schedule & attempts cross-user access -> 404
    app.dependency_overrides[get_current_active_user] = lambda: user_b
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            # Foreign doc_a in exam create -> 404
            assert (
                await client.post(
                    "/api/v1/study-planner/exams",
                    json={
                        "title": "Hijack",
                        "subject": "Chem",
                        "exam_date": "2026-12-10",
                        "document_ids": [str(doc_a.id)],
                    },
                )
            ).status_code == 404

            # Foreign exam_a_id in schedule generate -> 404
            assert (
                await client.post(
                    "/api/v1/study-planner/schedules/generate",
                    json={
                        "start_date": "2026-12-05",
                        "end_date": "2026-12-07",
                        "exam_ids": [exam_a_id],
                    },
                )
            ).status_code == 404

            # Foreign exam/schedule/item operations -> 404
            assert (await client.patch(f"/api/v1/study-planner/exams/{exam_a_id}", json={"priority_weight": 1})).status_code == 404
            assert (await client.delete(f"/api/v1/study-planner/exams/{exam_a_id}")).status_code == 404
            assert (await client.get(f"/api/v1/study-planner/schedules/{sched_a_id}")).status_code == 404
            assert (
                await client.patch(
                    f"/api/v1/study-planner/schedules/{sched_a_id}/items/{item_a_id}",
                    json={"status": "completed"},
                )
            ).status_code == 404
            assert (await client.post(f"/api/v1/study-planner/schedules/{sched_a_id}/regenerate")).status_code == 404
            assert (await client.post(f"/api/v1/study-planner/schedules/{sched_a_id}/reschedule-missed")).status_code == 404
            assert (await client.delete(f"/api/v1/study-planner/schedules/{sched_a_id}")).status_code == 404

            # Brand-new User B generates onboarding plan cleanly (defaults to 30 min, upload_document step)
            r_sch_b = await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={"start_date": "2026-12-05", "end_date": "2026-12-06", "reference_date": "2026-12-05"},
            )
            assert r_sch_b.status_code == 201
            b_data = r_sch_b.json()
            assert b_data["daily_minutes_default"] == 30
            assert b_data["days"][0]["items"][0]["action_type"] == "upload_document"

            # Verify item_a_id under User B's own schedule ID -> 404 (schedule_id/item_id consistency)
            assert (
                await client.patch(
                    f"/api/v1/study-planner/schedules/{b_data['id']}/items/{item_a_id}",
                    json={"status": "completed"},
                )
            ).status_code == 404
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)

    # Confirm no StudentLearningProfile row was auto-created for User B
    prof_b = (
        await db_session.execute(
            select(StudentLearningProfile).where(StudentLearningProfile.user_id == user_b.id)
        )
    ).scalar_one_or_none()
    assert prof_b is None


async def test_missed_reschedule_sm2_closure_exam_cutoff_overflow_and_audit(
    db_session: AsyncSession,
):
    """Explicitly verify SM-2 live auto-closure, expired exam auto-skip, exam-date overflow cap,
    rescheduled audit fields (original_date, reschedule_count), and 422 on rescheduled item edits.
    """
    user, doc = await _create_user_and_doc(db_session, "sp_edge@example.com")
    ref_start = date(2026, 12, 1)

    # Weak topic 1 -> matches Expired Exam (exam_date = Dec 2)
    await _create_weak_quiz(db_session, user.id, doc.id, "Acid Base")
    # Weak topic 2 -> matches Active Cutoff Exam (exam_date = Dec 4)
    await _create_weak_quiz(db_session, user.id, doc.id, "Thermodynamics")
    # Weak topic 3 -> non-exam topic (rolls forward cleanly)
    await _create_weak_quiz(db_session, user.id, doc.id, "Lipids")

    # SM-2 overdue deck on Dec 1 -> will be reviewed via SM-2 endpoint before reschedule-missed
    deck, cards = await _create_flashcard_deck(
        db_session,
        user.id,
        doc.id,
        "Edge SM2 Deck",
        "Buffer Systems",
        [
            {
                "status": "learning",
                "review_count": 1,
                "repetitions": 0,
                "interval_days": 1,
                "next_review_at": datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc),
            }
        ],
    )
    await db_session.commit()

    app.dependency_overrides[get_current_active_user] = lambda: user
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            await client.post(
                "/api/v1/study-planner/exams",
                json={"title": "Expired Exam", "subject": "Acid Base", "exam_date": "2026-12-02", "priority_weight": 5},
            )
            r_cut_exam = await client.post(
                "/api/v1/study-planner/exams",
                json={"title": "Cutoff Exam", "subject": "Thermodynamics", "exam_date": "2026-12-04", "priority_weight": 5},
            )
            cut_exam_id = r_cut_exam.json()["id"]

            # Generate Dec 1..Dec 6 with 10 min/day (1 task/day so items land on Dec 1, Dec 2, Dec 3, Dec 4)
            r_gen = await client.post(
                "/api/v1/study-planner/schedules/generate",
                json={
                    "start_date": "2026-12-01",
                    "end_date": "2026-12-06",
                    "daily_minutes_default": 10,
                    "reference_date": "2026-12-01",
                },
            )
            assert r_gen.status_code == 201
            sched_id = r_gen.json()["id"]

            # Review SM-2 card with quality=5 BEFORE rescheduling from Dec 4 -> live_due becomes 0
            assert (
                await client.patch(
                    f"/api/v1/flashcards/{deck.id}/cards/{cards[0].id}/review",
                    json={"quality": 5},
                )
            ).status_code == 200

            # Now move clock to Dec 4 and reschedule missed items from Dec 1..Dec 3:
            # - SM-2 task auto-closes (live_due == 0)
            # - Acid Base task auto-skips (Expired Exam Dec 2 < Dec 4)
            # - Dec 4 is already full (10/10 min), so Cutoff Exam (exam_date Dec 4) cannot roll to Dec 5 -> overflow >= 1
            # - Non-exam task (e.g. Lipids) rolls forward onto Dec 5/Dec 6 with original_date & reschedule_count=1
            r_res = await client.post(
                f"/api/v1/study-planner/schedules/{sched_id}/reschedule-missed",
                json={"reference_date": "2026-12-04"},
            )
            assert r_res.status_code == 200
            res_data = r_res.json()
            assert res_data["expired_skipped_count"] >= 2  # SM-2 auto-closed + Expired Exam auto-skipped
            assert res_data["rescheduled_count"] >= 1 or res_data["unscheduled_overflow_count"] >= 1

            days = {d["plan_date"]: d for d in res_data["schedule"]["days"]}
            # Cutoff Exam tasks never spill past Dec 4
            for d_str in ("2026-12-05", "2026-12-06"):
                assert not any(i["exam_id"] == cut_exam_id for i in days[d_str]["items"])
                assert days[d_str]["planned_minutes"] <= days[d_str]["available_minutes"]

            # Verify audit fields on rolled-forward items & 422 on mutating source 'rescheduled' items
            resched_sources = [
                i
                for d_str in ("2026-12-01", "2026-12-02", "2026-12-03")
                for i in days[d_str]["items"]
                if i["status"] == "rescheduled"
            ]
            rolled_items = [
                i
                for d_str in ("2026-12-04", "2026-12-05", "2026-12-06")
                for i in days[d_str]["items"]
                if i["reschedule_count"] >= 1
            ]
            assert len(resched_sources) == len(rolled_items)
            for rolled in rolled_items:
                assert rolled["original_date"] in ("2026-12-01", "2026-12-02", "2026-12-03")
                assert rolled["reschedule_count"] == 1
            for src in resched_sources:
                r_mut = await client.patch(
                    f"/api/v1/study-planner/schedules/{sched_id}/items/{src['id']}",
                    json={"status": "completed"},
                )
                assert r_mut.status_code == 422
    finally:
        app.dependency_overrides.pop(get_current_active_user, None)
