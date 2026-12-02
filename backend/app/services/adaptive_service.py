"""Adaptive Learning & Weak Topic Detection service reusing Phases 4.2, 4.3, and 5.1.

Phase 5.3: Adaptive Learning & Weak Topic Detection (zero schema changes).
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import logging
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.flashcard import Flashcard, FlashcardSet
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt
from app.schemas.adaptive import (
    AdaptiveOverviewResponse,
    AdaptivePracticeFlashcardsRequest,
    AdaptivePracticeQuizRequest,
    MasteryLevel,
    RecommendationActionType,
    StudyRecommendation,
    WeakTopicItem,
    WeakTopicsResponse,
)
from app.schemas.flashcard import FlashcardDifficulty, FlashcardReviewStatus
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty
from app.schemas.quiz import QuizDifficulty
from app.services.flashcard_service import FlashcardService
from app.services.learning_profile_service import (
    LearningProfileNotFoundError,
    LearningProfileService,
)
from app.services.quiz_generation_service import QuizGenerationService

logger = logging.getLogger(__name__)


class AdaptiveServiceError(Exception):
    """Base exception for adaptive learning operations."""
    pass


class AdaptiveNoTargetTopicError(AdaptiveServiceError):
    """Raised when adaptive practice is requested without a target topic or weak-topic history."""
    pass


def _normalize_topic_label(raw_topic: Optional[str]) -> Optional[Tuple[str, str]]:
    """Normalize topic text into (casefolded_key, clean_display_label).

    Collapses whitespace so 'ATP Synthesis' and '  atp   synthesis ' share one bucket.
    """
    if not raw_topic:
        return None
    cleaned = " ".join(str(raw_topic).strip().split())
    if not cleaned:
        return None
    return cleaned.casefold(), cleaned


def _choose_preferred_display_label(current: str, candidate: str) -> str:
    """Prefer labels containing uppercase/title formatting over all-lowercase variants."""
    current_has_upper = any(ch.isupper() for ch in current)
    candidate_has_upper = any(ch.isupper() for ch in candidate)
    if not current_has_upper and candidate_has_upper:
        return candidate
    return current


def _fallback_topic_from_filename(filename: Optional[str]) -> Optional[Tuple[str, str]]:
    """Derive a clean readable fallback topic when quiz/set topic is omitted."""
    if not filename:
        return None
    stem = Path(filename).stem
    readable = " ".join(stem.replace("_", " ").replace("-", " ").split())
    return _normalize_topic_label(readable or filename)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime comparison safety across naive/aware SQL timestamps."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@dataclass
class _TopicStatsBucket:
    """Mutable per-topic accumulator used strictly during a single request aggregation."""
    topic_key: str
    display_label: str
    attempt_ids: Set[uuid.UUID] = field(default_factory=set)
    questions_answered: int = 0
    questions_correct: int = 0
    flashcards_total: int = 0
    flashcards_new: int = 0
    flashcards_learning: int = 0
    flashcards_repeated_struggle: int = 0
    flashcards_known: int = 0
    flashcard_reviews_total: int = 0
    flashcard_struggle_sum: float = 0.0
    document_ids: Set[uuid.UUID] = field(default_factory=set)
    source_filenames: Set[str] = field(default_factory=set)
    last_activity_at: Optional[datetime] = None
    has_explicit_topic: bool = False

    def touch_activity(self, candidate: Optional[datetime]) -> None:
        norm_dt = _as_utc(candidate)
        if norm_dt is None:
            return
        if self.last_activity_at is None or norm_dt > self.last_activity_at:
            self.last_activity_at = norm_dt


class AdaptiveLearningService:
    """Computes student mastery analytics, weak topics, recommendations, and adaptive practice."""

    QUIZ_SIGNAL_WEIGHT: float = 0.65
    FLASHCARD_SIGNAL_WEIGHT: float = 0.35

    def __init__(
        self,
        profile_service: Optional[LearningProfileService] = None,
        quiz_generation_service: Optional[QuizGenerationService] = None,
        flashcard_service: Optional[FlashcardService] = None,
    ) -> None:
        self._profile_service = profile_service
        self._quiz_generation_service = quiz_generation_service
        self._flashcard_service = flashcard_service

    @property
    def profile_service(self) -> LearningProfileService:
        if self._profile_service is None:
            self._profile_service = LearningProfileService()
        return self._profile_service

    @property
    def quiz_generation_service(self) -> QuizGenerationService:
        if self._quiz_generation_service is None:
            self._quiz_generation_service = QuizGenerationService()
        return self._quiz_generation_service

    @property
    def flashcard_service(self) -> FlashcardService:
        if self._flashcard_service is None:
            self._flashcard_service = FlashcardService()
        return self._flashcard_service

    async def _load_profile_settings(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> Tuple[bool, ExplanationStyle, LearningDifficulty, str, List[str], List[str]]:
        """Retrieve student profile preferences or fall back to safe defaults without persisting."""
        try:
            profile = await self.profile_service.get_profile(session=session, user_id=user_id)
            return (
                True,
                ExplanationStyle(profile.preferred_explanation_style),
                LearningDifficulty(profile.preferred_difficulty),
                profile.preferred_language,
                list(profile.learning_goals or []),
                list(profile.subjects_of_interest or []),
            )
        except LearningProfileNotFoundError:
            return (
                False,
                ExplanationStyle.SIMPLE,
                LearningDifficulty.INTERMEDIATE,
                "English",
                [],
                [],
            )

    def _compute_flashcard_struggle(self, status: str, review_count: int) -> Optional[float]:
        """Compute card struggle weight in [0.0, 1.0].

        - Unreviewed 'new' cards return None so unstudied cards are not penalized as weak.
        - 'known' cards contribute 0.0 struggle.
        - Repeated 'learning' struggles weigh much more heavily than a single initial review:
          review_count <= 1 -> 0.35 (mild/initial learning)
          review_count == 2 -> 0.70 (repeated struggle)
          review_count >= 3 -> 1.00 (persistent struggle)
        """
        if status == FlashcardReviewStatus.KNOWN.value:
            return 0.0
        if status == FlashcardReviewStatus.LEARNING.value:
            if review_count <= 1:
                return 0.35
            if review_count == 2:
                return 0.70
            return 1.00
        return None

    def _classify_mastery(self, weakness_score: float) -> MasteryLevel:
        if weakness_score >= 0.40:
            return MasteryLevel.WEAK
        if weakness_score >= 0.20:
            return MasteryLevel.MODERATE
        return MasteryLevel.STRONG

    def _select_adaptive_difficulty(
        self,
        weakness_score: float,
        mastery_level: MasteryLevel,
        preferred_difficulty: LearningDifficulty,
    ) -> QuizDifficulty:
        """Calibrate target practice difficulty from topic weakness + student's profile tier."""
        if mastery_level == MasteryLevel.WEAK:
            if weakness_score >= 0.55 or preferred_difficulty != LearningDifficulty.ADVANCED:
                return QuizDifficulty.EASY
            return QuizDifficulty.MEDIUM
        if mastery_level == MasteryLevel.MODERATE:
            if preferred_difficulty == LearningDifficulty.BEGINNER:
                return QuizDifficulty.EASY
            return QuizDifficulty.MEDIUM
        # Strong mastery -> step up challenge (respecting beginner profile ceiling at medium)
        if preferred_difficulty == LearningDifficulty.BEGINNER:
            return QuizDifficulty.MEDIUM
        return QuizDifficulty.HARD

    def _resolve_quiz_answer_topic(
        self,
        quiz: Quiz,
        answer: QuizAnswer,
    ) -> Optional[Tuple[str, str, bool]]:
        """Determine (topic_key, display_label, is_explicit_topic) for a quiz answer."""
        explicit = _normalize_topic_label(quiz.topic)
        if explicit is not None:
            return explicit[0], explicit[1], True

        question = answer.question
        if question is not None and isinstance(question.key_concepts, list):
            for concept in question.key_concepts:
                concept_norm = _normalize_topic_label(concept)
                if concept_norm is not None:
                    return concept_norm[0], concept_norm[1], True

        doc = quiz.__dict__.get("document")
        doc_fallback = _fallback_topic_from_filename(doc.original_filename if doc else None)
        if doc_fallback is not None:
            return doc_fallback[0], doc_fallback[1], False
        return None

    def _resolve_flashcard_topic(
        self,
        fc_set: FlashcardSet,
    ) -> Optional[Tuple[str, str, bool]]:
        """Determine (topic_key, display_label, is_explicit_topic) for a flashcard set."""
        explicit = _normalize_topic_label(fc_set.topic)
        if explicit is not None:
            return explicit[0], explicit[1], True

        doc = fc_set.__dict__.get("document")
        doc_fallback = _fallback_topic_from_filename(doc.original_filename if doc else None)
        if doc_fallback is not None:
            return doc_fallback[0], doc_fallback[1], False
        return None

    async def _aggregate_topic_performance(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        preferred_difficulty: LearningDifficulty,
        document_id: Optional[uuid.UUID] = None,
    ) -> Tuple[List[WeakTopicItem], int, Optional[float], int, int, int]:
        """Load strictly user-scoped quiz attempts and flashcard reviews and aggregate topic stats."""
        buckets: Dict[str, _TopicStatsBucket] = {}

        def get_bucket(
            topic_key: str,
            display_label: str,
            is_explicit: bool,
        ) -> _TopicStatsBucket:
            existing = buckets.get(topic_key)
            if existing is None:
                existing = _TopicStatsBucket(
                    topic_key=topic_key,
                    display_label=display_label,
                    has_explicit_topic=is_explicit,
                )
                buckets[topic_key] = existing
            else:
                existing.display_label = _choose_preferred_display_label(
                    existing.display_label, display_label
                )
                if is_explicit:
                    existing.has_explicit_topic = True
            return existing

        # 1. Query user's quiz attempts with quiz, document, answers, and questions
        attempts_stmt = (
            select(QuizAttempt)
            .join(Quiz, QuizAttempt.quiz_id == Quiz.id)
            .options(
                selectinload(QuizAttempt.quiz).selectinload(Quiz.document),
                selectinload(QuizAttempt.answers).selectinload(QuizAnswer.question),
            )
            .where(QuizAttempt.user_id == user_id, Quiz.user_id == user_id)
        )
        if document_id is not None:
            attempts_stmt = attempts_stmt.where(Quiz.document_id == document_id)

        attempts = list((await session.execute(attempts_stmt)).scalars().all())

        total_quizzes_taken = len(attempts)
        total_quiz_correct = 0
        total_quiz_questions = 0

        for attempt in attempts:
            quiz = attempt.quiz
            if quiz is None:
                continue
            total_quiz_correct += attempt.score
            total_quiz_questions += attempt.total_questions

            doc = quiz.__dict__.get("document")
            for ans in attempt.answers:
                resolved = self._resolve_quiz_answer_topic(quiz, ans)
                if resolved is None:
                    continue
                t_key, t_label, is_explicit = resolved
                bucket = get_bucket(t_key, t_label, is_explicit)
                bucket.attempt_ids.add(attempt.id)
                bucket.questions_answered += 1
                if ans.is_correct:
                    bucket.questions_correct += 1
                bucket.document_ids.add(quiz.document_id)
                if doc is not None and doc.original_filename:
                    bucket.source_filenames.add(doc.original_filename)
                bucket.touch_activity(attempt.submitted_at)

        overall_quiz_accuracy = (
            round((total_quiz_correct / total_quiz_questions) * 100.0, 2)
            if total_quiz_questions > 0
            else None
        )

        # 2. Query user's flashcard sets, cards, and reviews
        fc_stmt = (
            select(FlashcardSet)
            .options(
                selectinload(FlashcardSet.document),
                selectinload(FlashcardSet.cards).selectinload(Flashcard.review),
            )
            .where(FlashcardSet.user_id == user_id)
        )
        if document_id is not None:
            fc_stmt = fc_stmt.where(FlashcardSet.document_id == document_id)

        fc_sets = list((await session.execute(fc_stmt)).scalars().all())

        total_flashcards_tracked = 0
        total_flashcards_known = 0
        total_flashcards_learning = 0

        for fc_set in fc_sets:
            resolved = self._resolve_flashcard_topic(fc_set)
            doc = fc_set.__dict__.get("document")

            for card in fc_set.cards:
                total_flashcards_tracked += 1
                rev = card.__dict__.get("review")
                status = rev.status if rev is not None else FlashcardReviewStatus.NEW.value
                rev_count = rev.review_count if rev is not None else 0
                last_rev = rev.last_reviewed_at if rev is not None else None

                if status == FlashcardReviewStatus.KNOWN.value:
                    total_flashcards_known += 1
                elif status == FlashcardReviewStatus.LEARNING.value:
                    total_flashcards_learning += 1

                if resolved is None:
                    continue
                t_key, t_label, is_explicit = resolved
                bucket = get_bucket(t_key, t_label, is_explicit)
                bucket.flashcards_total += 1
                bucket.flashcard_reviews_total += rev_count
                if fc_set.document_id is not None:
                    bucket.document_ids.add(fc_set.document_id)
                if doc is not None and doc.original_filename:
                    bucket.source_filenames.add(doc.original_filename)
                bucket.touch_activity(last_rev)

                if status == FlashcardReviewStatus.NEW.value:
                    bucket.flashcards_new += 1
                elif status == FlashcardReviewStatus.LEARNING.value:
                    bucket.flashcards_learning += 1
                    if rev_count >= 2:
                        bucket.flashcards_repeated_struggle += 1
                elif status == FlashcardReviewStatus.KNOWN.value:
                    bucket.flashcards_known += 1

                struggle = self._compute_flashcard_struggle(status, rev_count)
                if struggle is not None:
                    bucket.flashcard_struggle_sum += struggle

        # 3. Compute deterministic weakness scores, mastery levels, and adaptive difficulty
        items: List[WeakTopicItem] = []
        for bucket in buckets.values():
            quiz_error_rate: Optional[float] = None
            quiz_accuracy: Optional[float] = None
            if bucket.questions_answered > 0:
                acc_ratio = bucket.questions_correct / bucket.questions_answered
                quiz_accuracy = round(acc_ratio * 100.0, 2)
                quiz_error_rate = 1.0 - acc_ratio

            reviewed_cards = bucket.flashcards_learning + bucket.flashcards_known
            flashcard_struggle_rate: Optional[float] = None
            if reviewed_cards > 0:
                flashcard_struggle_rate = bucket.flashcard_struggle_sum / reviewed_cards

            if quiz_error_rate is not None and flashcard_struggle_rate is not None:
                weakness_score = round(
                    (self.QUIZ_SIGNAL_WEIGHT * quiz_error_rate)
                    + (self.FLASHCARD_SIGNAL_WEIGHT * flashcard_struggle_rate),
                    4,
                )
            elif quiz_error_rate is not None:
                weakness_score = round(quiz_error_rate, 4)
            elif flashcard_struggle_rate is not None:
                weakness_score = round(flashcard_struggle_rate, 4)
            else:
                weakness_score = 0.0

            mastery_level = self._classify_mastery(weakness_score)
            rec_difficulty = self._select_adaptive_difficulty(
                weakness_score=weakness_score,
                mastery_level=mastery_level,
                preferred_difficulty=preferred_difficulty,
            )

            items.append(
                WeakTopicItem(
                    topic=bucket.display_label,
                    mastery_level=mastery_level,
                    weakness_score=weakness_score,
                    recommended_difficulty=rec_difficulty,
                    quiz_attempts_count=len(bucket.attempt_ids),
                    questions_answered=bucket.questions_answered,
                    questions_correct=bucket.questions_correct,
                    quiz_accuracy=quiz_accuracy,
                    flashcards_total=bucket.flashcards_total,
                    flashcards_new=bucket.flashcards_new,
                    flashcards_learning=bucket.flashcards_learning,
                    flashcards_repeated_struggle=bucket.flashcards_repeated_struggle,
                    flashcards_known=bucket.flashcards_known,
                    flashcard_reviews_total=bucket.flashcard_reviews_total,
                    document_ids=sorted(bucket.document_ids, key=str),
                    source_filenames=sorted(bucket.source_filenames),
                    last_activity_at=bucket.last_activity_at,
                )
            )

        # Rank weakest first, breaking ties by total activity volume
        items.sort(
            key=lambda x: (
                x.weakness_score,
                x.questions_answered + x.flashcard_reviews_total,
                x.topic.casefold(),
            ),
            reverse=True,
        )
        return (
            items,
            total_quizzes_taken,
            overall_quiz_accuracy,
            total_flashcards_tracked,
            total_flashcards_known,
            total_flashcards_learning,
        )

    def _build_recommendations(
        self,
        ranked_topics: List[WeakTopicItem],
        explanation_style: ExplanationStyle,
        preferred_difficulty: LearningDifficulty,
        preferred_language: str,
        learning_goals: List[str],
        subjects_of_interest: List[str],
        max_recommendations: int = 5,
    ) -> List[StudyRecommendation]:
        """Generate prioritized, data-driven study recommendations tailored to user profile."""
        recommendations: List[StudyRecommendation] = []
        actionable_topics = [
            t for t in ranked_topics if t.mastery_level in (MasteryLevel.WEAK, MasteryLevel.MODERATE)
        ]

        if not actionable_topics:
            starter_difficulty = (
                QuizDifficulty.EASY
                if preferred_difficulty == LearningDifficulty.BEGINNER
                else QuizDifficulty.MEDIUM
            )
            goal_note = f" aligned with your goal '{learning_goals[0]}'" if learning_goals else ""
            recommendations.append(
                StudyRecommendation(
                    action_type=RecommendationActionType.PRACTICE_QUIZ,
                    topic=subjects_of_interest[0] if subjects_of_interest else None,
                    document_id=ranked_topics[0].document_ids[0] if ranked_topics and ranked_topics[0].document_ids else None,
                    recommended_difficulty=starter_difficulty,
                    title="Take a diagnostic practice quiz",
                    reason=(
                        "No weak topics detected yet. Complete a short practice quiz or review "
                        f"flashcards{goal_note} to calibrate your topic mastery."
                    ),
                    suggested_explanation_style=explanation_style,
                    suggested_language=preferred_language,
                )
            )
            return recommendations

        for item in actionable_topics[:max_recommendations]:
            primary_doc = item.document_ids[0] if item.document_ids else None
            # Choose the best remediation modality based on weakness signals
            if item.flashcards_repeated_struggle > 0 and (
                item.quiz_accuracy is None or item.flashcards_repeated_struggle >= item.questions_answered
            ):
                recommendations.append(
                    StudyRecommendation(
                        action_type=RecommendationActionType.TUTOR_SESSION,
                        topic=item.topic,
                        document_id=primary_doc,
                        recommended_difficulty=item.recommended_difficulty,
                        title=f"Review '{item.topic}' with Personalized Tutor",
                        reason=(
                            f"You have {item.flashcards_repeated_struggle} flashcard(s) with repeated "
                            f"'learning' reviews on '{item.topic}'. Request a {explanation_style.value} "
                            f"explanation in {preferred_language} to strengthen understanding."
                        ),
                        suggested_explanation_style=explanation_style,
                        suggested_language=preferred_language,
                    )
                )
            elif item.quiz_accuracy is not None and item.quiz_accuracy < 60.0:
                recommendations.append(
                    StudyRecommendation(
                        action_type=RecommendationActionType.PRACTICE_FLASHCARDS,
                        topic=item.topic,
                        document_id=primary_doc,
                        recommended_difficulty=item.recommended_difficulty,
                        title=f"Drill core concepts in '{item.topic}'",
                        reason=(
                            f"Quiz accuracy on '{item.topic}' is {item.quiz_accuracy:.1f}% "
                            f"({item.questions_correct}/{item.questions_answered}). Review targeted "
                            f"{item.recommended_difficulty.value} flashcards before re-testing."
                        ),
                        suggested_explanation_style=explanation_style,
                        suggested_language=preferred_language,
                    )
                )
            else:
                recommendations.append(
                    StudyRecommendation(
                        action_type=RecommendationActionType.PRACTICE_QUIZ,
                        topic=item.topic,
                        document_id=primary_doc,
                        recommended_difficulty=item.recommended_difficulty,
                        title=f"Practice '{item.topic}' at {item.recommended_difficulty.value} difficulty",
                        reason=(
                            f"'{item.topic}' is currently classified as {item.mastery_level.value} "
                            f"(weakness score {item.weakness_score:.2f}). A targeted practice quiz "
                            "will reinforce active recall."
                        ),
                        suggested_explanation_style=explanation_style,
                        suggested_language=preferred_language,
                    )
                )

            if len(recommendations) >= max_recommendations:
                break

        return recommendations

    async def get_weak_topics(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID] = None,
        min_weakness_score: float = 0.2,
        limit: int = 10,
    ) -> WeakTopicsResponse:
        """Analyze user quiz & flashcard performance and return ranked weak/moderate topics."""
        _, _, preferred_difficulty, _, _, _ = await self._load_profile_settings(session, user_id)
        (
            all_topics,
            _,
            _,
            _,
            _,
            _,
        ) = await self._aggregate_topic_performance(
            session=session,
            user_id=user_id,
            preferred_difficulty=preferred_difficulty,
            document_id=document_id,
        )

        filtered = [t for t in all_topics if t.weakness_score >= min_weakness_score][:limit]
        return WeakTopicsResponse(
            total_topics_analyzed=len(all_topics),
            weak_topics=filtered,
        )

    async def get_adaptive_overview(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID] = None,
    ) -> AdaptiveOverviewResponse:
        """Return holistic mastery summary, top weak topics, and personalized recommendations."""
        (
            profile_found,
            explanation_style,
            preferred_difficulty,
            preferred_language,
            learning_goals,
            subjects_of_interest,
        ) = await self._load_profile_settings(session, user_id)

        (
            all_topics,
            total_quizzes_taken,
            overall_quiz_accuracy,
            total_flashcards_tracked,
            total_flashcards_known,
            total_flashcards_learning,
        ) = await self._aggregate_topic_performance(
            session=session,
            user_id=user_id,
            preferred_difficulty=preferred_difficulty,
            document_id=document_id,
        )

        weak_count = sum(1 for t in all_topics if t.mastery_level == MasteryLevel.WEAK)
        moderate_count = sum(1 for t in all_topics if t.mastery_level == MasteryLevel.MODERATE)
        strong_count = sum(1 for t in all_topics if t.mastery_level == MasteryLevel.STRONG)

        top_weak = [
            t for t in all_topics if t.mastery_level in (MasteryLevel.WEAK, MasteryLevel.MODERATE)
        ][:5]

        recommendations = self._build_recommendations(
            ranked_topics=all_topics,
            explanation_style=explanation_style,
            preferred_difficulty=preferred_difficulty,
            preferred_language=preferred_language,
            learning_goals=learning_goals,
            subjects_of_interest=subjects_of_interest,
        )

        return AdaptiveOverviewResponse(
            total_quizzes_taken=total_quizzes_taken,
            overall_quiz_accuracy=overall_quiz_accuracy,
            total_flashcards_tracked=total_flashcards_tracked,
            flashcards_known=total_flashcards_known,
            flashcards_learning=total_flashcards_learning,
            total_topics_analyzed=len(all_topics),
            weak_topics_count=weak_count,
            moderate_topics_count=moderate_count,
            strong_topics_count=strong_count,
            profile_found=profile_found,
            preferred_difficulty=preferred_difficulty,
            preferred_explanation_style=explanation_style,
            preferred_language=preferred_language,
            top_weak_topics=top_weak,
            recommendations=recommendations,
        )

    async def _resolve_practice_target(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        requested_topic: Optional[str],
        requested_document_id: Optional[uuid.UUID],
    ) -> Tuple[Optional[str], Optional[uuid.UUID], QuizDifficulty]:
        """Determine target (topic, document_id, adaptive_difficulty) from user performance + profile."""
        _, _, preferred_difficulty, _, _, _ = await self._load_profile_settings(session, user_id)
        all_topics, _, _, _, _, _ = await self._aggregate_topic_performance(
            session=session,
            user_id=user_id,
            preferred_difficulty=preferred_difficulty,
            document_id=requested_document_id,
        )

        # Case 1: Specific topic provided by user
        if requested_topic:
            norm = _normalize_topic_label(requested_topic)
            assert norm is not None
            topic_key, clean_topic = norm
            matched = next((t for t in all_topics if t.topic.casefold() == topic_key), None)
            if matched is not None:
                resolved_doc = requested_document_id or (matched.document_ids[0] if matched.document_ids else None)
                return clean_topic, resolved_doc, matched.recommended_difficulty
            default_diff = (
                QuizDifficulty.EASY
                if preferred_difficulty == LearningDifficulty.BEGINNER
                else QuizDifficulty.MEDIUM
            )
            return clean_topic, requested_document_id, default_diff

        # Case 2: No topic provided -> pick highest-priority weak/moderate topic
        prioritized = next(
            (t for t in all_topics if t.mastery_level in (MasteryLevel.WEAK, MasteryLevel.MODERATE)),
            None,
        )
        if prioritized is not None:
            resolved_doc = requested_document_id or (
                prioritized.document_ids[0] if prioritized.document_ids else None
            )
            return prioritized.topic, resolved_doc, prioritized.recommended_difficulty

        # Case 3: No weak topics yet, but document_id explicitly supplied
        if requested_document_id is not None:
            default_diff = (
                QuizDifficulty.EASY
                if preferred_difficulty == LearningDifficulty.BEGINNER
                else QuizDifficulty.MEDIUM
            )
            return None, requested_document_id, default_diff

        raise AdaptiveNoTargetTopicError(
            "No weak topics detected yet. Specify a 'topic' or 'document_id', "
            "or complete a quiz/flashcard session first."
        )

    async def generate_adaptive_practice_quiz(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        request: AdaptivePracticeQuizRequest,
    ):
        """Generate a targeted practice quiz reusing QuizGenerationService."""
        target_topic, target_doc_id, adaptive_difficulty = await self._resolve_practice_target(
            session=session,
            user_id=user_id,
            requested_topic=request.topic,
            requested_document_id=request.document_id,
        )
        if target_doc_id is None:
            raise AdaptiveNoTargetTopicError(
                "Could not resolve a source document for this topic. Please specify 'document_id'."
            )

        chosen_difficulty = request.difficulty or adaptive_difficulty
        title = (
            f"Adaptive Practice Quiz: {target_topic}"
            if target_topic
            else "Adaptive Practice Quiz"
        )
        return await self.quiz_generation_service.generate_quiz(
            session=session,
            user_id=user_id,
            document_id=target_doc_id,
            question_type=request.question_type,
            difficulty=chosen_difficulty,
            num_questions=request.num_questions,
            topic=target_topic,
            title=title,
        )

    async def generate_adaptive_practice_flashcards(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        request: AdaptivePracticeFlashcardsRequest,
    ):
        """Generate a targeted remediation flashcard set reusing FlashcardService."""
        target_topic, target_doc_id, adaptive_quiz_diff = await self._resolve_practice_target(
            session=session,
            user_id=user_id,
            requested_topic=request.topic,
            requested_document_id=request.document_id,
        )
        chosen_difficulty = request.difficulty or FlashcardDifficulty(adaptive_quiz_diff.value)
        title = (
            f"Adaptive Review Deck: {target_topic}"
            if target_topic
            else "Adaptive Review Deck"
        )
        return await self.flashcard_service.generate_flashcard_set(
            session=session,
            user_id=user_id,
            card_type=request.card_type,
            difficulty=chosen_difficulty,
            num_cards=request.num_cards,
            document_id=target_doc_id,
            topic=target_topic,
            title=title,
        )
