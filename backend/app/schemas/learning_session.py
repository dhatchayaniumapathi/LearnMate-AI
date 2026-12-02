"""Pydantic schemas for Learning Sessions & Conversation History (Phase 5.4)."""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.assistant import Citation
from app.schemas.tutor import TutorPersonalizationContext


class LearningMessageRole(str, Enum):
    """Role of a persisted message inside a learning session."""
    STUDENT = "student"
    TUTOR = "tutor"


def _normalize_uuid_list(values: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
    if values is None:
        return None
    seen: set[uuid.UUID] = set()
    unique: List[uuid.UUID] = []
    for item in values:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return unique


class LearningSessionCreateRequest(BaseModel):
    """Request payload to create a new persistent learning session."""
    model_config = ConfigDict(from_attributes=True)

    title: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional session title (defaults to 'New Learning Session')",
    )
    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional study topic focus",
    )
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional list of user-owned document IDs to scope the session",
    )

    @field_validator("title", "topic", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        return cleaned if cleaned else None

    @field_validator("document_ids")
    @classmethod
    def deduplicate_doc_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _normalize_uuid_list(v)


class LearningSessionUpdateRequest(BaseModel):
    """Request payload to update learning session metadata."""
    model_config = ConfigDict(from_attributes=True)

    title: Optional[str] = Field(default=None, max_length=255)
    topic: Optional[str] = Field(default=None, max_length=255)
    document_ids: Optional[List[uuid.UUID]] = Field(default=None)

    @field_validator("title", "topic", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        return cleaned if cleaned else None

    @field_validator("document_ids")
    @classmethod
    def deduplicate_doc_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _normalize_uuid_list(v)

    @model_validator(mode="after")
    def validate_update_fields(self) -> "LearningSessionUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided to update the session.")
        if "title" in self.model_fields_set and not self.title:
            raise ValueError("Session title cannot be empty or null.")
        return self


class LearningSessionMessageCreateRequest(BaseModel):
    """Request payload to send a student question inside an existing learning session."""
    model_config = ConfigDict(from_attributes=True)

    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Student question to continue the tutoring conversation",
    )
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional per-turn document IDs overriding session-level document scope",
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

    @field_validator("document_ids")
    @classmethod
    def deduplicate_doc_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _normalize_uuid_list(v)


class LearningMessageResponse(BaseModel):
    """Serialized student or AI tutor message within a session."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique message identifier")
    session_id: uuid.UUID = Field(..., description="Parent learning session identifier")
    role: LearningMessageRole = Field(..., description="Message author role (student or tutor)")
    content: str = Field(..., description="Message text content")
    citations: Optional[List[Citation]] = Field(
        default=None,
        description="Document citations attached to tutor messages",
    )
    context_found: Optional[bool] = Field(
        default=None,
        description="Whether sufficient grounded context was retrieved for tutor replies",
    )
    sequence_number: int = Field(..., description="1-indexed chronological sequence number")
    created_at: datetime = Field(..., description="Message creation timestamp")


class LearningSessionSummaryResponse(BaseModel):
    """Summary metadata for a learning session in list responses."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique learning session identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    title: str = Field(..., description="Session title")
    topic: Optional[str] = Field(default=None, description="Optional topic focus")
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional scoped document IDs",
    )
    message_count: int = Field(default=0, description="Total number of stored messages")
    last_message_preview: Optional[str] = Field(
        default=None,
        description="Short snippet of the latest message in the session",
    )
    created_at: datetime = Field(..., description="Session creation timestamp")
    updated_at: datetime = Field(..., description="Timestamp of last session update or message")


class LearningSessionDetailResponse(LearningSessionSummaryResponse):
    """Full learning session including ordered message history."""
    messages: List[LearningMessageResponse] = Field(
        default_factory=list,
        description="Chronologically ordered conversation messages",
    )


class LearningSessionListResponse(BaseModel):
    """Paginated list of user learning sessions."""
    model_config = ConfigDict(from_attributes=True)

    sessions: List[LearningSessionSummaryResponse] = Field(
        default_factory=list,
        description="Ordered learning sessions (most recently updated first)",
    )
    total: int = Field(..., description="Total number of sessions owned by user")
    limit: int = Field(..., description="Page size applied")
    offset: int = Field(..., description="Pagination offset applied")


class LearningSessionTurnResponse(BaseModel):
    """Response returned after completing a conversational turn in a learning session."""
    model_config = ConfigDict(from_attributes=True)

    session_id: uuid.UUID = Field(..., description="Parent session identifier")
    title: str = Field(..., description="Session title (may auto-update on first question)")
    student_message: LearningMessageResponse = Field(..., description="Persisted student question")
    tutor_message: LearningMessageResponse = Field(..., description="Persisted AI tutor response")
    personalization: TutorPersonalizationContext = Field(
        ...,
        description="Active student profile preferences or defaults applied",
    )


class LearningSessionDeleteResponse(BaseModel):
    """Confirmation response upon learning session deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = Field(
        default="Learning session deleted successfully.",
        description="Deletion confirmation",
    )
    id: uuid.UUID = Field(..., description="Deleted learning session identifier")
