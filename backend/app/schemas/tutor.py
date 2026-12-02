"""Pydantic schemas for Personalized AI Tutor (Phase 5.2)."""
import uuid
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.assistant import Citation
from app.schemas.learning_profile import ExplanationStyle, LearningDifficulty


class TutorPersonalizationContext(BaseModel):
    """Snapshot of the learning profile settings (or defaults) used to personalize a tutor response."""
    model_config = ConfigDict(from_attributes=True)

    profile_found: bool = Field(
        ...,
        description="True if loaded from the student's saved learning profile, False if defaults were applied",
    )
    explanation_style: ExplanationStyle = Field(
        ...,
        description="Explanation style applied to this response",
    )
    difficulty: LearningDifficulty = Field(
        ...,
        description="Difficulty tier applied to this response",
    )
    preferred_language: str = Field(
        ...,
        description="Response language applied",
    )
    learning_goals: List[str] = Field(
        default_factory=list,
        description="Student learning goals considered by the tutor",
    )
    subjects_of_interest: List[str] = Field(
        default_factory=list,
        description="Student subjects of interest considered by the tutor",
    )


class TutorAskRequest(BaseModel):
    """User request payload for POST /api/v1/tutor/ask."""
    model_config = ConfigDict(from_attributes=True)

    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Student question for the personalized AI tutor",
    )
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional list of user-owned document IDs to scope retrieval",
    )
    top_k: Optional[int] = Field(
        default=5,
        ge=1,
        le=20,
        description="Maximum number of document chunks to retrieve (1 to 20)",
    )

    @field_validator("question")
    @classmethod
    def validate_non_blank_question(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValueError("Question cannot be empty or whitespace only.")
        return cleaned


class TutorAskResponse(BaseModel):
    """Personalized grounded answer, document citations, and active personalization summary."""
    model_config = ConfigDict(from_attributes=True)

    question: str = Field(..., description="Normalized student question")
    answer: str = Field(..., description="Personalized grounded explanation from the AI tutor")
    citations: List[Citation] = Field(
        default_factory=list,
        description="Structured citations from retrieved study document chunks",
    )
    context_found: bool = Field(
        ...,
        description="Whether sufficient grounded context was found in the user's documents",
    )
    personalization: TutorPersonalizationContext = Field(
        ...,
        description="Profile preferences or fallback defaults applied to tailor the answer",
    )
