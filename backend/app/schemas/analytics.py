"""Pydantic schemas for Phase 6.1 — Learning Performance Analytics."""
from datetime import date, datetime
from typing import List, Optional
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.adaptive import WeakTopicItem
from app.schemas.quiz import QuizDifficulty, QuizQuestionType


def validate_analytics_timezone(timezone_name: str) -> str:
    """Validate an IANA timezone name using stdlib ZoneInfo."""
    cleaned = (timezone_name or "").strip()
    if not cleaned:
        raise ValueError("timezone_name cannot be empty.")
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: '{cleaned}'.") from exc
    return cleaned


class QuizCategoryBreakdown(BaseModel):
    """Accuracy breakdown for a quiz difficulty or question type."""
    model_config = ConfigDict(from_attributes=True)

    category: str
    attempts_count: int = Field(..., ge=0)
    questions_answered: int = Field(..., ge=0)
    questions_correct: int = Field(..., ge=0)
    accuracy_percentage: float = Field(..., ge=0.0, le=100.0)


class QuizAnalyticsSummary(BaseModel):
    """Aggregated quiz performance metrics and period trend delta."""
    model_config = ConfigDict(from_attributes=True)

    total_attempts: int = Field(..., ge=0)
    attempts_in_window: int = Field(..., ge=0)
    questions_answered: int = Field(..., ge=0)
    questions_correct: int = Field(..., ge=0)
    overall_accuracy: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    recent_accuracy: Optional[float] = Field(
        default=None,
        ge=0.0,
        le=100.0,
        description="Quiz accuracy in the second (most recent) half of the selected window",
    )
    accuracy_delta: Optional[float] = Field(
        default=None,
        description="Percentage-point change between the recent half and prior half of the window",
    )
    by_difficulty: List[QuizCategoryBreakdown] = Field(default_factory=list)
    by_question_type: List[QuizCategoryBreakdown] = Field(default_factory=list)


class EaseDistribution(BaseModel):
    """SM-2 ease-factor buckets across tracked flashcards."""
    model_config = ConfigDict(from_attributes=True)

    hard: int = Field(default=0, ge=0, description="Cards with ease_factor < 1.8")
    moderate: int = Field(default=0, ge=0, description="Cards with 1.8 <= ease_factor < 2.4")
    easy: int = Field(default=0, ge=0, description="Cards with ease_factor >= 2.4")


class FlashcardSM2AnalyticsSummary(BaseModel):
    """Spaced repetition health and mastery distribution across user flashcards."""
    model_config = ConfigDict(from_attributes=True)

    total_cards: int = Field(..., ge=0)
    new_cards: int = Field(..., ge=0)
    learning_cards: int = Field(..., ge=0)
    known_cards: int = Field(..., ge=0)
    known_rate_pct: float = Field(..., ge=0.0, le=100.0)
    due_now: int = Field(..., ge=0)
    overdue_now: int = Field(..., ge=0)
    average_ease_factor: Optional[float] = Field(default=None, ge=1.3)
    average_interval_days: Optional[float] = Field(default=None, ge=0.0)
    ease_distribution: EaseDistribution = Field(default_factory=EaseDistribution)


class TopicMasterySummary(BaseModel):
    """Distribution of classified topic mastery levels."""
    model_config = ConfigDict(from_attributes=True)

    total_topics: int = Field(..., ge=0)
    weak_count: int = Field(..., ge=0)
    moderate_count: int = Field(..., ge=0)
    strong_count: int = Field(..., ge=0)


class EngagementAnalyticsSummary(BaseModel):
    """Study consistency streaks, tutor engagement, notes, and indexed document counts."""
    model_config = ConfigDict(from_attributes=True)

    current_streak_days: int = Field(..., ge=0)
    longest_streak_days: int = Field(..., ge=0)
    active_days_in_window: int = Field(..., ge=0)
    goal_hit_days_in_window: int = Field(..., ge=0)
    tutor_sessions_count: int = Field(..., ge=0)
    tutor_questions_count: int = Field(..., ge=0)
    insufficient_context_count: int = Field(..., ge=0)
    insufficient_context_rate_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    notes_count: int = Field(..., ge=0)
    documents_indexed_count: int = Field(..., ge=0)


class PlannerAnalyticsSummary(BaseModel):
    """Study planner completion adherence and missed-task summary."""
    model_config = ConfigDict(from_attributes=True)

    active_schedule_id: Optional[uuid.UUID] = None
    total_schedules: int = Field(..., ge=0)
    planned_minutes_in_window: int = Field(..., ge=0)
    completed_minutes_in_window: int = Field(..., ge=0)
    adherence_percentage: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    completed_items_in_window: int = Field(..., ge=0)
    skipped_items_in_window: int = Field(..., ge=0)
    missed_items_count: int = Field(..., ge=0)


