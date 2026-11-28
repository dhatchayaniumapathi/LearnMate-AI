"""Abstract base extractor and common text normalization / OLE inspection utilities."""
import logging
import re
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from app.schemas.extraction import ExtractionResult
from app.services.extractors.exceptions import (
    EncryptedDocumentError,
    MalformedDocumentError,
)

logger = logging.getLogger(__name__)

# Standard 8-byte magic header for OLE Compound File Binary (CFBF) format
OLE_HEADER = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"

# Stream markers present in password-protected Microsoft Office documents
_OLE_ENCRYPTED_TARGETS = (
    b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d\x00P\x00a\x00c\x00k\x00a\x00g\x00e\x00",
    b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00i\x00o\x00n\x00I\x00n\x00f\x00o\x00",
    b"EncryptedPackage",
    b"EncryptionInfo",
)


class BaseExtractor(ABC):
    """Abstract base class for all file format text extractors."""

    @abstractmethod
    def extract(self, file_path: Path, document_id: Optional[uuid.UUID] = None) -> ExtractionResult:
        """Extract structured text and metadata from the document file.

        Args:
            file_path: Path to the stored document on disk.
            document_id: Optional database document identifier.

        Returns:
            ExtractionResult containing structured citation units and consolidated text.

        Raises:
            EncryptedDocumentError: If document is password-protected or encrypted.
            MalformedDocumentError: If document structure is corrupted or unreadable.
            EmptyDocumentTextError: If document contains no extractable digital text.
        """
        pass

    @classmethod
    def normalize_text(cls, text: Optional[str]) -> str:
        """Normalize extracted text without destroying meaningful structural layout.

        Cleaning operations:
        - Replaces null bytes and non-printable control characters (retains newlines and tabs).
        - Standardizes CRLF and CR line endings to LF.
        - Strips trailing whitespace per line.
        - Collapses three or more consecutive linebreaks to double linebreaks (paragraph breaks).
        - Strips leading and trailing outer whitespace.
        """
        if not text or not isinstance(text, str):
            return ""

        # Remove null bytes
        cleaned = text.replace("\x00", "")

        # Standardize line endings
        cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")

        # Strip non-printable control characters except tab and newline
        cleaned = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)

        # Strip trailing whitespace on each line
        lines = [line.rstrip() for line in cleaned.split("\n")]
        cleaned = "\n".join(lines)

        # Collapse excessive blank lines (3+ newlines -> 2 newlines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

        return cleaned.strip()

    @classmethod
    def check_ole_encryption(cls, file_path: Path) -> None:
        """Inspect file for OLE Compound File Binary (CFBF) header and Office encryption streams.

        Guarantees:
        1. Reliably detects Microsoft Office password-protected OLE containers without relying on
           arbitrary byte length cutoffs.
        2. Distinguishes confirmed OLE encryption from legacy binary or unsupported formats.
        3. Never misclassifies general malformed ZIP archives as encrypted documents.

        Raises:
            EncryptedDocumentError: If file is an OLE container with verified Office encryption streams.
            MalformedDocumentError: If file is an OLE container but lacks encryption streams (e.g. legacy .doc/.ppt).
        """
        chunk_size = 64 * 1024
        overlap = 128

        try:
            with open(file_path, "rb") as f:
                header = f.read(8)
                if header != OLE_HEADER:
                    return  # Not an OLE compound container; proceed with normal OpenXML parser

                # OLE header confirmed. Scan through file to identify encryption streams.
                f.seek(0)
                prev_tail = b""
                is_encrypted_package = False

                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    window = prev_tail + chunk
                    for target in _OLE_ENCRYPTED_TARGETS:
                        if target in window:
                            is_encrypted_package = True
                            break
                    if is_encrypted_package:
                        break
                    prev_tail = chunk[-overlap:]

                if is_encrypted_package:
                    raise EncryptedDocumentError(
                        "Document is password-protected using Microsoft Office encryption."
                    )
                else:
                    raise MalformedDocumentError(
                        "File is an OLE compound container (legacy binary format or invalid container) "
                        "rather than a valid OpenXML archive."
                    )
        except (EncryptedDocumentError, MalformedDocumentError):
            raise
        except OSError as exc:
            logger.warning(f"Unable to read file during format inspection: {exc}")
            raise MalformedDocumentError(
                "Unable to read document file during format inspection."
            ) from exc
