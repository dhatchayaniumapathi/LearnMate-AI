"""Deterministic, persistent Dynamic Multi-Day Study Planner service.

Phase 5.7: Multi-day exam-aware, SM-2-integrated adaptive study scheduler.
Reuses StudentLearningProfile (5.1), AdaptiveLearningService (5.3),
RecommendationsService (5.5), and SM-2 FlashcardReview scheduling (5.6).
Zero Gemini LLM calls; all timestamps persisted in UTC.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.document import Document
from app.db.models.flashcard import Flashcard, FlashcardSet
from app.db.models.learning_session import LearningSession
from app.db.models.quiz import Quiz
from app.db.models.study_planner import (
    StudyExam,
    StudySchedule,
    StudyScheduleDay,
    StudyScheduleItem,
)
from app.schemas.adaptive import MasteryLevel
from app.schemas.flashcard import FlashcardReviewStatus
from app.schemas.quiz import QuizDifficulty
from app.schemas.recommendations import NextStepActionType, RecommendationPriority
from app.schemas.study_planner import (
    MissedRescheduleResponse,
    StudyExamCreateRequest,
    StudyExamResponse,
    StudyExamUpdateRequest,
    StudyPlannerActionType,
    StudyScheduleDayResponse,
    StudyScheduleGenerateRequest,
    StudyScheduleItemResponse,
    StudyScheduleItemStatus,
    StudyScheduleItemUpdateRequest,
    StudyScheduleRegenerateRequest,
    StudyScheduleRescheduleRequest,
    StudyScheduleResponse,
    StudyScheduleStatus,
    StudyScheduleSummaryResponse,
    VALID_WEEKDAYS,
)
from app.services.adaptive_service import _normalize_topic_label
from app.services.recommendations_service import (
    RecommendationsService,
    _ProfileSnapshot,
    _StudySignals,
)

logger = logging.getLogger(__name__)


class StudyPlannerError(Exception):
    """Base exception for study planner operations."""
    pass


class StudyExamNotFoundError(StudyPlannerError):
    """Raised when an exam target does not exist or is not owned by the user."""
    pass


class StudyScheduleNotFoundError(StudyPlannerError):
    """Raised when a study schedule does not exist or is not owned by the user."""
    pass


class StudyScheduleItemNotFoundError(StudyPlannerError):
    """Raised when a scheduled item does not exist within the user's schedule."""
    pass


class StudyPlannerResourceNotFoundError(StudyPlannerError):
    """Raised when a referenced document, exam, or resource does not exist or is foreign."""
    pass


class StudyPlannerValidationError(StudyPlannerError):
    """Raised when a requested schedule state transition or capacity update is invalid."""
    pass


@dataclass
class _SM2Bucket:
    fc_set: FlashcardSet
    due_card_count: int = 0
    has_overdue: bool = False
    has_repeated_struggle: bool = False


@dataclass
class _PlannedCandidate:
    action_type: StudyPlannerActionType
    title: str
    reason: str
    priority_score: float
    estimated_minutes: int
    topic: Optional[str] = None
    exam_id: Optional[uuid.UUID] = None
    max_date: Optional[date] = None
    exam_days_remaining: Optional[int] = None
    document_id: Optional[uuid.UUID] = None
    quiz_id: Optional[uuid.UUID] = None
    flashcard_set_id: Optional[uuid.UUID] = None
    learning_session_id: Optional[uuid.UUID] = None
    target_endpoint: str = ""
    suggested_payload: Dict[str, Any] = field(default_factory=dict)
    is_sm2_urgent: bool = False
    pinned_date: Optional[date] = None

    def dedup_signature(self) -> Tuple[str, str, str, str, str, str]:
        t_norm = _normalize_topic_label(self.topic)
        t_key = t_norm[0] if t_norm else ""
        return (
            self.action_type.value,
            t_key,
            str(self.document_id or ""),
            str(self.quiz_id or ""),
            str(self.flashcard_set_id or ""),
            str(self.learning_session_id or ""),
        )


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _resolve_today(timezone_name: str, reference_date: Optional[date] = None) -> date:
    if reference_date is not None:
        return reference_date
    return datetime.now(timezone.utc).astimezone(ZoneInfo(timezone_name)).date()


def _day_bounds_utc(plan_date: date, timezone_name: str) -> Tuple[datetime, datetime]:
    tz = ZoneInfo(timezone_name)
    start_local = datetime.combine(plan_date, time.min, tzinfo=tz)
    end_local = datetime.combine(plan_date, time.max, tzinfo=tz)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _classify_priority(score: float) -> RecommendationPriority:
    if score >= 70.0:
        return RecommendationPriority.HIGH
    if score >= 50.0:
        return RecommendationPriority.MEDIUM
    return RecommendationPriority.LOW


