"""Pydantic schemas for document chunking, metadata preservation, and ChromaDB integration."""
import uuid
from typing import Dict, List, Optional, Union
from pydantic import BaseModel, ConfigDict, Field


class ChunkMetadata(BaseModel):
    """Detailed metadata and provenance tracking for a single document chunk."""
    model_config = ConfigDict(from_attributes=True)

    chunk_id: str = Field(..., description="Deterministic chunk identifier (e.g. '{doc_id}_{index:04d}')")
    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    user_id: uuid.UUID = Field(..., description="Document owner user UUID")
    chunk_index: int = Field(..., description="1-indexed sequence number of the chunk")
    source_file_type: str = Field(..., description="Normalized document type (pdf, docx, pptx)")
    source_filename: str = Field(..., description="Original filename of the source document")
    unit_type: str = Field(
        ...,
        description="Source unit boundary classification: 'page', 'slide', 'section', or 'mixed' (spanning units)",
    )
    start_page: Optional[int] = Field(
        default=None,
        description="Starting 1-indexed page number if sourced from paginated document",
    )
    end_page: Optional[int] = Field(
        default=None,
        description="Ending 1-indexed page number if chunk spans pages",
    )
    slide_number: Optional[int] = Field(
        default=None,
        description="1-indexed slide number if sourced from presentation",
    )
    section_heading: Optional[str] = Field(
        default=None,
        description="Closest active heading or section title associated with this chunk",
    )
    character_count: int = Field(..., description="Total characters in chunk text")
    word_count: int = Field(..., description="Total words in chunk text")
    token_count: int = Field(..., description="Calculated token count in chunk text")

    def to_chroma_metadata(self) -> Dict[str, Union[str, int, float, bool]]:
        """Serialize metadata into a ChromaDB-compliant dictionary of primitive scalar values.

        ChromaDB collections enforce strict primitive typing: string, int, float, or bool.
        UUIDs are cast to strings and None values are safely omitted to prevent vector store errors.
        """
        payload: Dict[str, Union[str, int, float, bool]] = {
            "chunk_id": self.chunk_id,
            "document_id": str(self.document_id),
            "user_id": str(self.user_id),
            "chunk_index": self.chunk_index,
            "source_file_type": self.source_file_type,
            "source_filename": self.source_filename,
            "unit_type": self.unit_type,
            "character_count": self.character_count,
            "word_count": self.word_count,
            "token_count": self.token_count,
        }
        if self.start_page is not None:
            payload["start_page"] = self.start_page
        if self.end_page is not None:
            payload["end_page"] = self.end_page
        if self.slide_number is not None:
            payload["slide_number"] = self.slide_number
        if self.section_heading is not None:
            payload["section_heading"] = self.section_heading

        return payload


class Chunk(BaseModel):
    """A semantic text chunk with its associated citation metadata."""
    model_config = ConfigDict(from_attributes=True)

    chunk_id: str = Field(..., description="Unique deterministic identifier for the chunk")
    text: str = Field(..., description="Cleaned, normalized text content of the chunk")
    metadata: ChunkMetadata = Field(..., description="Structured citation and source provenance metadata")


class ChunkingResult(BaseModel):
    """Aggregate result of the semantic chunking process for a document."""
    model_config = ConfigDict(from_attributes=True)

    document_id: Optional[uuid.UUID] = Field(default=None, description="Document identifier if linked to DB record")
    total_chunks: int = Field(..., description="Total number of chunks produced")
    total_tokens: int = Field(..., description="Aggregate token count across all chunks")
    total_characters: int = Field(..., description="Aggregate character count across all chunks")
    chunks: List[Chunk] = Field(default_factory=list, description="Ordered list of generated chunks")
