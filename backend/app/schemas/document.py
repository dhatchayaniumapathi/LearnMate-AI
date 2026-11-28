"""Pydantic schemas for document metadata and lifecycle."""
import uuid
from datetime import datetime
from typing import List
from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    """Public document metadata schema with ORM mode serialization enabled.
    
    Security note: file_path is strictly excluded to prevent revealing
    underlying filesystem storage paths to clients.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique document identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    filename: str = Field(..., description="Server-assigned unique storage filename")
    original_filename: str = Field(..., description="Sanitized original filename as uploaded by the user")
    file_type: str = Field(..., description="Normalized document type extension (e.g., pdf, docx, pptx)")
    file_size: int = Field(..., description="File size in bytes")
    processing_status: str = Field(..., description="Document ingestion/processing lifecycle status")
    created_at: datetime = Field(..., description="Timestamp of document upload")
    updated_at: datetime = Field(..., description="Timestamp of last document status update")


class DocumentListResponse(BaseModel):
    """Response containing a list of user documents and total count."""
    documents: List[DocumentResponse] = Field(..., description="List of user documents")
    total: int = Field(..., description="Total count of documents")


class DocumentDeleteResponse(BaseModel):
    """Response schema returned upon successful document deletion."""
    message: str = Field(default="Document deleted successfully.", description="Status message")
    id: uuid.UUID = Field(..., description="Identifier of the deleted document")