class StudyPlannerService:
    """Manages exam targets, persistent multi-day schedules, SM-2 review projection, and rescheduling."""

    MAX_EXAM_URGENCY_BONUS: float = 20.0

    def __init__(
        self,
        recommendations_service: Optional[RecommendationsService] = None,
    ) -> None:
        self._recommendations_service = recommendations_service

    @property
    def recommendations_service(self) -> RecommendationsService:
        if self._recommendations_service is None:
            self._recommendations_service = RecommendationsService()
        return self._recommendations_service

    # --------------------------------------------------------------------------
    # Ownership Validation Helpers
    # --------------------------------------------------------------------------

    async def _validate_owned_documents(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_ids: Optional[Sequence[uuid.UUID]],
    ) -> None:
        if not document_ids:
            return
        unique_ids = list(set(document_ids))
        stmt = select(Document.id).where(
            Document.user_id == user_id,
            Document.id.in_(unique_ids),
        )
        owned = set((await session.execute(stmt)).scalars().all())
        if set(unique_ids) - owned:
            raise StudyPlannerResourceNotFoundError(
                "One or more specified documents were not found or access is denied."
            )

    async def _load_exams_for_user(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        exam_ids: Optional[Sequence[uuid.UUID]] = None,
    ) -> List[StudyExam]:
        if exam_ids is not None:
            unique_ids = list(set(exam_ids))
            if not unique_ids:
                return []
            stmt = (
                select(StudyExam)
                .where(StudyExam.user_id == user_id, StudyExam.id.in_(unique_ids))
                .order_by(StudyExam.exam_date.asc(), StudyExam.priority_weight.desc())
            )
            exams = list((await session.execute(stmt)).scalars().all())
            if len(exams) != len(unique_ids):
                raise StudyPlannerResourceNotFoundError(
                    "One or more specified exams were not found or access is denied."
                )
            return [e for e in exams if not e.is_archived]

        stmt = (
            select(StudyExam)
            .where(StudyExam.user_id == user_id, StudyExam.is_archived.is_(False))
            .order_by(StudyExam.exam_date.asc(), StudyExam.priority_weight.desc())
        )
        return list((await session.execute(stmt)).scalars().all())

    # --------------------------------------------------------------------------
    # Exam Target CRUD
    # --------------------------------------------------------------------------

    def _serialize_exam(self, exam: StudyExam) -> StudyExamResponse:
        parsed_docs = (
            [uuid.UUID(str(d)) for d in exam.document_ids]
            if exam.document_ids is not None
            else None
        )
        return StudyExamResponse(
            id=exam.id,
            user_id=exam.user_id,
            title=exam.title,
            subject=exam.subject,
            exam_date=exam.exam_date,
            priority_weight=exam.priority_weight,
            document_ids=parsed_docs,
            topics=list(exam.topics or []),
            is_archived=exam.is_archived,
            created_at=exam.created_at,
            updated_at=exam.updated_at,
        )

    async def create_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        data: StudyExamCreateRequest,
    ) -> StudyExamResponse:
        await self._validate_owned_documents(session, user_id, data.document_ids)
        exam = StudyExam(
            user_id=user_id,
            title=data.title,
            subject=data.subject,
            exam_date=data.exam_date,
            priority_weight=data.priority_weight,
            document_ids=[str(d) for d in data.document_ids] if data.document_ids else None,
            topics=list(data.topics),
            is_archived=False,
        )
        session.add(exam)
        await session.commit()
        await session.refresh(exam)
        return self._serialize_exam(exam)

    async def list_exams(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        include_archived: bool = False,
    ) -> List[StudyExamResponse]:
        filters = [StudyExam.user_id == user_id]
        if not include_archived:
            filters.append(StudyExam.is_archived.is_(False))
        stmt = (
            select(StudyExam)
            .where(*filters)
            .order_by(StudyExam.exam_date.asc(), StudyExam.priority_weight.desc(), StudyExam.created_at.asc())
        )
        exams = list((await session.execute(stmt)).scalars().all())
        return [self._serialize_exam(e) for e in exams]

    async def update_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        exam_id: uuid.UUID,
        data: StudyExamUpdateRequest,
    ) -> StudyExamResponse:
        stmt = select(StudyExam).where(StudyExam.id == exam_id, StudyExam.user_id == user_id)
        exam = (await session.execute(stmt)).scalar_one_or_none()
        if exam is None:
            raise StudyExamNotFoundError("Exam target not found.")

        fields = data.model_fields_set
        if "document_ids" in fields:
            await self._validate_owned_documents(session, user_id, data.document_ids)
            exam.document_ids = [str(d) for d in data.document_ids] if data.document_ids else None
        if "title" in fields and data.title is not None:
            exam.title = data.title
        if "subject" in fields and data.subject is not None:
            exam.subject = data.subject
        if "exam_date" in fields and data.exam_date is not None:
            exam.exam_date = data.exam_date
        if "priority_weight" in fields and data.priority_weight is not None:
            exam.priority_weight = data.priority_weight
        if "topics" in fields and data.topics is not None:
            exam.topics = list(data.topics)
        if "is_archived" in fields and data.is_archived is not None:
            exam.is_archived = data.is_archived

        exam.updated_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(exam)
        return self._serialize_exam(exam)

    async def delete_exam(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        exam_id: uuid.UUID,
    ) -> None:
        stmt = select(StudyExam).where(StudyExam.id == exam_id, StudyExam.user_id == user_id)
        exam = (await session.execute(stmt)).scalar_one_or_none()
        if exam is None:
            raise StudyExamNotFoundError("Exam target not found.")
        await session.delete(exam)
        await session.commit()

    # --------------------------------------------------------------------------
    # Deterministic Scoring, SM-2 Projection & Time Accounting
    # --------------------------------------------------------------------------

    def _minutes_for_date(
        self,
        plan_date: date,
        daily_default: int,
        overrides: Optional[Dict[str, int]],
    ) -> int:
        if overrides:
            key = VALID_WEEKDAYS[plan_date.weekday()]
            if key in overrides:
                return overrides[key]
        return daily_default

    def _compute_exam_match(
        self,
        topic: Optional[str],
        document_id: Optional[uuid.UUID],
        exams: Sequence[StudyExam],
        reference_date: date,
    ) -> Tuple[Optional[StudyExam], float, Optional[int]]:
        """Compute explicit bounded exam urgency bonus in [0.0, 20.0].

        Formula:
            urgency_factor = 1.0 / (1.0 + (days_until_exam / 7.0))  in (0.0, 1.0]
            weight_factor  = priority_weight / 5.0                  in [0.2, 1.0]
            exam_boost     = round(20.0 * weight_factor * urgency_factor, 2)
        """
        topic_cf = topic.strip().casefold() if topic and len(topic.strip()) >= 3 else None
        best_exam: Optional[StudyExam] = None
        best_boost = 0.0
        best_days: Optional[int] = None

        for ex in exams:
            if ex.is_archived or ex.exam_date < reference_date:
                continue

            doc_match = (
                document_id is not None
                and ex.document_ids is not None
                and str(document_id) in ex.document_ids
            )
            topic_match = False
            if topic_cf:
                for label in [ex.subject, *(ex.topics or [])]:
                    needle = str(label).strip().casefold()
                    if len(needle) >= 3 and (needle in topic_cf or topic_cf in needle):
                        topic_match = True
                        break

            if not doc_match and not topic_match:
                continue

            days_until = (ex.exam_date - reference_date).days
            urgency_factor = 1.0 / (1.0 + (days_until / 7.0))
            weight_factor = ex.priority_weight / 5.0
            boost = round(self.MAX_EXAM_URGENCY_BONUS * weight_factor * urgency_factor, 2)

            if (
                best_exam is None
                or boost > best_boost
                or (boost == best_boost and (ex.exam_date, str(ex.id)) < (best_exam.exam_date, str(best_exam.id)))
            ):
                best_exam = ex
                best_boost = boost
                best_days = days_until

        return best_exam, best_boost, best_days

    async def _collect_sm2_projections(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        window_start: date,
        window_end: date,
        timezone_name: str,
    ) -> Tuple[
        Dict[uuid.UUID, _SM2Bucket],
        Dict[Tuple[date, uuid.UUID], _SM2Bucket],
        Dict[uuid.UUID, int],
        Set[uuid.UUID],
    ]:
        """Read FlashcardReview.next_review_at directly to build due & upcoming SM-2 buckets."""
        stmt = (
            select(FlashcardSet)
            .options(
                selectinload(FlashcardSet.document),
                selectinload(FlashcardSet.cards).selectinload(Flashcard.review),
            )
            .where(FlashcardSet.user_id == user_id)
            .order_by(FlashcardSet.created_at.asc())
        )
        fc_sets = list((await session.execute(stmt)).scalars().all())

        tz = ZoneInfo(timezone_name)
        now_utc = datetime.now(timezone.utc)
        start_utc_begin, start_utc_end = _day_bounds_utc(window_start, timezone_name)

        due_by_set: Dict[uuid.UUID, _SM2Bucket] = {}
        upcoming_by_date_set: Dict[Tuple[date, uuid.UUID], _SM2Bucket] = {}
        live_due_now_by_set: Dict[uuid.UUID, int] = {}
        existing_set_ids: Set[uuid.UUID] = set()

        for fc_set in fc_sets:
            existing_set_ids.add(fc_set.id)
            live_due_count = 0

            for card in fc_set.cards:
                rev = card.__dict__.get("review")
                if rev is None:
                    live_due_count += 1
                    bucket = due_by_set.setdefault(fc_set.id, _SM2Bucket(fc_set=fc_set))
                    bucket.due_card_count += 1
                    continue

                is_struggle = rev.status == FlashcardReviewStatus.LEARNING.value and rev.review_count >= 2
                if rev.next_review_at is None:
                    if rev.status != FlashcardReviewStatus.KNOWN.value:
                        live_due_count += 1
                        bucket = due_by_set.setdefault(fc_set.id, _SM2Bucket(fc_set=fc_set))
                        bucket.due_card_count += 1
                        if is_struggle:
                            bucket.has_repeated_struggle = True
                    continue

                next_utc = _as_utc(rev.next_review_at)
                if next_utc <= now_utc:
                    live_due_count += 1

                next_local_date = next_utc.astimezone(tz).date()
                if next_utc <= start_utc_end or next_local_date <= window_start:
                    bucket = due_by_set.setdefault(fc_set.id, _SM2Bucket(fc_set=fc_set))
                    bucket.due_card_count += 1
                    if next_utc < start_utc_begin:
                        bucket.has_overdue = True
                    if is_struggle:
                        bucket.has_repeated_struggle = True
                elif window_start < next_local_date <= window_end:
                    key = (next_local_date, fc_set.id)
                    up_bucket = upcoming_by_date_set.setdefault(key, _SM2Bucket(fc_set=fc_set))
                    up_bucket.due_card_count += 1
                    if is_struggle:
                        up_bucket.has_repeated_struggle = True

            live_due_now_by_set[fc_set.id] = live_due_count

        return due_by_set, upcoming_by_date_set, live_due_now_by_set, existing_set_ids

    def _build_sm2_candidates(
        self,
        due_by_set: Dict[uuid.UUID, _SM2Bucket],
        upcoming_by_date_set: Dict[Tuple[date, uuid.UUID], _SM2Bucket],
        exams: Sequence[StudyExam],
        profile: _ProfileSnapshot,
        reference_date: date,
    ) -> Tuple[List[_PlannedCandidate], Dict[date, List[_PlannedCandidate]]]:
        due_candidates: List[_PlannedCandidate] = []
        for fc_set_id, bucket in due_by_set.items():
            fc_set = bucket.fc_set
            exam, exam_boost, exam_days = self._compute_exam_match(
                topic=fc_set.topic,
                document_id=fc_set.document_id,
                exams=exams,
                reference_date=reference_date,
            )
            base = 86.0 if (bucket.has_overdue or bucket.has_repeated_struggle) else 80.0
            score, matched_goal = self.recommendations_service._apply_goal_bonus(
                base + exam_boost,
                fc_set.topic,
                fc_set.source_filename,
                profile,
            )
            est = max(5, min(20, bucket.due_card_count))
            notes_parts = [f"{bucket.due_card_count} SM-2 card(s) due"]
            if bucket.has_overdue:
                notes_parts.append("includes overdue reviews")
            if bucket.has_repeated_struggle:
                notes_parts.append("includes repeated-struggle cards")
            if exam is not None:
                notes_parts.append(f"supports exam '{exam.title}'")
            if matched_goal:
                notes_parts.append(f"aligns with '{matched_goal}'")

            due_candidates.append(
                _PlannedCandidate(
                    action_type=StudyPlannerActionType.SM2_DUE_REVIEW,
                    title=f"SM-2 Review: {fc_set.title}",
                    reason="; ".join(notes_parts) + ".",
                    priority_score=score,
                    estimated_minutes=est,
                    topic=fc_set.topic,
                    exam_id=exam.id if exam else None,
                    max_date=None,  # Overdue/due spaced repetition stays eligible across active days
                    exam_days_remaining=exam_days,
                    document_id=fc_set.document_id,
                    flashcard_set_id=fc_set_id,
                    target_endpoint=f"/api/v1/flashcards/due?set_id={fc_set_id}",
                    suggested_payload={},
                    is_sm2_urgent=True,
                )
            )

        upcoming_by_date: Dict[date, List[_PlannedCandidate]] = {}
        for (plan_date, fc_set_id), bucket in upcoming_by_date_set.items():
            fc_set = bucket.fc_set
            exam, exam_boost, exam_days = self._compute_exam_match(
                topic=fc_set.topic,
                document_id=fc_set.document_id,
                exams=exams,
                reference_date=reference_date,
            )
            score, matched_goal = self.recommendations_service._apply_goal_bonus(
                78.0 + exam_boost,
                fc_set.topic,
                fc_set.source_filename,
                profile,
            )
            est = max(5, min(20, bucket.due_card_count))
            reason_parts = [
                f"{bucket.due_card_count} card(s) scheduled by SM-2 for {plan_date.isoformat()}"
            ]
            if exam is not None:
                reason_parts.append(f"supports exam '{exam.title}'")
            if matched_goal:
                reason_parts.append(f"aligns with '{matched_goal}'")

            upcoming_by_date.setdefault(plan_date, []).append(
                _PlannedCandidate(
                    action_type=StudyPlannerActionType.SM2_UPCOMING_REVIEW,
                    title=f"Scheduled SM-2 Review: {fc_set.title}",
                    reason="; ".join(reason_parts) + ".",
                    priority_score=score,
                    estimated_minutes=est,
                    topic=fc_set.topic,
                    exam_id=exam.id if exam else None,
                    max_date=None,
                    exam_days_remaining=exam_days,
                    document_id=fc_set.document_id,
                    flashcard_set_id=fc_set_id,
                    target_endpoint=f"/api/v1/flashcards/due?set_id={fc_set_id}",
                    suggested_payload={},
                    is_sm2_urgent=False,
                    pinned_date=plan_date,
                )
            )

        due_candidates.sort(key=self._candidate_sort_key)
        for day_cands in upcoming_by_date.values():
            day_cands.sort(key=self._candidate_sort_key)
        return due_candidates, upcoming_by_date

    def _candidate_sort_key(self, c: _PlannedCandidate) -> Tuple[Any, ...]:
        """Strict total-order tie-breaker guaranteeing deterministic scheduling."""
        exam_urgency_rank = -(c.exam_days_remaining) if c.exam_days_remaining is not None else -999999
        return (
            -round(c.priority_score, 4),
            0 if c.is_sm2_urgent else 1,
            -exam_urgency_rank,
            c.estimated_minutes,
            c.action_type.value,
            (c.topic or c.title).casefold(),
            str(c.quiz_id or c.flashcard_set_id or c.learning_session_id or c.document_id or c.exam_id or ""),
        )

    def _build_remediation_and_exam_candidates(
        self,
        signals: _StudySignals,
        profile: _ProfileSnapshot,
        exams: Sequence[StudyExam],
        sm2_covered_sets: Set[uuid.UUID],
        reference_date: date,
    ) -> List[_PlannedCandidate]:
        """Adapt cross-feature signals and active exams into backlog candidates."""
        rec_candidates = self.recommendations_service._build_candidates(
            signals=signals,
            profile=profile,
            document_id_filter=None,
        )

        backlog: List[_PlannedCandidate] = []
        covered_exam_ids: Set[uuid.UUID] = set()
        seen_sigs: Set[Tuple[str, str, str, str, str, str]] = set()

        for rc in rec_candidates:
            # Avoid duplicating flashcard review tasks when SM-2 review already owns the deck
            if (
                rc.action_type == NextStepActionType.REVIEW_EXISTING_FLASHCARDS
                and rc.existing_resource_id in sm2_covered_sets
            ):
                continue

            action = StudyPlannerActionType(rc.action_type.value)
            quiz_id = rc.existing_resource_id if action == StudyPlannerActionType.COMPLETE_EXISTING_QUIZ else None
            fc_set_id = rc.existing_resource_id if action == StudyPlannerActionType.REVIEW_EXISTING_FLASHCARDS else None
            sess_id = rc.existing_resource_id if action == StudyPlannerActionType.RESUME_TUTOR_SESSION else None

            exam, exam_boost, exam_days = self._compute_exam_match(
                topic=rc.topic,
                document_id=rc.document_id,
                exams=exams,
                reference_date=reference_date,
            )
            final_score = round(min(100.0, rc.priority_score + exam_boost), 2)
            reason = rc.reason
            if exam is not None:
                covered_exam_ids.add(exam.id)
                reason = f"{rc.reason} Prioritized for '{exam.title}' (due {exam.exam_date.isoformat()})."

            cand = _PlannedCandidate(
                action_type=action,
                title=rc.title,
                reason=reason,
                priority_score=final_score,
                estimated_minutes=rc.estimated_minutes,
                topic=rc.topic,
                exam_id=exam.id if exam else None,
                max_date=exam.exam_date if exam else None,
                exam_days_remaining=exam_days,
                document_id=rc.document_id,
                quiz_id=quiz_id,
                flashcard_set_id=fc_set_id,
                learning_session_id=sess_id,
                target_endpoint=rc.target_endpoint,
                suggested_payload=dict(rc.suggested_payload or {}),
            )
            sig = cand.dedup_signature()
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                backlog.append(cand)

        # Ensure every upcoming active exam has dedicated prep tasks even if user lacks weak history
        indexed_doc_ids = {d.id for d in signals.indexed_docs}
        default_diff = self.recommendations_service._default_quiz_difficulty(profile)
        for ex in exams:
            if ex.is_archived or ex.exam_date < reference_date or ex.id in covered_exam_ids:
                continue
            _, exam_boost, exam_days = self._compute_exam_match(
                topic=ex.subject,
                document_id=(uuid.UUID(str(ex.document_ids[0])) if ex.document_ids else None),
                exams=[ex],
                reference_date=reference_date,
            )
            exam_docs = [uuid.UUID(str(d)) for d in (ex.document_ids or []) if uuid.UUID(str(d)) in indexed_doc_ids]
            primary_doc = exam_docs[0] if exam_docs else (signals.indexed_docs[0].id if signals.indexed_docs else None)
            focus_topic = ex.topics[0] if ex.topics else ex.subject
            score = round(min(100.0, 68.0 + exam_boost), 2)

            if primary_doc is not None or signals.indexed_docs:
                quiz_payload: Dict[str, Any] = {
                    "topic": focus_topic,
                    "question_type": "mcq",
                    "difficulty": default_diff.value,
                    "num_questions": 5,
                }
                if primary_doc is not None:
                    quiz_payload["document_id"] = str(primary_doc)
                cand = _PlannedCandidate(
                    action_type=StudyPlannerActionType.PRACTICE_QUIZ,
                    title=f"Exam Prep Quiz: {ex.title} ({focus_topic})",
                    reason=(
                        f"Scheduled preparation for '{ex.title}' on {ex.exam_date.isoformat()} "
                        f"(priority weight {ex.priority_weight}/5)."
                    ),
                    priority_score=score,
                    estimated_minutes=10,
                    topic=focus_topic,
                    exam_id=ex.id,
                    max_date=ex.exam_date,
                    exam_days_remaining=exam_days,
                    document_id=primary_doc,
                    target_endpoint="/api/v1/adaptive/practice-quiz",
                    suggested_payload=quiz_payload,
                )
            else:
                cand = _PlannedCandidate(
                    action_type=StudyPlannerActionType.UPLOAD_DOCUMENT,
                    title=f"Upload materials for {ex.title}",
                    reason=(
                        f"'{ex.title}' is scheduled for {ex.exam_date.isoformat()}, but no indexed "
                        f"documents exist yet to generate quizzes or notes."
                    ),
                    priority_score=score,
                    estimated_minutes=5,
                    topic=focus_topic,
                    exam_id=ex.id,
                    max_date=ex.exam_date,
                    exam_days_remaining=exam_days,
                    target_endpoint="/api/v1/documents/upload",
                    suggested_payload={},
                )
            sig = cand.dedup_signature()
            if sig not in seen_sigs:
                seen_sigs.add(sig)
                backlog.append(cand)

        backlog.sort(key=self._candidate_sort_key)
        return backlog

    def _recalculate_day_totals(self, day: StudyScheduleDay) -> None:
        items = day.__dict__.get("items") or []
        day.planned_minutes = sum(
            i.estimated_minutes
            for i in items
            if i.status in (StudyScheduleItemStatus.PENDING.value, StudyScheduleItemStatus.COMPLETED.value)
        )
        day.completed_minutes = sum(
            i.estimated_minutes
            for i in items
            if i.status == StudyScheduleItemStatus.COMPLETED.value
        )

    def _next_item_order(self, day: StudyScheduleDay) -> int:
        items = day.__dict__.get("items") or []
        if not items:
            return 1
        return max(i.item_order for i in items) + 1

    def _materialize_item(
        self,
        schedule_id: uuid.UUID,
        day: StudyScheduleDay,
        user_id: uuid.UUID,
        candidate: _PlannedCandidate,
        estimated_minutes: int,
        original_date: Optional[date] = None,
        reschedule_count: int = 0,
    ) -> StudyScheduleItem:
        order = self._next_item_order(day)
        item = StudyScheduleItem(
            schedule_id=schedule_id,
            day_id=day.id,
            user_id=user_id,
            item_order=order,
            action_type=candidate.action_type.value,
            title=candidate.title,
            reason=candidate.reason,
            topic=candidate.topic,
            priority=_classify_priority(candidate.priority_score).value,
            priority_score=round(min(100.0, max(0.0, candidate.priority_score)), 2),
            estimated_minutes=estimated_minutes,
            exam_id=candidate.exam_id,
            document_id=candidate.document_id,
            quiz_id=candidate.quiz_id,
            flashcard_set_id=candidate.flashcard_set_id,
            learning_session_id=candidate.learning_session_id,
            target_endpoint=candidate.target_endpoint,
            suggested_payload=dict(candidate.suggested_payload or {}),
            status=StudyScheduleItemStatus.PENDING.value,
            original_date=original_date,
            reschedule_count=reschedule_count,
        )
        day.items.append(item)
        return item

    def _allocate_days(
        self,
        schedule: StudySchedule,
        days_to_fill: Sequence[StudyScheduleDay],
        due_candidates: Sequence[_PlannedCandidate],
        upcoming_by_date: Dict[date, List[_PlannedCandidate]],
        backlog_candidates: Sequence[_PlannedCandidate],
        preserved_sigs: Set[Tuple[str, str, str, str, str, str]],
        preserved_sm2_by_day: Dict[date, Set[uuid.UUID]],
    ) -> None:
        """Deterministically pack SM-2 reviews and prioritized tasks without exceeding daily minutes."""
        remaining_cap: Dict[uuid.UUID, int] = {}
        day_by_date: Dict[date, StudyScheduleDay] = {}
        sm2_sets_on_day: Dict[date, Set[uuid.UUID]] = {}
        topic_action_on_day: Dict[date, Set[Tuple[str, str]]] = {}

        for day in days_to_fill:
            day_by_date[day.plan_date] = day
            completed_mins = sum(
                i.estimated_minutes
                for i in day.items
                if i.status == StudyScheduleItemStatus.COMPLETED.value
            )
            remaining_cap[day.id] = max(0, day.available_minutes - completed_mins)
            sm2_sets_on_day[day.plan_date] = set(preserved_sm2_by_day.get(day.plan_date, set()))
            topic_action_on_day[day.plan_date] = {
                (i.action_type, (_normalize_topic_label(i.topic)[0] if _normalize_topic_label(i.topic) else ""))
                for i in day.items
                if i.status in (StudyScheduleItemStatus.COMPLETED.value, StudyScheduleItemStatus.PENDING.value)
            }

        # 1. Place date-pinned upcoming SM-2 reviews on their scheduled dates (or next open day if rest/full)
        overflow_sm2: List[_PlannedCandidate] = []
        for plan_date in sorted(upcoming_by_date.keys()):
            for cand in upcoming_by_date[plan_date]:
                if cand.flashcard_set_id is not None and cand.flashcard_set_id in sm2_sets_on_day.get(plan_date, set()):
                    continue
                target_day = day_by_date.get(plan_date)
                if target_day is not None and remaining_cap[target_day.id] >= 5:
                    est = min(remaining_cap[target_day.id], cand.estimated_minutes)
                    self._materialize_item(schedule.id, target_day, schedule.user_id, cand, est)
                    remaining_cap[target_day.id] -= est
                    if cand.flashcard_set_id is not None:
                        sm2_sets_on_day[plan_date].add(cand.flashcard_set_id)
                else:
                    overflow_sm2.append(cand)

        # 2. Place due/overdue SM-2 reviews (plus any upcoming overflow from rest days) across days
        pending_due = list(due_candidates) + overflow_sm2
        for cand in pending_due:
            placed = False
            for day in days_to_fill:
                if cand.pinned_date is not None and day.plan_date < cand.pinned_date:
                    continue
                if cand.max_date is not None and day.plan_date > cand.max_date:
                    continue
                if cand.flashcard_set_id is not None and cand.flashcard_set_id in sm2_sets_on_day[day.plan_date]:
                    continue
                rem = remaining_cap[day.id]
                if rem >= 5:
                    est = min(rem, cand.estimated_minutes)
                    self._materialize_item(schedule.id, day, schedule.user_id, cand, est)
                    remaining_cap[day.id] -= est
                    if cand.flashcard_set_id is not None:
                        sm2_sets_on_day[day.plan_date].add(cand.flashcard_set_id)
                    placed = True
                    break
            if not placed:
                continue

        # 3. Fill remaining daily capacity from sorted remediation & exam backlog
        remaining_backlog = [c for c in backlog_candidates if c.dedup_signature() not in preserved_sigs]

        for day in days_to_fill:
            rem = remaining_cap[day.id]
            if rem <= 0 or not remaining_backlog:
                continue

            next_backlog: List[_PlannedCandidate] = []
            for cand in remaining_backlog:
                t_norm = _normalize_topic_label(cand.topic)
                t_key = t_norm[0] if t_norm else ""
                ta_pair = (cand.action_type.value, t_key)

                can_fit = (
                    (cand.max_date is None or day.plan_date <= cand.max_date)
                    and cand.estimated_minutes <= rem
                    and (not t_key or ta_pair not in topic_action_on_day[day.plan_date])
                )
                if can_fit:
                    self._materialize_item(
                        schedule.id, day, schedule.user_id, cand, cand.estimated_minutes
                    )
                    rem -= cand.estimated_minutes
                    remaining_cap[day.id] = rem
                    if t_key:
                        topic_action_on_day[day.plan_date].add(ta_pair)
                else:
                    next_backlog.append(cand)
            remaining_backlog = next_backlog

        for day in days_to_fill:
            self._recalculate_day_totals(day)

    # --------------------------------------------------------------------------
    # Schedule Generation, Retrieval, Item Execution, Rescheduling, Regeneration
    # --------------------------------------------------------------------------

    async def _load_full_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
        for_update: bool = False,
    ) -> StudySchedule:
        stmt = (
            select(StudySchedule)
            .options(
                selectinload(StudySchedule.days).selectinload(StudyScheduleDay.items)
            )
            .where(StudySchedule.id == schedule_id, StudySchedule.user_id == user_id)
        )
        if for_update:
            stmt = select(StudySchedule).where(
                StudySchedule.id == schedule_id,
                StudySchedule.user_id == user_id,
            ).with_for_update()
            locked = (await session.execute(stmt)).scalar_one_or_none()
            if locked is None:
                raise StudyScheduleNotFoundError("Study schedule not found.")
            reload_stmt = (
                select(StudySchedule)
                .options(
                    selectinload(StudySchedule.days).selectinload(StudyScheduleDay.items)
                )
                .where(StudySchedule.id == schedule_id, StudySchedule.user_id == user_id)
                .execution_options(populate_existing=True)
            )
            return (await session.execute(reload_stmt)).scalar_one()

        sched = (await session.execute(stmt)).scalar_one_or_none()
        if sched is None:
            raise StudyScheduleNotFoundError("Study schedule not found.")
        return sched

    async def _get_live_validation_context(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule: StudySchedule,
    ) -> Tuple[Dict[uuid.UUID, int], Set[uuid.UUID], Set[uuid.UUID], Set[uuid.UUID], Set[uuid.UUID]]:
        """Query live resource existence and SM-2 due counts for revalidation."""
        _, _, live_due_now_by_set, existing_sets = await self._collect_sm2_projections(
            session=session,
            user_id=user_id,
            window_start=schedule.start_date,
            window_end=schedule.end_date,
            timezone_name=schedule.timezone_name,
        )
        doc_ids = set(
            (await session.execute(select(Document.id).where(Document.user_id == user_id)))
            .scalars()
            .all()
        )
        quiz_ids = set(
            (await session.execute(select(Quiz.id).where(Quiz.user_id == user_id)))
            .scalars()
            .all()
        )
        sess_ids = set(
            (await session.execute(select(LearningSession.id).where(LearningSession.user_id == user_id)))
            .scalars()
            .all()
        )
        return live_due_now_by_set, existing_sets, doc_ids, quiz_ids, sess_ids

    def _is_item_executable(
        self,
        item: StudyScheduleItem,
        plan_date: date,
        effective_today: date,
        live_due_now_by_set: Dict[uuid.UUID, int],
        existing_sets: Set[uuid.UUID],
        doc_ids: Set[uuid.UUID],
        quiz_ids: Set[uuid.UUID],
        sess_ids: Set[uuid.UUID],
    ) -> Tuple[bool, Optional[int]]:
        live_due: Optional[int] = None
        if item.action_type in (
            StudyPlannerActionType.SM2_DUE_REVIEW.value,
            StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
        ):
            if item.flashcard_set_id is None or item.flashcard_set_id not in existing_sets:
                return False, 0
            live_due = live_due_now_by_set.get(item.flashcard_set_id, 0)
            if plan_date <= effective_today and item.status == StudyScheduleItemStatus.PENDING.value:
                return live_due > 0, live_due
            return True, live_due

        if item.action_type == StudyPlannerActionType.COMPLETE_EXISTING_QUIZ.value:
            return (item.quiz_id is not None and item.quiz_id in quiz_ids), None
        if item.action_type == StudyPlannerActionType.REVIEW_EXISTING_FLASHCARDS.value:
            return (item.flashcard_set_id is not None and item.flashcard_set_id in existing_sets), None
        if item.action_type == StudyPlannerActionType.RESUME_TUTOR_SESSION.value:
            return (item.learning_session_id is not None and item.learning_session_id in sess_ids), None
        if item.action_type == StudyPlannerActionType.GENERATE_NOTES.value:
            return (item.document_id is not None and item.document_id in doc_ids), None
        return True, None

    def _serialize_schedule_summary(
        self,
        schedule: StudySchedule,
        effective_today: date,
    ) -> StudyScheduleSummaryResponse:
        days = sorted(schedule.days, key=lambda d: d.plan_date)
        total_planned = sum(d.planned_minutes for d in days)
        total_completed = sum(d.completed_minutes for d in days)
        pct = round((total_completed / total_planned) * 100.0, 2) if total_planned > 0 else 0.0
        missed = sum(
            1
            for d in days
            if d.plan_date < effective_today
            for i in d.items
            if i.status == StudyScheduleItemStatus.PENDING.value
        )
        parsed_exams = (
            [uuid.UUID(str(e)) for e in schedule.exam_ids]
            if schedule.exam_ids is not None
            else None
        )
        return StudyScheduleSummaryResponse(
            id=schedule.id,
            user_id=schedule.user_id,
            title=schedule.title,
            status=StudyScheduleStatus(schedule.status),
            start_date=schedule.start_date,
            end_date=schedule.end_date,
            daily_minutes_default=schedule.daily_minutes_default,
            weekday_minutes_overrides=schedule.weekday_minutes_overrides,
            timezone_name=schedule.timezone_name,
            exam_ids=parsed_exams,
            total_days=len(days),
            total_planned_minutes=total_planned,
            total_completed_minutes=total_completed,
            completion_percentage=pct,
            missed_items_count=missed,
            last_generated_at=schedule.last_generated_at,
            created_at=schedule.created_at,
            updated_at=schedule.updated_at,
        )

    async def _serialize_schedule_detail(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule: StudySchedule,
        reference_date: Optional[date] = None,
    ) -> StudyScheduleResponse:
        effective_today = _resolve_today(schedule.timezone_name, reference_date)
        summary = self._serialize_schedule_summary(schedule, effective_today)
        live_due, existing_sets, doc_ids, quiz_ids, sess_ids = await self._get_live_validation_context(
            session=session,
            user_id=user_id,
            schedule=schedule,
        )

        day_responses: List[StudyScheduleDayResponse] = []
        for day in sorted(schedule.days, key=lambda d: d.plan_date):
            ordered_items = sorted(day.items, key=lambda i: i.item_order)
            item_responses: List[StudyScheduleItemResponse] = []
            for item in ordered_items:
                executable, due_cards = self._is_item_executable(
                    item=item,
                    plan_date=day.plan_date,
                    effective_today=effective_today,
                    live_due_now_by_set=live_due,
                    existing_sets=existing_sets,
                    doc_ids=doc_ids,
                    quiz_ids=quiz_ids,
                    sess_ids=sess_ids,
                )
                item_responses.append(
                    StudyScheduleItemResponse(
                        id=item.id,
                        schedule_id=item.schedule_id,
                        day_id=item.day_id,
                        item_order=item.item_order,
                        action_type=StudyPlannerActionType(item.action_type),
                        title=item.title,
                        reason=item.reason,
                        topic=item.topic,
                        priority=RecommendationPriority(item.priority),
                        priority_score=item.priority_score,
                        estimated_minutes=item.estimated_minutes,
                        exam_id=item.exam_id,
                        document_id=item.document_id,
                        quiz_id=item.quiz_id,
                        flashcard_set_id=item.flashcard_set_id,
                        learning_session_id=item.learning_session_id,
                        target_endpoint=item.target_endpoint,
                        suggested_payload=dict(item.suggested_payload or {}),
                        status=StudyScheduleItemStatus(item.status),
                        original_date=item.original_date,
                        reschedule_count=item.reschedule_count,
                        completed_at=item.completed_at,
                        skipped_at=item.skipped_at,
                        notes=item.notes,
                        executable=executable,
                        live_due_cards=due_cards,
                    )
                )

            day_responses.append(
                StudyScheduleDayResponse(
                    id=day.id,
                    plan_date=day.plan_date,
                    available_minutes=day.available_minutes,
                    planned_minutes=day.planned_minutes,
                    completed_minutes=day.completed_minutes,
                    items=item_responses,
                )
            )

        return StudyScheduleResponse(
            **summary.model_dump(),
            days=day_responses,
        )

    async def generate_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        data: StudyScheduleGenerateRequest,
    ) -> StudyScheduleResponse:
        """Generate and persist a multi-day study schedule strictly scoped to user_id."""
        profile = await self.recommendations_service._load_profile(session=session, user_id=user_id)
        exams = await self._load_exams_for_user(session=session, user_id=user_id, exam_ids=data.exam_ids)

        daily_default = (
            data.daily_minutes_default
            if data.daily_minutes_default is not None
            else profile.daily_study_goal_minutes
        )
        effective_today = _resolve_today(data.timezone_name, data.reference_date)
        planning_start = max(data.start_date, effective_today) if data.end_date >= effective_today else data.start_date

        if data.replace_active:
            active_stmt = (
                select(StudySchedule)
                .where(
                    StudySchedule.user_id == user_id,
                    StudySchedule.status == StudyScheduleStatus.ACTIVE.value,
                )
                .with_for_update()
            )
            for prev in (await session.execute(active_stmt)).scalars().all():
                prev.status = StudyScheduleStatus.ARCHIVED.value

        title = data.title or f"Study Plan ({data.start_date.isoformat()} to {data.end_date.isoformat()})"
        now_utc = datetime.now(timezone.utc)
        schedule = StudySchedule(
            user_id=user_id,
            title=title,
            status=StudyScheduleStatus.ACTIVE.value,
            start_date=data.start_date,
            end_date=data.end_date,
            daily_minutes_default=daily_default,
            weekday_minutes_overrides=data.weekday_minutes_overrides,
            timezone_name=data.timezone_name,
            exam_ids=[str(e) for e in data.exam_ids] if data.exam_ids is not None else None,
            last_generated_at=now_utc,
        )
        num_days = (data.end_date - data.start_date).days + 1
        days: List[StudyScheduleDay] = []
        for offset in range(num_days):
            d = data.start_date + timedelta(days=offset)
            day = StudyScheduleDay(
                plan_date=d,
                available_minutes=self._minutes_for_date(d, daily_default, data.weekday_minutes_overrides),
                planned_minutes=0,
                completed_minutes=0,
                items=[],
            )
            days.append(day)
        schedule.days = days
        session.add(schedule)
        await session.flush()

        # Gather signals & SM-2 projections
        due_by_set, upcoming_by_date_set, _, _ = await self._collect_sm2_projections(
            session=session,
            user_id=user_id,
            window_start=planning_start,
            window_end=data.end_date,
            timezone_name=data.timezone_name,
        )
        due_cands, upcoming_by_date = self._build_sm2_candidates(
            due_by_set=due_by_set,
            upcoming_by_date_set=upcoming_by_date_set,
            exams=exams,
            profile=profile,
            reference_date=planning_start,
        )
        sm2_covered_sets = set(due_by_set.keys()) | {s_id for (_, s_id) in upcoming_by_date_set.keys()}

        signals = await self.recommendations_service._fetch_study_signals(
            session=session,
            user_id=user_id,
            document_id=None,
        )
        backlog = self._build_remediation_and_exam_candidates(
            signals=signals,
            profile=profile,
            exams=exams,
            sm2_covered_sets=sm2_covered_sets,
            reference_date=planning_start,
        )

        active_days = [d for d in days if d.plan_date >= planning_start]
        self._allocate_days(
            schedule=schedule,
            days_to_fill=active_days,
            due_candidates=due_cands,
            upcoming_by_date=upcoming_by_date,
            backlog_candidates=backlog,
            preserved_sigs=set(),
            preserved_sm2_by_day={},
        )

        await session.commit()
        reloaded = await self._load_full_schedule(session, user_id, schedule.id)
        return await self._serialize_schedule_detail(session, user_id, reloaded, reference_date=data.reference_date)

    async def list_schedules(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> List[StudyScheduleSummaryResponse]:
        stmt = (
            select(StudySchedule)
            .options(selectinload(StudySchedule.days).selectinload(StudyScheduleDay.items))
            .where(StudySchedule.user_id == user_id)
            .order_by(StudySchedule.created_at.desc())
        )
        schedules = list((await session.execute(stmt)).scalars().all())
        return [
            self._serialize_schedule_summary(s, _resolve_today(s.timezone_name))
            for s in schedules
        ]

    async def get_active_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        reference_date: Optional[date] = None,
    ) -> StudyScheduleResponse:
        stmt = (
            select(StudySchedule)
            .options(selectinload(StudySchedule.days).selectinload(StudyScheduleDay.items))
            .where(
                StudySchedule.user_id == user_id,
                StudySchedule.status == StudyScheduleStatus.ACTIVE.value,
            )
            .order_by(StudySchedule.created_at.desc())
            .limit(1)
        )
        sched = (await session.execute(stmt)).scalar_one_or_none()
        if sched is None:
            raise StudyScheduleNotFoundError("No active study schedule found.")
        return await self._serialize_schedule_detail(session, user_id, sched, reference_date=reference_date)

    async def get_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
        reference_date: Optional[date] = None,
    ) -> StudyScheduleResponse:
        sched = await self._load_full_schedule(session, user_id, schedule_id)
        return await self._serialize_schedule_detail(session, user_id, sched, reference_date=reference_date)

    async def delete_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
    ) -> None:
        stmt = select(StudySchedule).where(
            StudySchedule.id == schedule_id,
            StudySchedule.user_id == user_id,
        )
        sched = (await session.execute(stmt)).scalar_one_or_none()
        if sched is None:
            raise StudyScheduleNotFoundError("Study schedule not found.")
        await session.delete(sched)
        await session.commit()

    async def update_item_status(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
        item_id: uuid.UUID,
        data: StudyScheduleItemUpdateRequest,
    ) -> StudyScheduleResponse:
        """Complete or skip a scheduled item with schedule-level row lock and time-accounting checks."""
        schedule = await self._load_full_schedule(session, user_id, schedule_id, for_update=True)

        target_item: Optional[StudyScheduleItem] = None
        target_day: Optional[StudyScheduleDay] = None
        for day in schedule.days:
            for item in day.items:
                if item.id == item_id:
                    if item.schedule_id != schedule.id or item.day_id != day.id or day.schedule_id != schedule.id:
                        raise StudyScheduleItemNotFoundError("Study schedule item not found.")
                    target_item = item
                    target_day = day
                    break
            if target_item is not None:
                break

        if target_item is None or target_day is None:
            await session.rollback()
            raise StudyScheduleItemNotFoundError("Study schedule item not found.")

        if target_item.status == StudyScheduleItemStatus.RESCHEDULED.value:
            await session.rollback()
            raise StudyPlannerValidationError("Cannot modify an item that has already been rescheduled.")

        now_utc = datetime.now(timezone.utc)
        new_status = data.status.value

        if new_status == StudyScheduleItemStatus.COMPLETED.value:
            projected_completed = sum(
                i.estimated_minutes
                for i in target_day.items
                if (i.id == target_item.id) or (i.status == StudyScheduleItemStatus.COMPLETED.value)
            )
            if projected_completed > target_day.available_minutes:
                await session.rollback()
                raise StudyPlannerValidationError(
                    "Completing this task would exceed the day's available study minutes."
                )
            target_item.status = StudyScheduleItemStatus.COMPLETED.value
            target_item.completed_at = now_utc
            target_item.skipped_at = None
        else:
            target_item.status = StudyScheduleItemStatus.SKIPPED.value
            target_item.skipped_at = now_utc
            target_item.completed_at = None

        if "notes" in data.model_fields_set:
            target_item.notes = data.notes

        self._recalculate_day_totals(target_day)
        await session.commit()

        reloaded = await self._load_full_schedule(session, user_id, schedule.id)
        return await self._serialize_schedule_detail(session, user_id, reloaded)

    async def reschedule_missed(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
        data: Optional[StudyScheduleRescheduleRequest] = None,
    ) -> MissedRescheduleResponse:
        """Roll missed pending tasks forward onto upcoming capacity without duplicating or overflowing."""
        schedule = await self._load_full_schedule(session, user_id, schedule_id, for_update=True)
        ref_date = data.reference_date if data is not None else None
        effective_today = _resolve_today(schedule.timezone_name, ref_date)

        _, _, live_due_now_by_set, existing_sets = await self._collect_sm2_projections(
            session=session,
            user_id=user_id,
            window_start=effective_today,
            window_end=schedule.end_date,
            timezone_name=schedule.timezone_name,
        )
        exams = await self._load_exams_for_user(session=session, user_id=user_id, exam_ids=None)
        exam_by_id: Dict[uuid.UUID, StudyExam] = {e.id: e for e in exams}

        ordered_days = sorted(schedule.days, key=lambda d: d.plan_date)
        future_days = [d for d in ordered_days if d.plan_date >= effective_today]
        remaining_cap: Dict[uuid.UUID, int] = {
            d.id: max(0, d.available_minutes - d.planned_minutes)
            for d in future_days
        }
        sm2_sets_on_day: Dict[date, Set[uuid.UUID]] = {
            d.plan_date: {
                i.flashcard_set_id
                for i in d.items
                if i.flashcard_set_id is not None
                and i.status in (StudyScheduleItemStatus.PENDING.value, StudyScheduleItemStatus.COMPLETED.value)
                and i.action_type in (
                    StudyPlannerActionType.SM2_DUE_REVIEW.value,
                    StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
                )
            }
            for d in future_days
        }

        missed_pairs: List[Tuple[StudyScheduleDay, StudyScheduleItem]] = [
            (day, item)
            for day in ordered_days
            if day.plan_date < effective_today
            for item in sorted(day.items, key=lambda i: i.item_order)
            if item.status == StudyScheduleItemStatus.PENDING.value
        ]
        # Highest priority missed items get first claim on future slots
        missed_pairs.sort(
            key=lambda pair: (-pair[1].priority_score, pair[0].plan_date, pair[1].item_order)
        )

        rescheduled_count = 0
        expired_skipped_count = 0
        unscheduled_overflow_count = 0
        now_utc = datetime.now(timezone.utc)

        for source_day, item in missed_pairs:
            # 1. Check expired exam deadline
            linked_exam = exam_by_id.get(item.exam_id) if item.exam_id is not None else None
            if item.exam_id is not None and (linked_exam is None or linked_exam.exam_date < effective_today):
                item.status = StudyScheduleItemStatus.SKIPPED.value
                item.skipped_at = now_utc
                item.notes = "Auto-skipped: linked exam date passed."
                self._recalculate_day_totals(source_day)
                expired_skipped_count += 1
                continue

            # 2. Revalidate SM-2 due status before rescheduling
            if item.action_type in (
                StudyPlannerActionType.SM2_DUE_REVIEW.value,
                StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
            ):
                live_due = (
                    live_due_now_by_set.get(item.flashcard_set_id, 0)
                    if item.flashcard_set_id is not None and item.flashcard_set_id in existing_sets
                    else 0
                )
                if live_due <= 0:
                    item.status = StudyScheduleItemStatus.SKIPPED.value
                    item.skipped_at = now_utc
                    item.notes = "Auto-closed: no due SM-2 flashcards remain."
                    self._recalculate_day_totals(source_day)
                    expired_skipped_count += 1
                    continue

            max_allowed_date = linked_exam.exam_date if linked_exam is not None else schedule.end_date
            placed = False
            for target_day in future_days:
                if target_day.plan_date > max_allowed_date:
                    break
                if (
                    item.flashcard_set_id is not None
                    and item.action_type in (
                        StudyPlannerActionType.SM2_DUE_REVIEW.value,
                        StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
                    )
                    and item.flashcard_set_id in sm2_sets_on_day[target_day.plan_date]
                ):
                    continue
                if remaining_cap[target_day.id] >= item.estimated_minutes:
                    item.status = StudyScheduleItemStatus.RESCHEDULED.value
                    self._recalculate_day_totals(source_day)

                    cand = _PlannedCandidate(
                        action_type=StudyPlannerActionType(item.action_type),
                        title=item.title,
                        reason=item.reason,
                        priority_score=item.priority_score,
                        estimated_minutes=item.estimated_minutes,
                        topic=item.topic,
                        exam_id=item.exam_id,
                        document_id=item.document_id,
                        quiz_id=item.quiz_id,
                        flashcard_set_id=item.flashcard_set_id,
                        learning_session_id=item.learning_session_id,
                        target_endpoint=item.target_endpoint,
                        suggested_payload=dict(item.suggested_payload or {}),
                    )
                    self._materialize_item(
                        schedule_id=schedule.id,
                        day=target_day,
                        user_id=user_id,
                        candidate=cand,
                        estimated_minutes=item.estimated_minutes,
                        original_date=item.original_date or source_day.plan_date,
                        reschedule_count=item.reschedule_count + 1,
                    )
                    remaining_cap[target_day.id] -= item.estimated_minutes
                    if item.flashcard_set_id is not None and item.action_type in (
                        StudyPlannerActionType.SM2_DUE_REVIEW.value,
                        StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
                    ):
                        sm2_sets_on_day[target_day.plan_date].add(item.flashcard_set_id)
                    self._recalculate_day_totals(target_day)
                    rescheduled_count += 1
                    placed = True
                    break

            if not placed:
                unscheduled_overflow_count += 1

        await session.commit()
        reloaded = await self._load_full_schedule(session, user_id, schedule.id)
        detail = await self._serialize_schedule_detail(session, user_id, reloaded, reference_date=ref_date)
        return MissedRescheduleResponse(
            rescheduled_count=rescheduled_count,
            expired_skipped_count=expired_skipped_count,
            unscheduled_overflow_count=unscheduled_overflow_count,
            schedule=detail,
        )

    async def regenerate_schedule(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        schedule_id: uuid.UUID,
        data: Optional[StudyScheduleRegenerateRequest] = None,
    ) -> StudyScheduleResponse:
        """Idempotently rebuild pending future slots while preserving completed and skipped items."""
        schedule = await self._load_full_schedule(session, user_id, schedule_id, for_update=True)
        req = data or StudyScheduleRegenerateRequest()
        effective_today = _resolve_today(schedule.timezone_name, req.reference_date)
        planning_start = max(schedule.start_date, effective_today)

        # Resolve effective exam selection & availability overrides
        if "exam_ids" in req.model_fields_set:
            effective_exam_ids = req.exam_ids
            schedule.exam_ids = [str(e) for e in req.exam_ids] if req.exam_ids is not None else None
        else:
            effective_exam_ids = (
                [uuid.UUID(str(e)) for e in schedule.exam_ids]
                if schedule.exam_ids is not None
                else None
            )
        exams = await self._load_exams_for_user(session=session, user_id=user_id, exam_ids=effective_exam_ids)

        if req.daily_minutes_default is not None:
            schedule.daily_minutes_default = req.daily_minutes_default
        if "weekday_minutes_overrides" in req.model_fields_set:
            schedule.weekday_minutes_overrides = req.weekday_minutes_overrides

        ordered_days = sorted(schedule.days, key=lambda d: d.plan_date)
        future_days = [d for d in ordered_days if d.plan_date >= planning_start]

        # Validate updated capacities do not drop below already completed work
        for day in future_days:
            new_avail = self._minutes_for_date(
                day.plan_date,
                schedule.daily_minutes_default,
                schedule.weekday_minutes_overrides,
            )
            completed_mins = sum(
                i.estimated_minutes
                for i in day.items
                if i.status == StudyScheduleItemStatus.COMPLETED.value
            )
            if new_avail < completed_mins:
                plan_date_str = day.plan_date.isoformat()
                await session.rollback()
                raise StudyPlannerValidationError(
                    f"Updated daily capacity ({new_avail}m) on {plan_date_str} "
                    f"is smaller than already completed work ({completed_mins}m)."
                )
            day.available_minutes = new_avail

        # Delete ONLY pending items on future days; compact item_order of preserved items cleanly
        preserved_sigs: Set[Tuple[str, str, str, str, str, str]] = set()
        preserved_sm2_by_day: Dict[date, Set[uuid.UUID]] = {}

        for day in future_days:
            kept: List[StudyScheduleItem] = []
            for item in sorted(day.items, key=lambda i: i.item_order):
                if item.status == StudyScheduleItemStatus.PENDING.value:
                    continue
                kept.append(item)
                if item.status in (
                    StudyScheduleItemStatus.COMPLETED.value,
                    StudyScheduleItemStatus.SKIPPED.value,
                ):
                    t_norm = _normalize_topic_label(item.topic)
                    t_key = t_norm[0] if t_norm else ""
                    preserved_sigs.add((
                        item.action_type,
                        t_key,
                        str(item.document_id or ""),
                        str(item.quiz_id or ""),
                        str(item.flashcard_set_id or ""),
                        str(item.learning_session_id or ""),
                    ))
                    if item.flashcard_set_id is not None and item.action_type in (
                        StudyPlannerActionType.SM2_DUE_REVIEW.value,
                        StudyPlannerActionType.SM2_UPCOMING_REVIEW.value,
                    ):
                        preserved_sm2_by_day.setdefault(day.plan_date, set()).add(item.flashcard_set_id)
            day.items = kept
            # Assign temporary offset orders then compact to 1..k to avoid UniqueConstraint collisions
            for idx, kept_item in enumerate(kept, start=1):
                kept_item.item_order = idx + 10000
        await session.flush()

        for day in future_days:
            for idx, kept_item in enumerate(day.items, start=1):
                kept_item.item_order = idx
        await session.flush()

        if future_days:
            profile = await self.recommendations_service._load_profile(session=session, user_id=user_id)
            due_by_set, upcoming_by_date_set, _, _ = await self._collect_sm2_projections(
                session=session,
                user_id=user_id,
                window_start=planning_start,
                window_end=schedule.end_date,
                timezone_name=schedule.timezone_name,
            )
            due_cands, upcoming_by_date = self._build_sm2_candidates(
                due_by_set=due_by_set,
                upcoming_by_date_set=upcoming_by_date_set,
                exams=exams,
                profile=profile,
                reference_date=planning_start,
            )
            sm2_covered_sets = set(due_by_set.keys()) | {s_id for (_, s_id) in upcoming_by_date_set.keys()}

            signals = await self.recommendations_service._fetch_study_signals(
                session=session,
                user_id=user_id,
                document_id=None,
            )
            backlog = self._build_remediation_and_exam_candidates(
                signals=signals,
                profile=profile,
                exams=exams,
                sm2_covered_sets=sm2_covered_sets,
                reference_date=planning_start,
            )

            self._allocate_days(
                schedule=schedule,
                days_to_fill=future_days,
                due_candidates=due_cands,
                upcoming_by_date=upcoming_by_date,
                backlog_candidates=backlog,
                preserved_sigs=preserved_sigs,
                preserved_sm2_by_day=preserved_sm2_by_day,
            )

        schedule.last_generated_at = datetime.now(timezone.utc)
        await session.commit()

        reloaded = await self._load_full_schedule(session, user_id, schedule.id)
        return await self._serialize_schedule_detail(
            session, user_id, reloaded, reference_date=req.reference_date
        )
