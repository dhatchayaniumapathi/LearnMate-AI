"""Batched, deterministic Learning Performance Analytics service (Phase 6.1, Option A).

Aggregates student performance across quizzes, SM-2 flashcards, adaptive topics,
learning sessions, notes, documents, and multi-day study schedules with zero new DB
tables and zero Gemini LLM calls.
"""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
import logging
from typing import Dict, List, Optional, Set, Tuple
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.flashcard import Flashcard, FlashcardSet
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.learning_session import LearningMessage, LearningSession
from app.db.models.note import Note
from app.db.models.quiz import Quiz, QuizAttempt
from app.db.models.study_planner import (
    StudySchedule,
    StudyScheduleDay,
    StudyScheduleItem,
)
from app.schemas.adaptive import MasteryLevel
from app.schemas.analytics import (
    AnalyticsDocumentsResponse,
    AnalyticsOverviewResponse,
    AnalyticsTopicsResponse,
    AnalyticsTrendsResponse,
    DailyStudyActivityPoint,
    DocumentAnalyticsItem,
    EaseDistribution,
    EngagementAnalyticsSummary,
    FlashcardSM2AnalyticsSummary,
    PlannerAnalyticsSummary,
    QuizAnalyticsSummary,
    QuizCategoryBreakdown,
    QuizScorePoint,
    SM2ForecastPoint,
    TopicAnalyticsItem,
    TopicMasterySummary,
    validate_analytics_timezone,
)
from app.schemas.flashcard import FlashcardReviewStatus
from app.schemas.learning_profile import LearningDifficulty
from app.schemas.learning_session import LearningMessageRole
from app.schemas.quiz import QuizDifficulty, QuizQuestionType
from app.schemas.study_planner import StudyScheduleItemStatus, StudyScheduleStatus
from app.services.adaptive_service import AdaptiveLearningService
from app.services.learning_profile_service import (
    LearningProfileNotFoundError,
    LearningProfileService,
)

logger = logging.getLogger(__name__)


class AnalyticsServiceError(Exception):
    """Base exception for analytics operations."""
    pass


class AnalyticsDocumentNotFoundError(AnalyticsServiceError):
    """Raised when a requested document_id does not exist or is not owned by the user."""
    pass


@dataclass
class _QuizCategoryAcc:
    attempts_count: int = 0
    questions_answered: int = 0
    questions_correct: int = 0


@dataclass
class _TopicSM2Acc:
    due_cards: int = 0
    overdue_cards: int = 0
    ease_factors: List[float] = field(default_factory=list)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_today(tz: ZoneInfo, reference_date: Optional[date] = None) -> date:
    if reference_date is not None:
        return reference_date
    return datetime.now(timezone.utc).astimezone(tz).date()


