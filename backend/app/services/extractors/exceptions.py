"""Domain exceptions for document text extraction."""
from typing import Optional


class TextExtractionError(Exception):
    """Base exception for all document text extraction failures."""

    def __init__(self, message: str, is_scanned_or_empty: bool = False):
        super().__init__(message)
        self.message = message
        self.is_scanned_or_empty = is_scanned_or_empty


class EncryptedDocumentError(TextExtractionError):
    """Raised when a document is password-protected or encrypted."""
    pass


class MalformedDocumentError(TextExtractionError):
    """Raised when a document is corrupted, incomplete, or fails format parsing."""
    pass


class EmptyDocumentTextError(TextExtractionError):
    """Raised when a document is valid but contains no extractable digital text (e.g. scanned image PDF)."""

    def __init__(self, message: str = "Document contains no extractable text (file appears to be a scanned image or blank document).", is_scanned_or_empty: bool = True):
        super().__init__(message, is_scanned_or_empty=is_scanned_or_empty)


class UnsupportedExtractionFormatError(TextExtractionError):
    """Raised when text extraction is requested for an unsupported file extension."""
    pass
