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
    """Payload to update a card's review mastery status."""
    model_config = ConfigDict(from_attributes=True)

    status: FlashcardReviewStatus = Field(
        ...,
        description="Updated mastery status (new, learning, known)",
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
