"""Deterministic, explainable Next-Step Learning Recommendations & Daily Study Plan service.

Phase 5.5: Next-Step Learning Recommendations (zero new DB tables or migrations).
Reuses AdaptiveLearningService (Phase 5.3), LearningProfileService (Phase 5.1),
and existing Note, Quiz, FlashcardSet, Document, and LearningSession models.
"""
from dataclasses import dataclass
import logging
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.flashcard import Flashcard, FlashcardSet
from app.db.models.learning_session import LearningSession
from app.db.models.note import Note
from app.db.models.quiz import Quiz
from app.schemas.adaptive import MasteryLevel, WeakTopicItem
from app.schemas.flashcard import FlashcardReviewStatus
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty
from app.schemas.note import NoteType
from app.schemas.quiz import QuizDifficulty
from app.schemas.recommendations import (
    NextStepActionType,
    NextStepRecommendation,
    NextStepRecommendationsResponse,
    RecommendationPriority,
    StudyPlanResponse,
)
from app.services.adaptive_service import AdaptiveLearningService, _normalize_topic_label
from app.services.learning_profile_service import (
    LearningProfileNotFoundError,
    LearningProfileService,
)

logger = logging.getLogger(__name__)


@dataclass
class _ProfileSnapshot:
    profile_found: bool
    daily_study_goal_minutes: int
    explanation_style: ExplanationStyle
    preferred_difficulty: LearningDifficulty
    preferred_language: str
    learning_goals: List[str]
    subjects_of_interest: List[str]


@dataclass
class _PendingDeckInfo:
    fc_set: FlashcardSet
    new_cards: int
    learning_cards: int
    repeated_struggle_cards: int
    known_cards: int

    @property
    def pending_count(self) -> int:
        return self.new_cards + self.learning_cards


@dataclass
class _StudySignals:
    weak_topics: List[WeakTopicItem]
    unfinished_quizzes: List[Quiz]
    pending_decks: List[_PendingDeckInfo]
    indexed_docs: List[Document]
    uncovered_docs: List[Document]
    recent_sessions: List[LearningSession]
    note_keys: Set[Tuple[uuid.UUID, str]]  # (document_id, note_type or topic_key)
    revision_doc_ids: Set[uuid.UUID]


