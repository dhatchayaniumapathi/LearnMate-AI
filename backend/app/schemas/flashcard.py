"""Pydantic schemas for AI Flashcard Generator and review progress tracking.

Phase 4.3: AI Flashcard Generator.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class FlashcardType(str, Enum):
    """Supported flashcard content formats."""
    QUESTION_ANSWER = "question_answer"
    TERM_DEFINITION = "term_definition"
    CONCEPT_EXAMPLE = "concept_example"


class FlashcardDifficulty(str, Enum):
    """Supported flashcard difficulty levels."""
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class FlashcardReviewStatus(str, Enum):
    """Spaced study status per flashcard."""
    NEW = "new"
    LEARNING = "learning"
    KNOWN = "known"


class FlashcardGenerateRequest(BaseModel):
    """Request payload for generating a flashcard set from a document and/or topic."""
    model_config = ConfigDict(from_attributes=True)

    document_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Optional source document ID owned by the user",
    )
    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional topic grounded in the user's uploaded documents",
    )
    card_type: FlashcardType = Field(
        ...,
        description="Flashcard style (question_answer, term_definition, concept_example)",
    )
    difficulty: FlashcardDifficulty = Field(
        ...,
        description="Difficulty level (easy, medium, hard)",
    )
    num_cards: int = Field(
        ...,
        ge=1,
        le=30,
        description="Number of flashcards to generate (1 to 30)",
    )
    title: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional custom set title; auto-generated when omitted",
    )
    top_k: Optional[int] = Field(
        default=15,
        ge=1,
        le=30,
        description="Maximum number of document chunks to retrieve for context (1 to 30)",
    )

    @field_validator("topic", "title", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned if cleaned else None

    @model_validator(mode="after")
    def require_document_or_topic(self) -> "FlashcardGenerateRequest":
        if self.document_id is None and self.topic is None:
            raise ValueError("At least one of 'document_id' or 'topic' must be provided.")
        return self


class FlashcardResponse(BaseModel):
    """Individual flashcard with current review tracking metadata."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique flashcard identifier")
    set_id: uuid.UUID = Field(..., description="Parent flashcard set identifier")
    front_text: str = Field(..., description="Front face text (Question / Term / Concept)")
    back_text: str = Field(..., description="Back face text (Answer / Definition / Example)")
    hint: Optional[str] = Field(default=None, description="Optional memory cue or context hint")
    source_reference: Optional[str] = Field(
        default=None,
        description="Source document and page/slide/section reference",
    )
    card_order: int = Field(..., description="1-indexed display order within the set")
    status: FlashcardReviewStatus = Field(..., description="Current review status (new, learning, known)")
    review_count: int = Field(..., description="Total number of times this card was reviewed")
    last_reviewed_at: Optional[datetime] = Field(
        default=None,
        description="Timestamp of most recent review",
    )
    ease_factor: float = Field(
        default=2.5,
        ge=1.3,
        description="SM-2 easiness factor (>= 1.3)",
    )
    interval_days: int = Field(
        default=0,
        ge=0,
        description="Scheduled SM-2 review interval in days",
    )
    repetitions: int = Field(
        default=0,
        ge=0,
        description="Consecutive successful SM-2 repetitions",
    )
    next_review_at: Optional[datetime] = Field(
        default=None,
        description="UTC timestamp when this card is next due for review (null = immediately due)",
    )
    is_due: bool = Field(
        default=True,
        description="Whether this card is currently due for SM-2 review",
    )
    created_at: datetime = Field(..., description="Creation timestamp")


