"""Pydantic schemas for Next-Step Learning Recommendations & Daily Study Plans (Phase 5.5)."""
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field

from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty
from app.schemas.quiz import QuizDifficulty


class RecommendationPriority(str, Enum):
    """Priority tier derived deterministically from recommendation score."""
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class NextStepActionType(str, Enum):
    """Actionable study next steps mapped to existing LearnMate API capabilities."""
    COMPLETE_EXISTING_QUIZ = "complete_existing_quiz"
    REVIEW_EXISTING_FLASHCARDS = "review_existing_flashcards"
    RESUME_TUTOR_SESSION = "resume_tutor_session"
    GENERATE_NOTES = "generate_notes"
    PRACTICE_QUIZ = "practice_quiz"
    PRACTICE_FLASHCARDS = "practice_flashcards"
    TUTOR_SESSION = "tutor_session"
    UPLOAD_DOCUMENT = "upload_document"


class NextStepRecommendation(BaseModel):
    """Single prioritized, explainable next-step recommendation with executable API details."""
    model_config = ConfigDict(from_attributes=True)

    priority: RecommendationPriority = Field(..., description="Priority tier (high, medium, low)")
    priority_score: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Deterministic ranking score in [0.0, 100.0]",
    )
    action_type: NextStepActionType = Field(..., description="Recommended next study action")
    title: str = Field(..., description="Actionable headline for the student")
    reason: str = Field(..., description="Transparent rationale grounded in student data")
    estimated_minutes: int = Field(
        ...,
        ge=1,
        description="Estimated time required in minutes",
    )
    topic: Optional[str] = Field(default=None, description="Target topic if applicable")
    document_id: Optional[uuid.UUID] = Field(default=None, description="Linked source document ID")
    source_filename: Optional[str] = Field(default=None, description="Original filename of linked document")
    existing_resource_id: Optional[uuid.UUID] = Field(
        default=None,
        description="ID of existing unattempted quiz, pending flashcard set, or recent tutor session",
    )
    recommended_difficulty: Optional[QuizDifficulty] = Field(
        default=None,
        description="Adaptive difficulty when applicable (easy, medium, hard)",
    )
    suggested_explanation_style: ExplanationStyle = Field(
        ...,
        description="Student's active preferred explanation style",
    )
    suggested_language: str = Field(..., description="Student's active preferred language")
    target_endpoint: str = Field(
        ...,
        description="Existing LearnMate API endpoint path for executing this step",
    )
    suggested_payload: Dict[str, Any] = Field(
        default_factory=dict,
        description="Ready-to-use JSON payload matching the target endpoint schema",
    )


class NextStepRecommendationsResponse(BaseModel):
    """Prioritized list of next-step learning recommendations for the authenticated student."""
    model_config = ConfigDict(from_attributes=True)

    profile_found: bool = Field(..., description="Whether user has a saved StudentLearningProfile")
    daily_study_goal_minutes: int = Field(
        ...,
        description="Active daily study budget in minutes from profile or default (30)",
    )
    preferred_difficulty: LearningDifficulty = Field(
        ...,
        description="Active profile difficulty preference or default",
    )
    preferred_explanation_style: ExplanationStyle = Field(
        ...,
        description="Active profile explanation style preference or default",
    )
    preferred_language: str = Field(..., description="Active preferred language or default")
    total_recommendations: int = Field(..., description="Number of returned recommendations")
    recommendations: List[NextStepRecommendation] = Field(
        default_factory=list,
        description="Ordered next-step recommendations ranked by priority_score descending",
    )


class StudyPlanResponse(BaseModel):
    """Time-budgeted daily study plan assembled from prioritized next-step recommendations."""
    model_config = ConfigDict(from_attributes=True)

    profile_found: bool = Field(..., description="Whether user has a saved StudentLearningProfile")
    target_minutes: int = Field(..., description="Available daily study time budget in minutes")
    total_estimated_minutes: int = Field(
        ...,
        description="Sum of estimated_minutes across selected study-plan steps",
    )
    preferred_difficulty: LearningDifficulty = Field(..., description="Active difficulty preference")
    preferred_explanation_style: ExplanationStyle = Field(..., description="Active explanation style")
    preferred_language: str = Field(..., description="Active preferred language")
    total_steps: int = Field(..., description="Number of study steps in the plan")
    steps: List[NextStepRecommendation] = Field(
        default_factory=list,
        description="Ordered sequence of recommended study steps fitting the time budget",
    )
