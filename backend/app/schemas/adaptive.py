"""Pydantic schemas for Adaptive Learning & Weak Topic Detection (Phase 5.3)."""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.flashcard import FlashcardDifficulty, FlashcardType
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty
from app.schemas.quiz import QuizDifficulty, QuizQuestionType


class MasteryLevel(str, Enum):
    """Classified mastery tier for a detected topic."""
    WEAK = "weak"
    MODERATE = "moderate"
    STRONG = "strong"


class RecommendationActionType(str, Enum):
    """Suggested remedial action types referencing existing LearnMate capabilities."""
    PRACTICE_QUIZ = "practice_quiz"
    PRACTICE_FLASHCARDS = "practice_flashcards"
    REVIEW_NOTES = "review_notes"
    TUTOR_SESSION = "tutor_session"


class WeakTopicItem(BaseModel):
    """Aggregated student performance and weakness metrics for a single normalized topic."""
    model_config = ConfigDict(from_attributes=True)

    topic: str = Field(..., description="Normalized human-readable topic label")
    mastery_level: MasteryLevel = Field(..., description="Mastery classification (weak, moderate, strong)")
    weakness_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Composite weakness score in [0.0, 1.0] (higher indicates weaker mastery)",
    )
    recommended_difficulty: QuizDifficulty = Field(
        ...,
        description="Adaptive practice difficulty (easy, medium, hard)",
    )
    quiz_attempts_count: int = Field(default=0, description="Distinct quiz attempts contributing to this topic")
    questions_answered: int = Field(default=0, description="Total quiz questions answered for this topic")
    questions_correct: int = Field(default=0, description="Total quiz questions answered correctly")
    quiz_accuracy: Optional[float] = Field(
        default=None,
        description="Quiz accuracy percentage (0.0 to 100.0) if quiz data exists",
    )
    flashcards_total: int = Field(default=0, description="Total flashcards associated with this topic")
    flashcards_new: int = Field(default=0, description="Flashcards in 'new' status")
    flashcards_learning: int = Field(default=0, description="Flashcards in 'learning' status")
    flashcards_repeated_struggle: int = Field(
        default=0,
        description="Flashcards still in 'learning' status with review_count >= 2",
    )
    flashcards_known: int = Field(default=0, description="Flashcards marked 'known'")
    flashcard_reviews_total: int = Field(default=0, description="Total flashcard reviews recorded")
    document_ids: List[uuid.UUID] = Field(
        default_factory=list,
        description="Source document IDs associated with this topic",
    )
    source_filenames: List[str] = Field(
        default_factory=list,
        description="Source document filenames associated with this topic",
    )
    last_activity_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp of most recent quiz submission or flashcard review on this topic",
    )


class WeakTopicsResponse(BaseModel):
    """Ranked weak/moderate topic analytics for the authenticated student."""
    model_config = ConfigDict(from_attributes=True)

    total_topics_analyzed: int = Field(..., description="Total distinct topics evaluated across user performance")
    weak_topics: List[WeakTopicItem] = Field(
        default_factory=list,
        description="Filtered topics matching weakness threshold, ranked weakest first",
    )


class StudyRecommendation(BaseModel):
    """Actionable adaptive recommendation grounded in student weaknesses and profile."""
    model_config = ConfigDict(from_attributes=True)

    action_type: RecommendationActionType = Field(..., description="Recommended study action")
    topic: Optional[str] = Field(default=None, description="Target weak topic if applicable")
    document_id: Optional[uuid.UUID] = Field(default=None, description="Primary linked source document ID")
    recommended_difficulty: QuizDifficulty = Field(..., description="Adaptive difficulty recommendation")
    title: str = Field(..., description="Short recommendation headline")
    reason: str = Field(..., description="Data-driven rationale explaining why this action is recommended")
    suggested_explanation_style: ExplanationStyle = Field(
        ...,
        description="Student's preferred explanation style for tutor/notes",
    )
    suggested_language: str = Field(..., description="Student's preferred language")


class AdaptiveOverviewResponse(BaseModel):
    """Comprehensive adaptive learning overview combining performance metrics and recommendations."""
    model_config = ConfigDict(from_attributes=True)

    total_quizzes_taken: int = Field(..., description="Total quiz attempts submitted by user")
    overall_quiz_accuracy: Optional[float] = Field(
        default=None,
        description="Overall quiz percentage across all attempts (0.0 to 100.0)",
    )
    total_flashcards_tracked: int = Field(..., description="Total flashcards owned across all user sets")
    flashcards_known: int = Field(..., description="Total flashcards marked 'known'")
    flashcards_learning: int = Field(..., description="Total flashcards marked 'learning'")
    total_topics_analyzed: int = Field(..., description="Distinct topics analyzed")
    weak_topics_count: int = Field(..., description="Count of topics classified as weak")
    moderate_topics_count: int = Field(..., description="Count of topics classified as moderate")
    strong_topics_count: int = Field(..., description="Count of topics classified as strong")
    profile_found: bool = Field(..., description="Whether user has a saved StudentLearningProfile")
    preferred_difficulty: LearningDifficulty = Field(..., description="Active profile difficulty or default")
    preferred_explanation_style: ExplanationStyle = Field(
        ...,
        description="Active profile explanation style or default",
    )
    preferred_language: str = Field(..., description="Active profile preferred language or default")
    top_weak_topics: List[WeakTopicItem] = Field(
        default_factory=list,
        description="Top prioritized weak/moderate topics",
    )
    recommendations: List[StudyRecommendation] = Field(
        default_factory=list,
        description="Prioritized personalized study recommendations",
    )


class AdaptivePracticeQuizRequest(BaseModel):
    """Request payload for generating a targeted adaptive practice quiz."""
    model_config = ConfigDict(from_attributes=True)

    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional topic; auto-selects top weak topic when omitted",
    )
    document_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional source document ID; inferred from weak topic history when omitted",
    )
    question_type: QuizQuestionType = Field(
        default=QuizQuestionType.MCQ,
        description="Question format (mcq, true_false, short_answer)",
    )
    difficulty: Optional[QuizDifficulty] = Field(
        default=None,
        description="Optional difficulty override; automatically calibrated when omitted",
    )
    num_questions: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of practice questions (1 to 20)",
    )

    @field_validator("topic", mode="before")
    @classmethod
    def normalize_topic(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        return cleaned if cleaned else None


class AdaptivePracticeFlashcardsRequest(BaseModel):
    """Request payload for generating a targeted adaptive remediation flashcard set."""
    model_config = ConfigDict(from_attributes=True)

    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional topic; auto-selects top weak topic when omitted",
    )
    document_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional source document ID; inferred from weak topic history when omitted",
    )
    card_type: FlashcardType = Field(
        default=FlashcardType.CONCEPT_EXAMPLE,
        description="Flashcard format (question_answer, term_definition, concept_example)",
    )
    difficulty: Optional[FlashcardDifficulty] = Field(
        default=None,
        description="Optional difficulty override; automatically calibrated when omitted",
    )
    num_cards: int = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of practice flashcards (1 to 20)",
    )

    @field_validator("topic", mode="before")
    @classmethod
    def normalize_topic(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        return cleaned if cleaned else None
