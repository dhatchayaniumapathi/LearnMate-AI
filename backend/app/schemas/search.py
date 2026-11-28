"""Pydantic schemas for semantic search, retrieval, and citation provenance.

Stage 2, Process 6: Vector Database Integration (Step 6).
"""
import uuid
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class SearchRequest(BaseModel):
    """Semantic search query parameters."""
    model_config = ConfigDict(from_attributes=True)

    query: str = Field(..., min_length=1, max_length=2000, description="User search query string")
    top_k: int = Field(default=5, ge=1, le=50, description="Maximum number of relevant chunks to retrieve")
    similarity_threshold: Optional[float] = Field(
        default=None,
        ge=-1.0,
        le=1.0,
        description="Minimum similarity score threshold (cosine similarity in [-1.0, 1.0])",
    )
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional list of document IDs to restrict search scope",
    )


class SearchResultChunk(BaseModel):
    """Relevant document chunk with source provenance and similarity scoring."""
    model_config = ConfigDict(from_attributes=True)

    chunk_id: str = Field(..., description="Unique chunk identifier")
    document_id: uuid.UUID = Field(..., description="Parent document identifier")
    filename: str = Field(..., description="Original human-readable filename of the source document")
    text: str = Field(..., description="Cleaned text content of the chunk")
    similarity_score: float = Field(..., description="Cosine similarity score (higher is more similar)")
    distance: float = Field(..., description="Raw vector distance (lower is closer)")
    index_version: int = Field(..., description="Active index version of the document when retrieved")

    # Source provenance
    chunk_index: int = Field(..., description="1-indexed chunk sequence number")
    source_file_type: str = Field(..., description="Source document file type (pdf, docx, pptx)")
    unit_type: str = Field(..., description="Source structural unit (page, slide, section, mixed)")
    start_page: Optional[int] = Field(default=None, description="Starting page number if applicable")
    end_page: Optional[int] = Field(default=None, description="Ending page number if applicable")
    slide_number: Optional[int] = Field(default=None, description="Slide number if presentation")
    section_heading: Optional[str] = Field(default=None, description="Section heading context")
    token_count: Optional[int] = Field(default=None, description="Token count of chunk")
    word_count: Optional[int] = Field(default=None, description="Word count of chunk")
    character_count: Optional[int] = Field(default=None, description="Character count of chunk")


class SearchResponse(BaseModel):
    """Semantic search response containing matched chunks and query metadata."""
    model_config = ConfigDict(from_attributes=True)

    query: str = Field(..., description="Original search query string")
    total_results: int = Field(..., description="Total number of results returned")
    results: List[SearchResultChunk] = Field(default_factory=list, description="Ordered matching chunks")