class RecommendationsService:
    """Generates prioritized next-step study recommendations and time-boxed daily plans."""

    GOAL_ALIGNMENT_BONUS: float = 10.0
    HIGH_PRIORITY_THRESHOLD: float = 70.0
    MEDIUM_PRIORITY_THRESHOLD: float = 50.0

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

    async def _load_profile(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> _ProfileSnapshot:
        """Load StudentLearningProfile or return sensible defaults without creating DB records."""
        try:
            profile = await self.profile_service.get_profile(session=session, user_id=user_id)
            return _ProfileSnapshot(
                profile_found=True,
                daily_study_goal_minutes=profile.daily_study_goal_minutes,
                explanation_style=ExplanationStyle(profile.preferred_explanation_style),
                preferred_difficulty=LearningDifficulty(profile.preferred_difficulty),
                preferred_language=profile.preferred_language,
                learning_goals=list(profile.learning_goals or []),
                subjects_of_interest=list(profile.subjects_of_interest or []),
            )
        except LearningProfileNotFoundError:
            return _ProfileSnapshot(
                profile_found=False,
                daily_study_goal_minutes=30,
                explanation_style=ExplanationStyle.SIMPLE,
                preferred_difficulty=LearningDifficulty.INTERMEDIATE,
                preferred_language="English",
                learning_goals=[],
                subjects_of_interest=[],
            )

    def _matches_goals_or_subjects(
        self,
        topic: Optional[str],
        filename: Optional[str],
        profile: _ProfileSnapshot,
    ) -> Optional[str]:
        """Return matching goal/subject label if topic or filename aligns with student preferences."""
        targets = [t.strip().casefold() for t in (topic, filename) if t and len(t.strip()) >= 3]
        if not targets:
            return None

        for interest in [*profile.subjects_of_interest, *profile.learning_goals]:
            needle = interest.strip().casefold()
            if len(needle) < 3:
                continue
            for target in targets:
                if needle in target or target in needle:
                    return interest
        return None

    def _apply_goal_bonus(
        self,
        base_score: float,
        topic: Optional[str],
        filename: Optional[str],
        profile: _ProfileSnapshot,
    ) -> Tuple[float, Optional[str]]:
        matched = self._matches_goals_or_subjects(topic, filename, profile)
        if matched is None:
            return round(min(100.0, base_score), 2), None
        return round(min(100.0, base_score + self.GOAL_ALIGNMENT_BONUS), 2), matched

    def _classify_priority(self, score: float) -> RecommendationPriority:
        if score >= self.HIGH_PRIORITY_THRESHOLD:
            return RecommendationPriority.HIGH
        if score >= self.MEDIUM_PRIORITY_THRESHOLD:
            return RecommendationPriority.MEDIUM
        return RecommendationPriority.LOW

    def _topic_key(self, raw: Optional[str]) -> Optional[str]:
        norm = _normalize_topic_label(raw)
        return norm[0] if norm is not None else None

    async def _fetch_study_signals(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID] = None,
    ) -> _StudySignals:
        """Gather cross-feature learning signals strictly scoped to user_id."""
        # 1. Reuse Phase 5.3 AdaptiveLearningService for all topic performance & weakness scoring
        weak_resp = await self.adaptive_service.get_weak_topics(
            session=session,
            user_id=user_id,
            document_id=document_id,
            min_weakness_score=0.0,
            limit=50,
        )

        # 2. Fetch user's quizzes to find unattempted quizzes & covered documents
        quiz_stmt = (
            select(Quiz)
            .options(
                selectinload(Quiz.attempts),
                selectinload(Quiz.questions),
                selectinload(Quiz.document),
            )
            .where(Quiz.user_id == user_id)
            .order_by(Quiz.created_at.desc())
        )
        if document_id is not None:
            quiz_stmt = quiz_stmt.where(Quiz.document_id == document_id)
        quizzes = list((await session.execute(quiz_stmt)).scalars().all())

        unfinished_quizzes = [
            q for q in quizzes if len(q.attempts) == 0 and len(q.questions) > 0
        ]
        covered_doc_ids: Set[uuid.UUID] = {q.document_id for q in quizzes}

        # 3. Fetch user's flashcard sets to detect pending (new/learning) decks
        fc_stmt = (
            select(FlashcardSet)
            .options(
                selectinload(FlashcardSet.document),
                selectinload(FlashcardSet.cards).selectinload(Flashcard.review),
            )
            .where(FlashcardSet.user_id == user_id)
            .order_by(FlashcardSet.updated_at.desc())
        )
        if document_id is not None:
            fc_stmt = fc_stmt.where(FlashcardSet.document_id == document_id)
        fc_sets = list((await session.execute(fc_stmt)).scalars().all())

        pending_decks: List[_PendingDeckInfo] = []
        for fc_set in fc_sets:
            if fc_set.document_id is not None:
                covered_doc_ids.add(fc_set.document_id)
            new_c = 0
            learn_c = 0
            rep_c = 0
            known_c = 0
            for card in fc_set.cards:
                rev = card.__dict__.get("review")
                st = rev.status if rev is not None else FlashcardReviewStatus.NEW.value
                rc = rev.review_count if rev is not None else 0
                if st == FlashcardReviewStatus.NEW.value:
                    new_c += 1
                elif st == FlashcardReviewStatus.LEARNING.value:
                    learn_c += 1
                    if rc >= 2:
                        rep_c += 1
                elif st == FlashcardReviewStatus.KNOWN.value:
                    known_c += 1
            if (new_c + learn_c) > 0:
                pending_decks.append(
                    _PendingDeckInfo(
                        fc_set=fc_set,
                        new_cards=new_c,
                        learning_cards=learn_c,
                        repeated_struggle_cards=rep_c,
                        known_cards=known_c,
                    )
                )

        # 4. Fetch existing notes for coverage detection
        note_stmt = select(Note).where(Note.user_id == user_id)
        if document_id is not None:
            note_stmt = note_stmt.where(Note.document_id == document_id)
        notes = list((await session.execute(note_stmt)).scalars().all())

        note_keys: Set[Tuple[uuid.UUID, str]] = set()
        revision_doc_ids: Set[uuid.UUID] = set()
        for n in notes:
            covered_doc_ids.add(n.document_id)
            if n.note_type == NoteType.REVISION_NOTES.value:
                revision_doc_ids.add(n.document_id)
            if n.topic:
                tk = self._topic_key(n.topic)
                if tk:
                    note_keys.add((n.document_id, tk))

        # 5. Fetch recent LearningSessions
        sess_stmt = (
            select(LearningSession)
            .options(selectinload(LearningSession.messages))
            .where(LearningSession.user_id == user_id)
            .order_by(LearningSession.updated_at.desc())
            .limit(10)
        )
        all_sessions = list((await session.execute(sess_stmt)).scalars().all())

        recent_sessions: List[LearningSession] = []
        for ls in all_sessions:
            ls_docs = [uuid.UUID(str(d)) for d in (ls.document_ids or [])]
            for d_id in ls_docs:
                covered_doc_ids.add(d_id)
            if document_id is None or document_id in ls_docs:
                recent_sessions.append(ls)

        # 6. Fetch indexed documents and detect uncovered documents
        doc_stmt = (
            select(Document)
            .join(DocumentIndexState, Document.id == DocumentIndexState.document_id)
            .where(
                Document.user_id == user_id,
                DocumentIndexState.status == "indexed",
                DocumentIndexState.active_version > 0,
            )
            .order_by(Document.created_at.desc())
        )
        if document_id is not None:
            doc_stmt = doc_stmt.where(Document.id == document_id)
        indexed_docs = list((await session.execute(doc_stmt)).scalars().all())
        uncovered_docs = [d for d in indexed_docs if d.id not in covered_doc_ids]

        return _StudySignals(
            weak_topics=weak_resp.weak_topics,
            unfinished_quizzes=unfinished_quizzes,
            pending_decks=pending_decks,
            indexed_docs=indexed_docs,
            uncovered_docs=uncovered_docs,
            recent_sessions=recent_sessions,
            note_keys=note_keys,
            revision_doc_ids=revision_doc_ids,
        )

    def _find_matching_quiz(
        self,
        quizzes: Sequence[Quiz],
        topic_key: Optional[str],
        doc_ids: Sequence[uuid.UUID],
    ) -> Optional[Quiz]:
        for q in quizzes:
            q_tk = self._topic_key(q.topic)
            if (topic_key and q_tk == topic_key) or (q.document_id in doc_ids and q_tk is None):
                return q
        return None

    def _find_matching_deck(
        self,
        decks: Sequence[_PendingDeckInfo],
        topic_key: Optional[str],
        doc_ids: Sequence[uuid.UUID],
    ) -> Optional[_PendingDeckInfo]:
        for info in decks:
            d_tk = self._topic_key(info.fc_set.topic)
            if (topic_key and d_tk == topic_key) or (
                info.fc_set.document_id is not None
                and info.fc_set.document_id in doc_ids
                and d_tk is None
            ):
                return info
        return None

    def _find_matching_session(
        self,
        sessions: Sequence[LearningSession],
        topic_key: Optional[str],
        doc_ids: Sequence[uuid.UUID],
    ) -> Optional[LearningSession]:
        for ls in sessions:
            ls_tk = self._topic_key(ls.topic)
            ls_docs = [uuid.UUID(str(d)) for d in (ls.document_ids or [])]
            if (topic_key and ls_tk == topic_key) or any(d in ls_docs for d in doc_ids):
                return ls
        return None

    def _default_quiz_difficulty(self, profile: _ProfileSnapshot) -> QuizDifficulty:
        if profile.preferred_difficulty == LearningDifficulty.BEGINNER:
            return QuizDifficulty.EASY
        if profile.preferred_difficulty == LearningDifficulty.ADVANCED:
            return QuizDifficulty.HARD
        return QuizDifficulty.MEDIUM

    def _make_recommendation(
        self,
        score: float,
        action_type: NextStepActionType,
        title: str,
        reason: str,
        estimated_minutes: int,
        profile: _ProfileSnapshot,
        target_endpoint: str,
        suggested_payload: Dict[str, Any],
        topic: Optional[str] = None,
        document_id: Optional[uuid.UUID] = None,
        source_filename: Optional[str] = None,
        existing_resource_id: Optional[uuid.UUID] = None,
        recommended_difficulty: Optional[QuizDifficulty] = None,
    ) -> NextStepRecommendation:
        return NextStepRecommendation(
            priority=self._classify_priority(score),
            priority_score=round(min(100.0, max(0.0, score)), 2),
            action_type=action_type,
            title=title,
            reason=reason,
            estimated_minutes=max(1, estimated_minutes),
            topic=topic,
            document_id=document_id,
            source_filename=source_filename,
            existing_resource_id=existing_resource_id,
            recommended_difficulty=recommended_difficulty,
            suggested_explanation_style=profile.explanation_style,
            suggested_language=profile.preferred_language,
            target_endpoint=target_endpoint,
            suggested_payload=suggested_payload,
        )

    def _build_candidates(
        self,
        signals: _StudySignals,
        profile: _ProfileSnapshot,
        document_id_filter: Optional[uuid.UUID],
    ) -> List[NextStepRecommendation]:
        candidates: List[NextStepRecommendation] = []
        claimed_quiz_ids: Set[uuid.UUID] = set()
        claimed_deck_ids: Set[uuid.UUID] = set()
        claimed_session_ids: Set[uuid.UUID] = set()

        # 1. Weak & Moderate Topics
        for item in signals.weak_topics:
            if item.mastery_level not in (MasteryLevel.WEAK, MasteryLevel.MODERATE):
                continue
            primary_doc = item.document_ids[0] if item.document_ids else None
            primary_file = item.source_filenames[0] if item.source_filenames else None
            t_key = self._topic_key(item.topic)

            if item.mastery_level == MasteryLevel.WEAK:
                base_score = 75.0 + (item.weakness_score * 20.0)
                score, matched_goal = self._apply_goal_bonus(base_score, item.topic, primary_file, profile)
                goal_suffix = f" Aligns with your goal/subject '{matched_goal}'." if matched_goal else ""

                # Prefer existing unfinished artifacts over generating redundant ones
                matching_quiz = self._find_matching_quiz(signals.unfinished_quizzes, t_key, item.document_ids)
                if matching_quiz is not None:
                    claimed_quiz_ids.add(matching_quiz.id)
                    est_min = max(5, min(20, len(matching_quiz.questions) * 2))
                    candidates.append(
                        self._make_recommendation(
                            score=score,
                            action_type=NextStepActionType.COMPLETE_EXISTING_QUIZ,
                            title=f"Complete pending quiz on '{item.topic}'",
                            reason=(
                                f"'{item.topic}' is currently weak (weakness score {item.weakness_score:.2f}) "
                                f"and you already have an unattempted quiz '{matching_quiz.title}'.{goal_suffix}"
                            ),
                            estimated_minutes=est_min,
                            profile=profile,
                            topic=item.topic,
                            document_id=matching_quiz.document_id,
                            source_filename=matching_quiz.source_filename or primary_file,
                            existing_resource_id=matching_quiz.id,
                            recommended_difficulty=QuizDifficulty(matching_quiz.difficulty),
                            target_endpoint=f"/api/v1/quizzes/{matching_quiz.id}",
                            suggested_payload={},
                        )
                    )
                    continue

                matching_deck = self._find_matching_deck(signals.pending_decks, t_key, item.document_ids)
                if matching_deck is not None and (
                    item.flashcards_repeated_struggle == 0 or matching_deck.new_cards > 0
                ):
                    claimed_deck_ids.add(matching_deck.fc_set.id)
                    est_min = max(5, min(15, matching_deck.pending_count))
                    candidates.append(
                        self._make_recommendation(
                            score=score,
                            action_type=NextStepActionType.REVIEW_EXISTING_FLASHCARDS,
                            title=f"Review pending flashcards on '{item.topic}'",
                            reason=(
                                f"'{item.topic}' is a priority weak area and '{matching_deck.fc_set.title}' has "
                                f"{matching_deck.pending_count} unmastered card(s) ready for review.{goal_suffix}"
                            ),
                            estimated_minutes=est_min,
                            profile=profile,
                            topic=item.topic,
                            document_id=matching_deck.fc_set.document_id or primary_doc,
                            source_filename=matching_deck.fc_set.source_filename or primary_file,
                            existing_resource_id=matching_deck.fc_set.id,
                            recommended_difficulty=item.recommended_difficulty,
                            target_endpoint=f"/api/v1/flashcards/{matching_deck.fc_set.id}",
                            suggested_payload={},
                        )
                    )
                    continue

                # Repeated flashcard struggles -> guided tutor explanation (resume session if one exists)
                if item.flashcards_repeated_struggle > 0:
                    matching_sess = self._find_matching_session(signals.recent_sessions, t_key, item.document_ids)
                    if matching_sess is not None:
                        claimed_session_ids.add(matching_sess.id)
                        payload: Dict[str, Any] = {
                            "question": f"Help me understand {item.topic} with concrete examples.",
                            "top_k": 5,
                        }
                        if primary_doc is not None:
                            payload["document_ids"] = [str(primary_doc)]
                        candidates.append(
                            self._make_recommendation(
                                score=score,
                                action_type=NextStepActionType.RESUME_TUTOR_SESSION,
                                title=f"Resume tutor session on '{item.topic}'",
                                reason=(
                                    f"{item.flashcards_repeated_struggle} flashcard(s) on '{item.topic}' show repeated "
                                    f"'learning' reviews. Continue session '{matching_sess.title}' in "
                                    f"{profile.preferred_language}.{goal_suffix}"
                                ),
                                estimated_minutes=10,
                                profile=profile,
                                topic=item.topic,
                                document_id=primary_doc,
                                source_filename=primary_file,
                                existing_resource_id=matching_sess.id,
                                recommended_difficulty=item.recommended_difficulty,
                                target_endpoint=f"/api/v1/tutor/sessions/{matching_sess.id}/messages",
                                suggested_payload=payload,
                            )
                        )
                        continue

                    tutor_payload: Dict[str, Any] = {
                        "question": f"Explain {item.topic} clearly so I can overcome key misconceptions.",
                        "top_k": 5,
                    }
                    if primary_doc is not None:
                        tutor_payload["document_ids"] = [str(primary_doc)]
                    candidates.append(
                        self._make_recommendation(
                            score=score,
                            action_type=NextStepActionType.TUTOR_SESSION,
                            title=f"Get a personalized tutor explanation for '{item.topic}'",
                            reason=(
                                f"Repeated flashcard struggles detected on '{item.topic}'. Request a "
                                f"{profile.explanation_style.value} breakdown in {profile.preferred_language}.{goal_suffix}"
                            ),
                            estimated_minutes=10,
                            profile=profile,
                            topic=item.topic,
                            document_id=primary_doc,
                            source_filename=primary_file,
                            recommended_difficulty=item.recommended_difficulty,
                            target_endpoint="/api/v1/tutor/ask",
                            suggested_payload=tutor_payload,
                        )
                    )
                    continue

                # Low quiz accuracy and no revision notes yet -> generate revision notes
                has_revision_notes = primary_doc is not None and (
                    primary_doc in signals.revision_doc_ids
                    or (t_key is not None and (primary_doc, t_key) in signals.note_keys)
                )
                if primary_doc is not None and not has_revision_notes and (
                    item.quiz_accuracy is not None and item.quiz_accuracy < 60.0
                ):
                    candidates.append(
                        self._make_recommendation(
                            score=score,
                            action_type=NextStepActionType.GENERATE_NOTES,
                            title=f"Generate revision notes for '{item.topic}'",
                            reason=(
                                f"Quiz accuracy on '{item.topic}' is {item.quiz_accuracy:.1f}% "
                                f"({item.questions_correct}/{item.questions_answered}) and no revision notes "
                                f"exist yet.{goal_suffix}"
                            ),
                            estimated_minutes=10,
                            profile=profile,
                            topic=item.topic,
                            document_id=primary_doc,
                            source_filename=primary_file,
                            recommended_difficulty=item.recommended_difficulty,
                            target_endpoint="/api/v1/notes/generate",
                            suggested_payload={
                                "document_id": str(primary_doc),
                                "note_type": NoteType.REVISION_NOTES.value,
                                "topic": item.topic,
                            },
                        )
                    )
                    continue

                # Default weak-topic action -> adaptive practice quiz
                quiz_payload: Dict[str, Any] = {
                    "topic": item.topic,
                    "question_type": "mcq",
                    "difficulty": item.recommended_difficulty.value,
                    "num_questions": 5,
                }
                if primary_doc is not None:
                    quiz_payload["document_id"] = str(primary_doc)
                candidates.append(
                    self._make_recommendation(
                        score=score,
                        action_type=NextStepActionType.PRACTICE_QUIZ,
                        title=f"Take an {item.recommended_difficulty.value} practice quiz on '{item.topic}'",
                        reason=(
                            f"'{item.topic}' has a weakness score of {item.weakness_score:.2f}. "
                            f"Targeted practice at {item.recommended_difficulty.value} difficulty will reinforce mastery.{goal_suffix}"
                        ),
                        estimated_minutes=10,
                        profile=profile,
                        topic=item.topic,
                        document_id=primary_doc,
                        source_filename=primary_file,
                        recommended_difficulty=item.recommended_difficulty,
                        target_endpoint="/api/v1/adaptive/practice-quiz",
                        suggested_payload=quiz_payload,
                    )
                )
            else:
                # Moderate topic
                base_score = 55.0 + (item.weakness_score * 20.0)
                score, matched_goal = self._apply_goal_bonus(base_score, item.topic, primary_file, profile)
                goal_suffix = f" Aligns with '{matched_goal}'." if matched_goal else ""
                quiz_payload = {
                    "topic": item.topic,
                    "question_type": "mcq",
                    "difficulty": item.recommended_difficulty.value,
                    "num_questions": 5,
                }
                if primary_doc is not None:
                    quiz_payload["document_id"] = str(primary_doc)
                candidates.append(
                    self._make_recommendation(
                        score=score,
                        action_type=NextStepActionType.PRACTICE_QUIZ,
                        title=f"Reinforce '{item.topic}' with a {item.recommended_difficulty.value} quiz",
                        reason=(
                            f"'{item.topic}' is at moderate mastery (weakness score {item.weakness_score:.2f}). "
                            f"A quick practice quiz can move it to strong mastery.{goal_suffix}"
                        ),
                        estimated_minutes=10,
                        profile=profile,
                        topic=item.topic,
                        document_id=primary_doc,
                        source_filename=primary_file,
                        recommended_difficulty=item.recommended_difficulty,
                        target_endpoint="/api/v1/adaptive/practice-quiz",
                        suggested_payload=quiz_payload,
                    )
                )

        # 2. Remaining Unfinished Quizzes
        for q in signals.unfinished_quizzes:
            if q.id in claimed_quiz_ids:
                continue
            label = q.topic or q.source_filename or q.title
            score, matched_goal = self._apply_goal_bonus(65.0, q.topic, q.source_filename, profile)
            goal_suffix = f" Matches '{matched_goal}'." if matched_goal else ""
            est_min = max(5, min(20, len(q.questions) * 2))
            candidates.append(
                self._make_recommendation(
                    score=score,
                    action_type=NextStepActionType.COMPLETE_EXISTING_QUIZ,
                    title=f"Complete unattempted quiz: {q.title}",
                    reason=(
                        f"You generated '{q.title}' ({len(q.questions)} questions) but have not "
                        f"submitted an attempt yet.{goal_suffix}"
                    ),
                    estimated_minutes=est_min,
                    profile=profile,
                    topic=q.topic,
                    document_id=q.document_id,
                    source_filename=q.source_filename,
                    existing_resource_id=q.id,
                    recommended_difficulty=QuizDifficulty(q.difficulty),
                    target_endpoint=f"/api/v1/quizzes/{q.id}",
                    suggested_payload={},
                )
            )

        # 3. Remaining Pending Flashcard Decks
        for info in signals.pending_decks:
            fc = info.fc_set
            if fc.id in claimed_deck_ids:
                continue
            base_score = 60.0 + (10.0 if info.repeated_struggle_cards > 0 else 0.0) + (
                4.0 if info.learning_cards > 0 else 0.0
            )
            score, matched_goal = self._apply_goal_bonus(base_score, fc.topic, fc.source_filename, profile)
            goal_suffix = f" Matches '{matched_goal}'." if matched_goal else ""
            est_min = max(5, min(15, info.pending_count))
            candidates.append(
                self._make_recommendation(
                    score=score,
                    action_type=NextStepActionType.REVIEW_EXISTING_FLASHCARDS,
                    title=f"Review flashcard deck: {fc.title}",
                    reason=(
                        f"Deck '{fc.title}' has {info.new_cards} new and {info.learning_cards} learning "
                        f"card(s) remaining ({info.repeated_struggle_cards} repeated struggles).{goal_suffix}"
                    ),
                    estimated_minutes=est_min,
                    profile=profile,
                    topic=fc.topic,
                    document_id=fc.document_id,
                    source_filename=fc.source_filename,
                    existing_resource_id=fc.id,
                    recommended_difficulty=QuizDifficulty(fc.difficulty),
                    target_endpoint=f"/api/v1/flashcards/{fc.id}",
                    suggested_payload={},
                )
            )

        # 4. Recent Tutor Sessions Follow-Up
        for ls in signals.recent_sessions[:3]:
            if ls.id in claimed_session_ids:
                continue
            msgs = ls.__dict__.get("messages") or []
            ls_docs = [uuid.UUID(str(d)) for d in (ls.document_ids or [])]
            primary_doc = ls_docs[0] if ls_docs else None
            had_gap = any(m.context_found is False for m in msgs)
            base_score = 54.0 if had_gap else 51.0
            score, matched_goal = self._apply_goal_bonus(base_score, ls.topic, None, profile)
            goal_suffix = f" Matches '{matched_goal}'." if matched_goal else ""

            if msgs:
                payload = {
                    "question": (
                        f"Can you quiz me or clarify the main concepts from '{ls.topic or ls.title}'?"
                    ),
                    "top_k": 5,
                }
                if ls_docs:
                    payload["document_ids"] = [str(d) for d in ls_docs]
                candidates.append(
                    self._make_recommendation(
                        score=score,
                        action_type=NextStepActionType.RESUME_TUTOR_SESSION,
                        title=f"Continue tutor conversation: {ls.title}",
                        reason=(
                            f"You have an active tutoring session '{ls.title}' ({len(msgs)} messages). "
                            f"Follow up to test understanding or explore examples.{goal_suffix}"
                        ),
                        estimated_minutes=10,
                        profile=profile,
                        topic=ls.topic,
                        document_id=primary_doc,
                        existing_resource_id=ls.id,
                        recommended_difficulty=self._default_quiz_difficulty(profile),
                        target_endpoint=f"/api/v1/tutor/sessions/{ls.id}/messages",
                        suggested_payload=payload,
                    )
                )

        # 5. Uncovered Indexed Documents
        default_diff = self._default_quiz_difficulty(profile)
        for doc in signals.uncovered_docs:
            score, matched_goal = self._apply_goal_bonus(45.0, None, doc.original_filename, profile)
            goal_suffix = f" Aligns with your interest in '{matched_goal}'." if matched_goal else ""
            candidates.append(
                self._make_recommendation(
                    score=score,
                    action_type=NextStepActionType.GENERATE_NOTES,
                    title=f"Generate summary notes for '{doc.original_filename}'",
                    reason=(
                        f"'{doc.original_filename}' is indexed and ready for study, with no notes, "
                        f"quizzes, or flashcards created yet.{goal_suffix}"
                    ),
                    estimated_minutes=10,
                    profile=profile,
                    document_id=doc.id,
                    source_filename=doc.original_filename,
                    recommended_difficulty=default_diff,
                    target_endpoint="/api/v1/notes/generate",
                    suggested_payload={
                        "document_id": str(doc.id),
                        "note_type": NoteType.QUICK_SUMMARY.value,
                    },
                )
            )

        # 6. Brand-new Student Onboarding Fallback (only when no document_id filter and no signals)
        if not candidates and document_id_filter is None and not signals.indexed_docs:
            candidates.append(
                self._make_recommendation(
                    score=30.0,
                    action_type=NextStepActionType.UPLOAD_DOCUMENT,
                    title="Upload your first study document",
                    reason=(
                        "No indexed study documents or learning activity found yet. Upload a PDF, DOCX, "
                        "or PPTX file to unlock personalized notes, quizzes, flashcards, and adaptive tutoring."
                    ),
                    estimated_minutes=5,
                    profile=profile,
                    recommended_difficulty=default_diff,
                    target_endpoint="/api/v1/documents/upload",
                    suggested_payload={},
                )
            )

        return candidates

    def _deduplicate_and_sort(
        self,
        candidates: List[NextStepRecommendation],
        limit: int,
    ) -> List[NextStepRecommendation]:
        """Deduplicate by (action_type, normalized_topic, document_id, existing_resource_id) and rank."""
        best_by_key: Dict[
            Tuple[str, str, Optional[uuid.UUID], Optional[uuid.UUID]],
            NextStepRecommendation,
        ] = {}
        for item in candidates:
            t_key = self._topic_key(item.topic) or ""
            dedup_key = (item.action_type.value, t_key, item.document_id, item.existing_resource_id)
            prev = best_by_key.get(dedup_key)
            if prev is None or item.priority_score > prev.priority_score:
                best_by_key[dedup_key] = item

        ranked = sorted(
            best_by_key.values(),
            key=lambda r: (r.priority_score, r.title.casefold()),
            reverse=True,
        )
        return ranked[:limit]

    async def get_next_steps(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        document_id: Optional[uuid.UUID] = None,
        limit: int = 10,
    ) -> NextStepRecommendationsResponse:
        """Compute prioritized next-step recommendations strictly scoped to user_id."""
        profile = await self._load_profile(session=session, user_id=user_id)
        signals = await self._fetch_study_signals(
            session=session,
            user_id=user_id,
            document_id=document_id,
        )
        candidates = self._build_candidates(
            signals=signals,
            profile=profile,
            document_id_filter=document_id,
        )
        ranked = self._deduplicate_and_sort(candidates, limit=limit)

        return NextStepRecommendationsResponse(
            profile_found=profile.profile_found,
            daily_study_goal_minutes=profile.daily_study_goal_minutes,
            preferred_difficulty=profile.preferred_difficulty,
            preferred_explanation_style=profile.explanation_style,
            preferred_language=profile.preferred_language,
            total_recommendations=len(ranked),
            recommendations=ranked,
        )

    async def get_study_plan(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        available_minutes: Optional[int] = None,
        document_id: Optional[uuid.UUID] = None,
    ) -> StudyPlanResponse:
        """Assemble an ordered daily study plan fitting within the student's available time budget."""
        profile = await self._load_profile(session=session, user_id=user_id)
        target_minutes = (
            available_minutes
            if available_minutes is not None
            else profile.daily_study_goal_minutes
        )

        signals = await self._fetch_study_signals(
            session=session,
            user_id=user_id,
            document_id=document_id,
        )
        candidates = self._build_candidates(
            signals=signals,
            profile=profile,
            document_id_filter=document_id,
        )
        ranked = self._deduplicate_and_sort(candidates, limit=30)

        selected_steps: List[NextStepRecommendation] = []
        used_minutes = 0

        for step in ranked:
            if used_minutes + step.estimated_minutes <= target_minutes:
                selected_steps.append(step)
                used_minutes += step.estimated_minutes

        # Always include at least the top action if available when budget is smaller than top estimate
        if not selected_steps and ranked:
            selected_steps.append(ranked[0])
            used_minutes = ranked[0].estimated_minutes

        return StudyPlanResponse(
            profile_found=profile.profile_found,
            target_minutes=target_minutes,
            total_estimated_minutes=used_minutes,
            preferred_difficulty=profile.preferred_difficulty,
            preferred_explanation_style=profile.explanation_style,
            preferred_language=profile.preferred_language,
            total_steps=len(selected_steps),
            steps=selected_steps,
        )
