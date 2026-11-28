"""PDF document text extractor using pypdf."""
import logging
import uuid
from pathlib import Path
from typing import List, Optional

import pypdf
from pypdf.errors import FileNotDecryptedError, PdfReadError

from app.schemas.extraction import ExtractedUnit, ExtractedUnitType, ExtractionResult
from app.services.extractors.base import BaseExtractor
from app.services.extractors.exceptions import (
    EncryptedDocumentError,
    EmptyDocumentTextError,
    MalformedDocumentError,
)

logger = logging.getLogger(__name__)


class PDFExtractor(BaseExtractor):
    """High-performance streaming PDF extractor preserving page boundaries."""

    def extract(self, file_path: Path, document_id: Optional[uuid.UUID] = None) -> ExtractionResult:
        """Extract page-by-page text and metadata from a PDF file."""
        if not file_path.exists():
            raise MalformedDocumentError("Target PDF file does not exist on disk.")

        try:
            reader = pypdf.PdfReader(str(file_path))
        except FileNotDecryptedError as exc:
            raise EncryptedDocumentError("PDF document is encrypted and requires a password.") from exc
        except (PdfReadError, Exception) as exc:
            logger.warning(f"Corrupted or unreadable PDF document: {exc}")
            raise MalformedDocumentError("Corrupted or unreadable PDF document structure.") from exc

        # Strict encryption verification
        if getattr(reader, "is_encrypted", False):
            raise EncryptedDocumentError("PDF document is password-protected or encrypted.")

        total_pages = len(reader.pages)
        if total_pages == 0:
            raise EmptyDocumentTextError("PDF document contains 0 pages.", is_scanned_or_empty=True)

        units: List[ExtractedUnit] = []
        total_chars = 0
        total_words = 0
        text_anchors: List[str] = []

        for page_idx, page in enumerate(reader.pages, start=1):
            try:
                raw_text = page.extract_text() or ""
            except Exception as exc:
                logger.warning(f"Failed extracting text from page {page_idx} of PDF: {exc}")
                raw_text = ""

            clean_text = self.normalize_text(raw_text)
            char_count = len(clean_text)
            word_count = len(clean_text.split()) if clean_text else 0

            total_chars += char_count
            total_words += word_count

            rotation = getattr(page, "rotation", 0)
            unit = ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=page_idx,
                title=f"Page {page_idx}",
                text=clean_text,
                character_count=char_count,
                word_count=word_count,
                metadata={
                    "page_number": page_idx,
                    "rotation": rotation,
                    "has_text": char_count > 0,
                },
            )
            units.append(unit)

            if clean_text:
                text_anchors.append(f"--- [Page {page_idx}] ---\n{clean_text}")

        # Check for scanned image or empty digital text
        if total_chars == 0:
            raise EmptyDocumentTextError(
                "PDF document contains no extractable digital text (file appears to be a scanned image or blank document).",
                is_scanned_or_empty=True,
            )

        full_text = "\n\n".join(text_anchors)

        return ExtractionResult(
            document_id=document_id,
            file_type="pdf",
            total_units=total_pages,
            total_characters=total_chars,
            total_words=total_words,
            is_scanned_or_empty=False,
            units=units,
            full_text=full_text,
        )
