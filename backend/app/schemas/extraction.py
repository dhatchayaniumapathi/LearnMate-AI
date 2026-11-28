"""Pydantic schemas for document text extraction and structured citation units."""
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class ExtractedUnitType(str, Enum):
    """Semantic boundary types for extracted document units."""
    PAGE = "page"
    SLIDE = "slide"
    SECTION = "section"


class ExtractedUnit(BaseModel):
    """Granular unit of extracted document text with precise citation metadata."""
    model_config = ConfigDict(from_attributes=True)

    unit_type: ExtractedUnitType = Field(..., description="Boundary type (page, slide, or section)")
    unit_index: int = Field(..., description="1-indexed unit sequence number (e.g., page 1, slide 3)")
    title: Optional[str] = Field(default=None, description="Section heading or slide title if detected")
    text: str = Field(..., description="Sanitized, layout-preserved text for this unit")
    character_count: int = Field(..., description="Total character count in this unit")
    word_count: int = Field(..., description="Total word count in this unit")
    metadata: Dict[str, Any] = Field(
        default_factory=dict,
        description="Layout details, table indicators, notes flags, and source coordinates",
    )


class ExtractionResult(BaseModel):
    """Structured extraction payload produced by text extraction service."""
    model_config = ConfigDict(from_attributes=True)

    document_id: Optional[uuid.UUID] = Field(default=None, description="Document identifier if linked to DB record")
    file_type: str = Field(..., description="Normalized document type (pdf, docx, pptx)")
    total_units: int = Field(..., description="Total number of pages, slides, or sections extracted")
    total_characters: int = Field(..., description="Aggregate character count across all units")
    total_words: int = Field(..., description="Aggregate word count across all units")
    is_scanned_or_empty: bool = Field(
        default=False,
        description="True if document parsed successfully but contains no extractable digital text (e.g. scanned image PDF)",
    )
    units: List[ExtractedUnit] = Field(default_factory=list, description="Ordered list of extracted document units")
    full_text: str = Field(
        default="",
        description="Consolidated document text containing inline anchor markers (e.g. [Page 1], [Slide 2])",
    )