class FlashcardSetSummaryResponse(BaseModel):
    """Summary metadata for a flashcard set in list views."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique flashcard set identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    document_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Linked source document ID if scoped to a single document",
    )
    source_filename: Optional[str] = Field(
        default=None,
        description="Original filename of linked source document",
    )
    title: str = Field(..., description="Flashcard set title")
    topic: Optional[str] = Field(default=None, description="Optional topic focus")
    card_type: FlashcardType = Field(..., description="Flashcard format category")
    difficulty: FlashcardDifficulty = Field(..., description="Difficulty level")
    card_count: int = Field(..., description="Number of flashcards in this set")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


class FlashcardSetResponse(FlashcardSetSummaryResponse):
    """Full flashcard set including ordered cards and review state."""
    cards: List[FlashcardResponse] = Field(
        default_factory=list,
        description="Ordered flashcards in this set",
    )


class FlashcardSetListResponse(BaseModel):
    """Paginated list of flashcard sets owned by the authenticated user."""
    model_config = ConfigDict(from_attributes=True)

    flashcard_sets: List[FlashcardSetSummaryResponse] = Field(
        default_factory=list,
        description="List of flashcard sets",
    )
    total: int = Field(..., description="Total matching flashcard sets")
    limit: int = Field(..., description="Page size applied")
    offset: int = Field(..., description="Pagination offset applied")


class FlashcardReviewRequest(BaseModel):
    """Payload to submit an SM-2 quality review (0-5) or legacy manual mastery status."""
    model_config = ConfigDict(from_attributes=True)

    quality: Optional[int] = Field(
        default=None,
        ge=0,
        le=5,
        description="SM-2 recall quality rating (0=blackout to 5=perfect recall)",
    )
    status: Optional[FlashcardReviewStatus] = Field(
        default=None,
        description="Legacy manual mastery status (new, learning, known) when quality is omitted",
    )

    @field_validator("quality", mode="before")
    @classmethod
    def reject_bool_quality(cls, v):
        if isinstance(v, bool):
            raise ValueError("quality must be an integer between 0 and 5.")
        return v

    @model_validator(mode="after")
    def require_quality_or_status(self) -> "FlashcardReviewRequest":
        if self.quality is None and self.status is None:
            raise ValueError("Either 'quality' (0-5) or 'status' must be provided.")
        return self


class DueFlashcardResponse(FlashcardResponse):
    """Due flashcard enriched with parent set context for spaced-repetition study queues."""
    set_title: str = Field(..., description="Title of the parent flashcard set")
    topic: Optional[str] = Field(default=None, description="Topic of the parent flashcard set")
    document_id: Optional[uuid.UUID] = Field(
        default=None,
        description="Linked source document ID if scoped",
    )


class DueFlashcardsResponse(BaseModel):
    """Ordered spaced-repetition due flashcard queue for the authenticated user."""
    model_config = ConfigDict(from_attributes=True)

    total_due: int = Field(..., ge=0, description="Total number of due flashcards matching filters")
    returned_count: int = Field(..., ge=0, description="Number of flashcards returned in this page")
    cards: List[DueFlashcardResponse] = Field(
        default_factory=list,
        description="Due flashcards ordered by urgency (most overdue first, then new cards)",
    )


class FlashcardProgressResponse(BaseModel):
    """Progress metrics summary for a flashcard set."""
    model_config = ConfigDict(from_attributes=True)

    set_id: uuid.UUID = Field(..., description="Flashcard set identifier")
    title: str = Field(..., description="Flashcard set title")
    total_cards: int = Field(..., description="Total flashcards in the set")
    new_cards: int = Field(..., description="Count of cards in 'new' status")
    learning_cards: int = Field(..., description="Count of cards in 'learning' status")
    known_cards: int = Field(..., description="Count of cards in 'known' status")
    due_cards: int = Field(default=0, ge=0, description="Count of cards currently due for review")
    total_reviews: int = Field(..., description="Sum of review counts across all cards in the set")
    completion_percentage: float = Field(
        ...,
        description="Percentage of cards marked as 'known' (0.0 to 100.0)",
    )


class FlashcardSetDeleteResponse(BaseModel):
    """Confirmation response upon flashcard set deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = Field(default="Flashcard set deleted successfully.", description="Status message")
    id: uuid.UUID = Field(..., description="Deleted flashcard set identifier")