def _day_bounds_utc(plan_date: date, tz: ZoneInfo) -> Tuple[datetime, datetime]:
    start_local = datetime.combine(plan_date, time.min, tzinfo=tz)
    end_local = datetime.combine(plan_date, time.max, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _compute_streaks(active_dates: Set[date], today_local: date) -> Tuple[int, int]:
    """Compute (current_streak_days, longest_streak_days) from local calendar dates."""
    valid_dates = sorted(d for d in active_dates if d <= today_local)
    if not valid_dates:
        return 0, 0

    date_set = set(valid_dates)

    # Current streak: anchor at today if active, else yesterday (grace for current day in progress)
    if today_local in date_set:
        cursor = today_local
    elif (today_local - timedelta(days=1)) in date_set:
        cursor = today_local - timedelta(days=1)
    else:
        cursor = None  # type: ignore[assignment]

    current_streak = 0
    if cursor is not None:
        while cursor in date_set:
            current_streak += 1
            cursor = cursor - timedelta(days=1)

    # Longest historical contiguous run
    longest_streak = 1
    run = 1
    for idx in range(1, len(valid_dates)):
        if (valid_dates[idx] - valid_dates[idx - 1]).days == 1:
            run += 1
            if run > longest_streak:
                longest_streak = run
        else:
            run = 1

    return current_streak, longest_streak


class AnalyticsService:
    """Computes tenant-isolated learning performance analytics using batched SQL queries."""

    def __init__(
        self,
        adaptive_service: Optional[AdaptiveLearningService] = None,
        profile_service: Optional[LearningProfileService] = None,
    ) -> None:
        self._adaptive_service = adaptive_service
        self._profile_service = profile_service

    @property
    def adaptive_service(self) -> AdaptiveLearningService:
        if self._adaptive_service is None:
            self._adaptive_service = AdaptiveLearningService()
        return self._adaptive_service

    @property
    def profile_service(self) -> LearningProfileService:
        if self._profile_service is None:
            self._profile_service = LearningProfileService()
        return self._profile_service

    async def _validate_document_ownership(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> None:
        if document_id is None:
            return
        stmt = select(Document.id).where(
            Document.id == document_id,
            Document.user_id == user_id,
        )
        if (await session.execute(stmt)).scalar_one_or_none() is None:
            raise AnalyticsDocumentNotFoundError(
                "Document not found or access is denied."
            )

    async def _load_profile_goal(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> Tuple[bool, int, LearningDifficulty]:
        try:
            profile: StudentLearningProfile = await self.profile_service.get_profile(
                session=session,
                user_id=user_id,
            )
            return (
                True,
                profile.daily_study_goal_minutes,
                LearningDifficulty(profile.preferred_difficulty),
            )
        except LearningProfileNotFoundError:
            return False, 30, LearningDifficulty.INTERMEDIATE

    async def _fetch_quiz_attempts(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> List[QuizAttempt]:
        stmt = (
            select(QuizAttempt)
            .join(Quiz, QuizAttempt.quiz_id == Quiz.id)
            .options(selectinload(QuizAttempt.quiz))
            .where(QuizAttempt.user_id == user_id, Quiz.user_id == user_id)
            .order_by(QuizAttempt.submitted_at.asc())
        )
        if document_id is not None:
            stmt = stmt.where(Quiz.document_id == document_id)
        return list((await session.execute(stmt)).scalars().all())

    async def _fetch_flashcard_sets(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> List[FlashcardSet]:
        stmt = (
            select(FlashcardSet)
            .options(
                selectinload(FlashcardSet.document),
                selectinload(FlashcardSet.cards).selectinload(Flashcard.review),
            )
            .where(FlashcardSet.user_id == user_id)
        )
        if document_id is not None:
            stmt = stmt.where(FlashcardSet.document_id == document_id)
        return list((await session.execute(stmt)).scalars().all())

    async def _fetch_learning_sessions(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> List[LearningSession]:
        stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.user_id == user_id)
        )
        sessions = list((await session.execute(stmt)).scalars().all())
        if document_id is not None:
            doc_str = str(document_id)
            sessions = [
                ls for ls in sessions if ls.document_ids and doc_str in [str(d) for d in ls.document_ids]
            ]
        return sessions

    async def _fetch_note_dates(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> List[datetime]:
        stmt = select(Note.created_at).where(Note.user_id == user_id)
        if document_id is not None:
            stmt = stmt.where(Note.document_id == document_id)
        return list((await session.execute(stmt)).scalars().all())

    async def _fetch_indexed_docs_count(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID],
    ) -> int:
        stmt = (
            select(func.count(Document.id))
            .select_from(Document)
            .join(DocumentIndexState, Document.id == DocumentIndexState.document_id)
            .where(
                Document.user_id == user_id,
                DocumentIndexState.status == "indexed",
                DocumentIndexState.active_version > 0,
            )
        )
        if document_id is not None:
            stmt = stmt.where(Document.id == document_id)
        return int((await session.execute(stmt)).scalar_one())

    async def _fetch_study_schedules(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> List[StudySchedule]:
        stmt = (
            select(StudySchedule)
            .options(selectinload(StudySchedule.days).selectinload(StudyScheduleDay.items))
            .where(StudySchedule.user_id == user_id)
            .order_by(StudySchedule.created_at.desc())
        )
        return list((await session.execute(stmt)).scalars().all())

    # --------------------------------------------------------------------------
    # Public Analytics Endpoints Logic
    # --------------------------------------------------------------------------

    async def get_overview(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        window_days: int = 30,
        timezone_name: str = "UTC",
        document_id: Optional[uuid.UUID] = None,
        reference_date: Optional[date] = None,
    ) -> AnalyticsOverviewResponse:
        """Compute holistic performance KPIs, streaks, SM-2 health, and planner adherence."""
        validate_analytics_timezone(timezone_name)
        tz = ZoneInfo(timezone_name)
        today_local = _resolve_today(tz, reference_date)
        await self._validate_document_ownership(session, user_id, document_id)

        profile_found, daily_goal, preferred_diff = await self._load_profile_goal(session, user_id)

        window_start_local = today_local - timedelta(days=window_days - 1)
        half = max(1, window_days // 2)
        recent_start_local = today_local - timedelta(days=half - 1)

        # Batched queries (all strictly scoped to user_id)
        attempts = await self._fetch_quiz_attempts(session, user_id, document_id)
        fc_sets = await self._fetch_flashcard_sets(session, user_id, document_id)
        learning_sessions = await self._fetch_learning_sessions(session, user_id, document_id)
        note_dates = await self._fetch_note_dates(session, user_id, document_id)
        indexed_docs_count = await self._fetch_indexed_docs_count(session, user_id, document_id)
        schedules = await self._fetch_study_schedules(session, user_id)

        all_topics, _, _, _, _, _ = await self.adaptive_service._aggregate_topic_performance(
            session=session,
            user_id=user_id,
            preferred_difficulty=preferred_diff,
            document_id=document_id,
        )

        # 1. Quiz Analytics + Accuracy Delta
        active_dates: Set[date] = set()
        total_q_answered = 0
        total_q_correct = 0
        attempts_in_window = 0
        recent_answered = 0
        recent_correct = 0
        prior_answered = 0
        prior_correct = 0
        by_diff: Dict[str, _QuizCategoryAcc] = defaultdict(_QuizCategoryAcc)
        by_type: Dict[str, _QuizCategoryAcc] = defaultdict(_QuizCategoryAcc)

        for att in attempts:
            sub_local = _as_utc(att.submitted_at).astimezone(tz).date()
            active_dates.add(sub_local)
            total_q_answered += att.total_questions
            total_q_correct += att.score

            if window_start_local <= sub_local <= today_local:
                attempts_in_window += 1
                if sub_local >= recent_start_local:
                    recent_answered += att.total_questions
                    recent_correct += att.score
                else:
                    prior_answered += att.total_questions
                    prior_correct += att.score

            quiz = att.__dict__.get("quiz")
            if quiz is not None:
                d_acc = by_diff[quiz.difficulty]
                d_acc.attempts_count += 1
                d_acc.questions_answered += att.total_questions
                d_acc.questions_correct += att.score

                t_acc = by_type[quiz.question_type]
                t_acc.attempts_count += 1
                t_acc.questions_answered += att.total_questions
                t_acc.questions_correct += att.score

        overall_accuracy = (
            round((total_q_correct / total_q_answered) * 100.0, 2)
            if total_q_answered > 0
            else None
        )
        recent_accuracy = (
            round((recent_correct / recent_answered) * 100.0, 2)
            if recent_answered > 0
            else None
        )
        accuracy_delta: Optional[float] = None
        if recent_answered > 0 and prior_answered > 0:
            prior_accuracy = round((prior_correct / prior_answered) * 100.0, 2)
            assert recent_accuracy is not None
            accuracy_delta = round(recent_accuracy - prior_accuracy, 2)

        def _serialize_breakdown(
            raw: Dict[str, _QuizCategoryAcc],
            order: Tuple[str, ...],
        ) -> List[QuizCategoryBreakdown]:
            out: List[QuizCategoryBreakdown] = []
            for key in order:
                if key in raw:
                    acc = raw[key]
                    pct = round((acc.questions_correct / acc.questions_answered) * 100.0, 2)
                    out.append(
                        QuizCategoryBreakdown(
                            category=key,
                            attempts_count=acc.attempts_count,
                            questions_answered=acc.questions_answered,
                            questions_correct=acc.questions_correct,
                            accuracy_percentage=pct,
                        )
                    )
            return out

        quiz_summary = QuizAnalyticsSummary(
            total_attempts=len(attempts),
            attempts_in_window=attempts_in_window,
            questions_answered=total_q_answered,
            questions_correct=total_q_correct,
            overall_accuracy=overall_accuracy,
            recent_accuracy=recent_accuracy,
            accuracy_delta=accuracy_delta,
            by_difficulty=_serialize_breakdown(by_diff, ("easy", "medium", "hard")),
            by_question_type=_serialize_breakdown(by_type, ("mcq", "true_false", "short_answer")),
        )

        # 2. Flashcard & SM-2 Health
        today_start_utc, today_end_utc = _day_bounds_utc(today_local, tz)
        total_cards = 0
        new_cards = 0
        learning_cards = 0
        known_cards = 0
        due_now = 0
        overdue_now = 0
        ef_values: List[float] = []
        interval_values: List[int] = []
        ease_hard = 0
        ease_mod = 0
        ease_easy = 0

        for fc_set in fc_sets:
            for card in fc_set.cards:
                total_cards += 1
                rev = card.__dict__.get("review")
                if rev is None:
                    new_cards += 1
                    due_now += 1
                    continue

                if rev.last_reviewed_at is not None:
                    active_dates.add(_as_utc(rev.last_reviewed_at).astimezone(tz).date())

                if rev.status == FlashcardReviewStatus.NEW.value:
                    new_cards += 1
                elif rev.status == FlashcardReviewStatus.LEARNING.value:
                    learning_cards += 1
                elif rev.status == FlashcardReviewStatus.KNOWN.value:
                    known_cards += 1

                if rev.review_count > 0:
                    ef_values.append(float(rev.ease_factor))
                    interval_values.append(int(rev.interval_days))
                    if rev.ease_factor < 1.8:
                        ease_hard += 1
                    elif rev.ease_factor < 2.4:
                        ease_mod += 1
                    else:
                        ease_easy += 1

                if rev.next_review_at is None:
                    if rev.status != FlashcardReviewStatus.KNOWN.value:
                        due_now += 1
                else:
                    next_utc = _as_utc(rev.next_review_at)
                    if next_utc <= today_end_utc:
                        due_now += 1
                    if next_utc < today_start_utc:
                        overdue_now += 1

        flashcard_sm2_summary = FlashcardSM2AnalyticsSummary(
            total_cards=total_cards,
            new_cards=new_cards,
            learning_cards=learning_cards,
            known_cards=known_cards,
            known_rate_pct=round((known_cards / total_cards) * 100.0, 2) if total_cards > 0 else 0.0,
            due_now=due_now,
            overdue_now=overdue_now,
            average_ease_factor=round(sum(ef_values) / len(ef_values), 2) if ef_values else None,
            average_interval_days=round(sum(interval_values) / len(interval_values), 2) if interval_values else None,
            ease_distribution=EaseDistribution(hard=ease_hard, moderate=ease_mod, easy=ease_easy),
        )

        # 3. Topic Mastery Summary
        topic_summary = TopicMasterySummary(
            total_topics=len(all_topics),
            weak_count=sum(1 for t in all_topics if t.mastery_level == MasteryLevel.WEAK),
            moderate_count=sum(1 for t in all_topics if t.mastery_level == MasteryLevel.MODERATE),
            strong_count=sum(1 for t in all_topics if t.mastery_level == MasteryLevel.STRONG),
        )

        # 4. Tutor, Notes & Completed Planner Activity Dates
        tutor_questions_count = 0
        tutor_replies_count = 0
        insufficient_context_count = 0
        for ls in learning_sessions:
            for msg in ls.messages:
                if msg.role == LearningMessageRole.STUDENT.value:
                    tutor_questions_count += 1
                    active_dates.add(_as_utc(msg.created_at).astimezone(tz).date())
                elif msg.role == LearningMessageRole.TUTOR.value:
                    tutor_replies_count += 1
                    if msg.context_found is False:
                        insufficient_context_count += 1

        for ndt in note_dates:
            active_dates.add(_as_utc(ndt).astimezone(tz).date())

        planner_completed_by_date: Dict[date, int] = defaultdict(int)
        for sched in schedules:
            for day in sched.days:
                for item in day.items:
                    if document_id is not None and item.document_id != document_id:
                        continue
                    if item.status == StudyScheduleItemStatus.COMPLETED.value and item.completed_at is not None:
                        comp_local = _as_utc(item.completed_at).astimezone(tz).date()
                        active_dates.add(comp_local)
                        planner_completed_by_date[comp_local] += item.estimated_minutes

        # 5. Study Planner Adherence (primary schedule: active or most recent)
        active_sched = next(
            (s for s in schedules if s.status == StudyScheduleStatus.ACTIVE.value),
            None,
        )
        primary_sched = active_sched or (schedules[0] if schedules else None)
        planned_in_win = 0
        completed_in_win = 0
        completed_items_in_win = 0
        skipped_items_in_win = 0
        missed_items_count = 0

        if primary_sched is not None:
            for day in primary_sched.days:
                in_win = window_start_local <= day.plan_date <= today_local
                for item in day.items:
                    if document_id is not None and item.document_id != document_id:
                        continue
                    if day.plan_date < today_local and item.status == StudyScheduleItemStatus.PENDING.value:
                        missed_items_count += 1
                    if in_win:
                        if item.status in (
                            StudyScheduleItemStatus.PENDING.value,
                            StudyScheduleItemStatus.COMPLETED.value,
                        ):
                            planned_in_win += item.estimated_minutes
                        if item.status == StudyScheduleItemStatus.COMPLETED.value:
                            completed_in_win += item.estimated_minutes
                            completed_items_in_win += 1
                        elif item.status == StudyScheduleItemStatus.SKIPPED.value:
                            skipped_items_in_win += 1

        adherence_pct = (
            round(min(100.0, (completed_in_win / planned_in_win) * 100.0), 2)
            if planned_in_win > 0
            else None
        )
        planner_summary = PlannerAnalyticsSummary(
            active_schedule_id=active_sched.id if active_sched is not None else None,
            total_schedules=len(schedules),
            planned_minutes_in_window=planned_in_win,
            completed_minutes_in_window=completed_in_win,
            adherence_percentage=adherence_pct,
            completed_items_in_window=completed_items_in_win,
            skipped_items_in_window=skipped_items_in_win,
            missed_items_count=missed_items_count,
        )

        # 6. Streaks & Engagement Summary
        current_streak, longest_streak = _compute_streaks(active_dates, today_local)
        active_in_window = sum(
            1 for d in active_dates if window_start_local <= d <= today_local
        )
        goal_hit_days = sum(
            1
            for d, mins in planner_completed_by_date.items()
            if window_start_local <= d <= today_local and mins >= daily_goal
        )
        insufficient_rate = (
            round((insufficient_context_count / tutor_replies_count) * 100.0, 2)
            if tutor_replies_count > 0
            else None
        )

        engagement_summary = EngagementAnalyticsSummary(
            current_streak_days=current_streak,
            longest_streak_days=longest_streak,
            active_days_in_window=active_in_window,
            goal_hit_days_in_window=goal_hit_days,
            tutor_sessions_count=len(learning_sessions),
            tutor_questions_count=tutor_questions_count,
            insufficient_context_count=insufficient_context_count,
            insufficient_context_rate_pct=insufficient_rate,
            notes_count=len(note_dates),
            documents_indexed_count=indexed_docs_count,
        )

        return AnalyticsOverviewResponse(
            window_days=window_days,
            timezone_name=timezone_name,
            reference_date=today_local,
            document_id=document_id,
            profile_found=profile_found,
            daily_study_goal_minutes=daily_goal,
            quiz_summary=quiz_summary,
            flashcard_sm2_summary=flashcard_sm2_summary,
            topic_summary=topic_summary,
            engagement_summary=engagement_summary,
            planner_summary=planner_summary,
        )

    async def get_trends(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        window_days: int = 30,
        timezone_name: str = "UTC",
        document_id: Optional[uuid.UUID] = None,
        reference_date: Optional[date] = None,
    ) -> AnalyticsTrendsResponse:
        """Compute dense daily activity series, quiz score timeline, and 7-day SM-2 forecast."""
        validate_analytics_timezone(timezone_name)
        tz = ZoneInfo(timezone_name)
        today_local = _resolve_today(tz, reference_date)
        window_start_local = today_local - timedelta(days=window_days - 1)
        await self._validate_document_ownership(session, user_id, document_id)

        attempts = await self._fetch_quiz_attempts(session, user_id, document_id)
        fc_sets = await self._fetch_flashcard_sets(session, user_id, document_id)
        learning_sessions = await self._fetch_learning_sessions(session, user_id, document_id)
        note_dates = await self._fetch_note_dates(session, user_id, document_id)
        schedules = await self._fetch_study_schedules(session, user_id)

        # Daily buckets
        quiz_pct_by_date: Dict[date, List[float]] = defaultdict(list)
        tutor_q_by_date: Dict[date, int] = defaultdict(int)
        cards_rev_by_date: Dict[date, int] = defaultdict(int)
        notes_by_date: Dict[date, int] = defaultdict(int)
        planner_mins_by_date: Dict[date, int] = defaultdict(int)
        quiz_score_history: List[QuizScorePoint] = []

        for att in attempts:
            sub_local = _as_utc(att.submitted_at).astimezone(tz).date()
            if window_start_local <= sub_local <= today_local:
                quiz_pct_by_date[sub_local].append(att.percentage)
                quiz = att.__dict__.get("quiz")
                if quiz is not None:
                    quiz_score_history.append(
                        QuizScorePoint(
                            attempt_id=att.id,
                            quiz_id=att.quiz_id,
                            quiz_title=quiz.title,
                            topic=quiz.topic,
                            difficulty=QuizDifficulty(quiz.difficulty),
                            question_type=QuizQuestionType(quiz.question_type),
                            score=att.score,
                            total_questions=att.total_questions,
                            percentage=att.percentage,
                            submitted_at=att.submitted_at,
                        )
                    )

        for ls in learning_sessions:
            for msg in ls.messages:
                if msg.role == LearningMessageRole.STUDENT.value:
                    m_local = _as_utc(msg.created_at).astimezone(tz).date()
                    if window_start_local <= m_local <= today_local:
                        tutor_q_by_date[m_local] += 1

        for ndt in note_dates:
            n_local = _as_utc(ndt).astimezone(tz).date()
            if window_start_local <= n_local <= today_local:
                notes_by_date[n_local] += 1

        for sched in schedules:
            for day in sched.days:
                for item in day.items:
                    if document_id is not None and item.document_id != document_id:
                        continue
                    if item.status == StudyScheduleItemStatus.COMPLETED.value and item.completed_at is not None:
                        c_local = _as_utc(item.completed_at).astimezone(tz).date()
                        if window_start_local <= c_local <= today_local:
                            planner_mins_by_date[c_local] += item.estimated_minutes

        # Flashcard last-reviewed dates + 7-day SM-2 upcoming forecast
        forecast_end = today_local + timedelta(days=6)
        overdue_or_new_count = 0
        scheduled_by_date: Dict[date, int] = defaultdict(int)

        for fc_set in fc_sets:
            for card in fc_set.cards:
                rev = card.__dict__.get("review")
                if rev is None:
                    overdue_or_new_count += 1
                    continue

                if rev.last_reviewed_at is not None:
                    r_local = _as_utc(rev.last_reviewed_at).astimezone(tz).date()
                    if window_start_local <= r_local <= today_local:
                        cards_rev_by_date[r_local] += 1

                if rev.next_review_at is None:
                    if rev.status != FlashcardReviewStatus.KNOWN.value:
                        overdue_or_new_count += 1
                else:
                    next_local = _as_utc(rev.next_review_at).astimezone(tz).date()
                    if next_local < today_local:
                        overdue_or_new_count += 1
                    elif today_local <= next_local <= forecast_end:
                        scheduled_by_date[next_local] += 1

        daily_activity: List[DailyStudyActivityPoint] = []
        for offset in range(window_days):
            d = window_start_local + timedelta(days=offset)
            q_scores = quiz_pct_by_date.get(d, [])
            tq = tutor_q_by_date.get(d, 0)
            cr = cards_rev_by_date.get(d, 0)
            nc = notes_by_date.get(d, 0)
            pm = planner_mins_by_date.get(d, 0)
            is_active = bool(q_scores or tq or cr or nc or pm)
            daily_activity.append(
                DailyStudyActivityPoint(
                    activity_date=d,
                    quiz_attempts_count=len(q_scores),
                    avg_quiz_percentage=round(sum(q_scores) / len(q_scores), 2) if q_scores else None,
                    tutor_questions_count=tq,
                    cards_last_reviewed_count=cr,
                    notes_created_count=nc,
                    planner_completed_minutes=pm,
                    is_active_day=is_active,
                )
            )

        upcoming_forecast: List[SM2ForecastPoint] = []
        for offset in range(7):
            f_date = today_local + timedelta(days=offset)
            if offset == 0:
                upcoming_forecast.append(
                    SM2ForecastPoint(
                        forecast_date=f_date,
                        due_count=overdue_or_new_count + scheduled_by_date.get(f_date, 0),
                        overdue_carried_count=overdue_or_new_count,
                    )
                )
            else:
                upcoming_forecast.append(
                    SM2ForecastPoint(
                        forecast_date=f_date,
                        due_count=scheduled_by_date.get(f_date, 0),
                        overdue_carried_count=0,
                    )
                )

        return AnalyticsTrendsResponse(
            window_days=window_days,
            timezone_name=timezone_name,
            start_date=window_start_local,
            end_date=today_local,
            document_id=document_id,
            daily_activity=daily_activity,
            quiz_score_history=quiz_score_history,
            upcoming_sm2_forecast=upcoming_forecast,
        )

    async def get_topics(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID] = None,
        limit: int = 20,
        timezone_name: str = "UTC",
        reference_date: Optional[date] = None,
    ) -> AnalyticsTopicsResponse:
        """Return topic mastery analytics enriched with SM-2 due/overdue and ease metrics."""
        validate_analytics_timezone(timezone_name)
        tz = ZoneInfo(timezone_name)
        today_local = _resolve_today(tz, reference_date)
        today_start_utc, today_end_utc = _day_bounds_utc(today_local, tz)
        await self._validate_document_ownership(session, user_id, document_id)

        _, _, preferred_diff = await self._load_profile_goal(session, user_id)
        all_topics, _, _, _, _, _ = await self.adaptive_service._aggregate_topic_performance(
            session=session,
            user_id=user_id,
            preferred_difficulty=preferred_diff,
            document_id=document_id,
        )

        # Compute SM-2 metrics per normalized topic using identical fallback rules
        fc_sets = await self._fetch_flashcard_sets(session, user_id, document_id)
        sm2_by_topic: Dict[str, _TopicSM2Acc] = defaultdict(_TopicSM2Acc)

        for fc_set in fc_sets:
            resolved = self.adaptive_service._resolve_flashcard_topic(fc_set)
            if resolved is None:
                continue
            t_key, _, _ = resolved
            acc = sm2_by_topic[t_key]
            for card in fc_set.cards:
                rev = card.__dict__.get("review")
                if rev is None:
                    acc.due_cards += 1
                    continue
                if rev.review_count > 0:
                    acc.ease_factors.append(float(rev.ease_factor))
                if rev.next_review_at is None:
                    if rev.status != FlashcardReviewStatus.KNOWN.value:
                        acc.due_cards += 1
                else:
                    next_utc = _as_utc(rev.next_review_at)
                    if next_utc <= today_end_utc:
                        acc.due_cards += 1
                    if next_utc < today_start_utc:
                        acc.overdue_cards += 1

        enriched: List[TopicAnalyticsItem] = []
        for item in all_topics[:limit]:
            t_norm = item.topic.strip().casefold()
            sm2 = sm2_by_topic.get(t_norm)
            avg_ef = (
                round(sum(sm2.ease_factors) / len(sm2.ease_factors), 2)
                if sm2 is not None and sm2.ease_factors
                else None
            )
            enriched.append(
                TopicAnalyticsItem(
                    **item.model_dump(),
                    mastery_percentage=round((1.0 - item.weakness_score) * 100.0, 2),
                    due_cards=sm2.due_cards if sm2 is not None else 0,
                    overdue_cards=sm2.overdue_cards if sm2 is not None else 0,
                    avg_ease_factor=avg_ef,
                )
            )

        return AnalyticsTopicsResponse(
            document_id=document_id,
            total_topics=len(all_topics),
            topics=enriched,
        )

    async def get_documents(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> AnalyticsDocumentsResponse:
        """Compute per-document study coverage and mastery using fixed batched queries."""
        doc_stmt = (
            select(Document)
            .options(selectinload(Document.index_state))
            .where(Document.user_id == user_id)
            .order_by(Document.created_at.desc())
        )
        docs = list((await session.execute(doc_stmt)).scalars().all())
        if not docs:
            return AnalyticsDocumentsResponse(total_documents=0, documents=[])

        # Fixed batched queries across user's documents
        note_rows = (
            await session.execute(
                select(Note.document_id, func.count(Note.id), func.max(Note.created_at))
                .where(Note.user_id == user_id)
                .group_by(Note.document_id)
            )
        ).all()
        notes_by_doc: Dict[uuid.UUID, Tuple[int, Optional[datetime]]] = {
            r[0]: (int(r[1]), r[2]) for r in note_rows
        }

        quizzes_stmt = (
            select(Quiz)
            .options(selectinload(Quiz.attempts))
            .where(Quiz.user_id == user_id)
        )
        quizzes = list((await session.execute(quizzes_stmt)).scalars().all())

        quiz_count_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        attempts_count_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        quiz_correct_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        quiz_total_q_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        last_act_by_doc: Dict[uuid.UUID, datetime] = {}

        def _touch(doc_id: uuid.UUID, dt: Optional[datetime]) -> None:
            if dt is None:
                return
            norm = _as_utc(dt)
            prev = last_act_by_doc.get(doc_id)
            if prev is None or norm > prev:
                last_act_by_doc[doc_id] = norm

        for d_id, (_, max_dt) in notes_by_doc.items():
            _touch(d_id, max_dt)

        for q in quizzes:
            quiz_count_by_doc[q.document_id] += 1
            _touch(q.document_id, q.created_at)
            for att in q.attempts:
                attempts_count_by_doc[q.document_id] += 1
                quiz_correct_by_doc[q.document_id] += att.score
                quiz_total_q_by_doc[q.document_id] += att.total_questions
                _touch(q.document_id, att.submitted_at)

        fc_sets = await self._fetch_flashcard_sets(session, user_id, document_id=None)
        fc_sets_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        fc_total_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        fc_known_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        fc_due_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        now_utc = datetime.now(timezone.utc)

        for fc_set in fc_sets:
            if fc_set.document_id is None:
                continue
            d_id = fc_set.document_id
            fc_sets_by_doc[d_id] += 1
            _touch(d_id, fc_set.created_at)
            for card in fc_set.cards:
                fc_total_by_doc[d_id] += 1
                rev = card.__dict__.get("review")
                if rev is None:
                    fc_due_by_doc[d_id] += 1
                    continue
                _touch(d_id, rev.last_reviewed_at)
                if rev.status == FlashcardReviewStatus.KNOWN.value:
                    fc_known_by_doc[d_id] += 1
                if rev.next_review_at is None:
                    if rev.status != FlashcardReviewStatus.KNOWN.value:
                        fc_due_by_doc[d_id] += 1
                elif _as_utc(rev.next_review_at) <= now_utc:
                    fc_due_by_doc[d_id] += 1

        sess_rows = (
            await session.execute(
                select(LearningSession.document_ids, LearningSession.updated_at)
                .where(LearningSession.user_id == user_id)
            )
        ).all()
        sess_count_by_doc: Dict[uuid.UUID, int] = defaultdict(int)
        for doc_ids_list, updated_at in sess_rows:
            for raw_id in (doc_ids_list or []):
                try:
                    d_uuid = uuid.UUID(str(raw_id))
                    sess_count_by_doc[d_uuid] += 1
                    _touch(d_uuid, updated_at)
                except ValueError:
                    continue

        items: List[DocumentAnalyticsItem] = []
        for doc in docs:
            idx_state = doc.__dict__.get("index_state")
            idx_status = idx_state.status if idx_state is not None else "idle"
            total_chunks = idx_state.total_chunks if idx_state is not None else 0

            notes_cnt = notes_by_doc.get(doc.id, (0, None))[0]
            q_cnt = quiz_count_by_doc.get(doc.id, 0)
            att_cnt = attempts_count_by_doc.get(doc.id, 0)
            q_total = quiz_total_q_by_doc.get(doc.id, 0)
            q_corr = quiz_correct_by_doc.get(doc.id, 0)
            avg_q_pct = round((q_corr / q_total) * 100.0, 2) if q_total > 0 else None

            fc_sets_cnt = fc_sets_by_doc.get(doc.id, 0)
            fc_tot = fc_total_by_doc.get(doc.id, 0)
            fc_known = fc_known_by_doc.get(doc.id, 0)
            fc_mastery_pct = round((fc_known / fc_tot) * 100.0, 2) if fc_tot > 0 else None

            items.append(
                DocumentAnalyticsItem(
                    document_id=doc.id,
                    filename=doc.original_filename,
                    file_type=doc.file_type,
                    processing_status=doc.processing_status,
                    index_status=idx_status,
                    total_chunks=total_chunks,
                    notes_count=notes_cnt,
                    quizzes_count=q_cnt,
                    quiz_attempts_count=att_cnt,
                    avg_quiz_percentage=avg_q_pct,
                    flashcard_sets_count=fc_sets_cnt,
                    total_flashcards=fc_tot,
                    known_flashcards=fc_known,
                    flashcard_mastery_pct=fc_mastery_pct,
                    due_flashcards=fc_due_by_doc.get(doc.id, 0),
                    tutor_sessions_count=sess_count_by_doc.get(doc.id, 0),
                    last_activity_at=last_act_by_doc.get(doc.id),
                )
            )

        return AnalyticsDocumentsResponse(total_documents=len(items), documents=items)
