"""Pydantic schemas for AI Notes Generator requests and responses.

Phase 4.1: AI Notes Generator.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class NoteType(str, Enum):
    """Supported study note formats."""
    QUICK_SUMMARY = "quick_summary"
    DETAILED_NOTES = "detailed_notes"
    TOPIC_WISE = "topic_wise"
    REVISION_NOTES = "revision_notes"


class NoteGenerateRequest(BaseModel):
    """Request payload for generating structured notes from a document."""
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(
        ...,
        description="Identifier of the source study document owned by the user",
    )
    note_type: NoteType = Field(
        ...,
        description="Type of notes to generate (quick_summary, detailed_notes, topic_wise, revision_notes)",
    )
    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional topic focus for targeted note generation",
    )
    title: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional custom title; auto-generated from document and note type when omitted",
    )
    top_k: Optional[int] = Field(
        default=12,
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


class NoteResponse(BaseModel):
    """Serialized study note persisted for the authenticated user."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique note identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    document_id: uuid.UUID = Field(..., description="Source document identifier")
    source_filename: Optional[str] = Field(
        default=None,
        description="Original filename of the source document",
    )
    title: str = Field(..., description="Note title")
    note_type: NoteType = Field(..., description="Note format category")
    content: str = Field(..., description="Generated structured Markdown note content")
    topic: Optional[str] = Field(default=None, description="Optional topic focus used for generation")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


class NoteListResponse(BaseModel):
    """Paginated list of user notes."""
    model_config = ConfigDict(from_attributes=True)

    notes: List[NoteResponse] = Field(default_factory=list, description="List of study notes")
    total: int = Field(..., description="Total number of matching notes for the user")
    limit: int = Field(..., description="Page size applied")
    offset: int = Field(..., description="Pagination offset applied")


class NoteDeleteResponse(BaseModel):
    """Response confirming successful note deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = Field(default="Note deleted successfully.", description="Deletion confirmation")
    id: uuid.UUID = Field(..., description="Deleted note identifier")
