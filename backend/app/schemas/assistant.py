"""Pydantic schemas for AI Study Assistant (RAG Question Answering).

Stage 3: AI Study Assistant.
"""
import uuid
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class Citation(BaseModel):
    """Structured citation referencing a specific retrieved document chunk."""
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(..., description="Parent document identifier")
    filename: str = Field(..., description="Original human-readable filename of the source document")
    chunk_index: int = Field(..., description="1-indexed chunk sequence number")
    chunk_id: Optional[str] = Field(default=None, description="Unique chunk identifier")
    start_page: Optional[int] = Field(default=None, description="Starting page number if applicable")
    end_page: Optional[int] = Field(default=None, description="Ending page number if applicable")
    slide_number: Optional[int] = Field(default=None, description="Slide number if presentation")
    section_heading: Optional[str] = Field(default=None, description="Section heading context")
    snippet: str = Field(..., description="Excerpt or snippet from the cited chunk")
    similarity_score: Optional[float] = Field(default=None, description="Cosine similarity score of chunk")


class AssistantAskRequest(BaseModel):
    """User request for AI study assistant Q&A."""
    model_config = ConfigDict(from_attributes=True)

    question: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Student question to answer based on indexed study documents",
    )
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional list of document IDs to restrict Q&A scope",
    )
    top_k: Optional[int] = Field(
        default=5,
        ge=1,
        le=20,
        description="Number of relevant chunks to retrieve for context (1 to 20)",
    )


class AssistantAskResponse(BaseModel):
    """Response containing the grounded answer, citations, and retrieval status."""
    model_config = ConfigDict(from_attributes=True)

    question: str = Field(..., description="Original student question")
    answer: str = Field(..., description="Grounded answer generated from retrieved study documents")
    citations: List[Citation] = Field(
        default_factory=list,
        description="Structured citations from retrieved chunks used in the answer",
    )
    context_found: bool = Field(
        ...,
        description="Whether relevant context was retrieved from the study documents",
    )