class AnalyticsOverviewResponse(BaseModel):
    """Holistic learning performance analytics overview for the authenticated student."""
    model_config = ConfigDict(from_attributes=True)

    window_days: int = Field(..., ge=1, le=365)
    timezone_name: str
    reference_date: date
    document_id: Optional[uuid.UUID] = None
    profile_found: bool
    daily_study_goal_minutes: int = Field(..., ge=5, le=720)
    quiz_summary: QuizAnalyticsSummary
    flashcard_sm2_summary: FlashcardSM2AnalyticsSummary
    topic_summary: TopicMasterySummary
    engagement_summary: EngagementAnalyticsSummary
    planner_summary: PlannerAnalyticsSummary


class DailyStudyActivityPoint(BaseModel):
    """Single calendar day activity metrics in the student's requested timezone."""
    model_config = ConfigDict(from_attributes=True)

    activity_date: date
    quiz_attempts_count: int = Field(default=0, ge=0)
    avg_quiz_percentage: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    tutor_questions_count: int = Field(default=0, ge=0)
    cards_last_reviewed_count: int = Field(
        default=0,
        ge=0,
        description="Number of cards whose latest review timestamp falls on this date",
    )
    notes_created_count: int = Field(default=0, ge=0)
    planner_completed_minutes: int = Field(default=0, ge=0)
    is_active_day: bool = False


class QuizScorePoint(BaseModel):
    """Chronological quiz attempt score point for trend charts."""
    model_config = ConfigDict(from_attributes=True)

    attempt_id: uuid.UUID
    quiz_id: uuid.UUID
    quiz_title: str
    topic: Optional[str] = None
    difficulty: QuizDifficulty
    question_type: QuizQuestionType
    score: int = Field(..., ge=0)
    total_questions: int = Field(..., ge=1)
    percentage: float = Field(..., ge=0.0, le=100.0)
    submitted_at: datetime


class SM2ForecastPoint(BaseModel):
    """Upcoming SM-2 spaced repetition card workload for a single calendar date."""
    model_config = ConfigDict(from_attributes=True)

    forecast_date: date
    due_count: int = Field(..., ge=0)
    overdue_carried_count: int = Field(default=0, ge=0)


class AnalyticsTrendsResponse(BaseModel):
    """Time-series study activity, quiz score history, and 7-day SM-2 review forecast."""
    model_config = ConfigDict(from_attributes=True)

    window_days: int = Field(..., ge=1, le=365)
    timezone_name: str
    start_date: date
    end_date: date
    document_id: Optional[uuid.UUID] = None
    daily_activity: List[DailyStudyActivityPoint] = Field(default_factory=list)
    quiz_score_history: List[QuizScorePoint] = Field(default_factory=list)
    upcoming_sm2_forecast: List[SM2ForecastPoint] = Field(default_factory=list)


class TopicAnalyticsItem(WeakTopicItem):
    """Topic performance item enriched with mastery percentage and SM-2 spaced-repetition state."""
    mastery_percentage: float = Field(..., ge=0.0, le=100.0)
    due_cards: int = Field(default=0, ge=0)
    overdue_cards: int = Field(default=0, ge=0)
    avg_ease_factor: Optional[float] = Field(default=None, ge=1.3)


class AnalyticsTopicsResponse(BaseModel):
    """Topic-level performance and SM-2 retention analytics."""
    model_config = ConfigDict(from_attributes=True)

    document_id: Optional[uuid.UUID] = None
    total_topics: int = Field(..., ge=0)
    topics: List[TopicAnalyticsItem] = Field(default_factory=list)


class DocumentAnalyticsItem(BaseModel):
    """Per-document coverage, mastery, and activity summary."""
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    filename: str
    file_type: str
    processing_status: str
    index_status: str
    total_chunks: int = Field(..., ge=0)
    notes_count: int = Field(..., ge=0)
    quizzes_count: int = Field(..., ge=0)
    quiz_attempts_count: int = Field(..., ge=0)
    avg_quiz_percentage: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    flashcard_sets_count: int = Field(..., ge=0)
    total_flashcards: int = Field(..., ge=0)
    known_flashcards: int = Field(..., ge=0)
    flashcard_mastery_pct: Optional[float] = Field(default=None, ge=0.0, le=100.0)
    due_flashcards: int = Field(..., ge=0)
    tutor_sessions_count: int = Field(..., ge=0)
    last_activity_at: Optional[datetime] = None


class AnalyticsDocumentsResponse(BaseModel):
    """Per-document analytics list for the authenticated user."""
    model_config = ConfigDict(from_attributes=True)

    total_documents: int = Field(..., ge=0)
    documents: List[DocumentAnalyticsItem] = Field(default_factory=list)
