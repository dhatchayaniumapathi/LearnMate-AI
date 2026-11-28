"""DOCX document text extractor using python-docx preserving reading order and tables."""
import logging
import uuid
import zipfile
from pathlib import Path
from typing import List, Optional

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.schemas.extraction import ExtractedUnit, ExtractedUnitType, ExtractionResult
from app.services.extractors.base import BaseExtractor
from app.services.extractors.exceptions import (
    EmptyDocumentTextError,
    EncryptedDocumentError,
    MalformedDocumentError,
)

logger = logging.getLogger(__name__)


class DOCXExtractor(BaseExtractor):
    """DOCX extractor preserving document reading order, heading levels, and tables."""

    def extract(self, file_path: Path, document_id: Optional[uuid.UUID] = None) -> ExtractionResult:
        """Extract sequential text, headings, and tables from a Word (.docx) document."""
        if not file_path.exists():
            raise MalformedDocumentError("Target DOCX file does not exist on disk.")

        # 1. Reliable detection for password-protected OLE Compound containers
        self.check_ole_encryption(file_path)

        # 2. Check for standard encrypted ZIP entries or corrupted archive
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                for info in zf.infolist():
                    if info.flag_bits & 0x1:
                        raise EncryptedDocumentError("DOCX archive contains password-protected or encrypted entries.")
        except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            logger.warning(f"Corrupted or malformed DOCX archive: {exc}")
            raise MalformedDocumentError("Corrupted or malformed DOCX archive.") from exc

        # 3. Open document structure
        try:
            doc = docx.Document(str(file_path))
        except Exception as exc:
            logger.warning(f"Failed to parse DOCX document structure: {exc}")
            raise MalformedDocumentError("Failed to parse DOCX document structure.") from exc

        # 4. In-order traversal across paragraphs and tables
        units: List[ExtractedUnit] = []
        current_section_title = "Document Content"
        current_section_blocks: List[str] = []
        section_idx = 1
        has_tables = False

        def _flush_section() -> None:
            nonlocal section_idx, current_section_blocks, current_section_title
            if not current_section_blocks:
                return
            section_text = "\n\n".join(current_section_blocks).strip()
            if not section_text:
                current_section_blocks = []
                return

            char_count = len(section_text)
            word_count = len(section_text.split())
            units.append(
                ExtractedUnit(
                    unit_type=ExtractedUnitType.SECTION,
                    unit_index=section_idx,
                    title=current_section_title,
                    text=section_text,
                    character_count=char_count,
                    word_count=word_count,
                    metadata={"section_number": section_idx, "has_table": has_tables},
                )
            )
            section_idx += 1
            current_section_blocks = []

        for elem in doc.element.body:
            tag = elem.tag.lower()
            if tag.endswith("p"):
                # Paragraph element
                p = Paragraph(elem, doc)
                text = self.normalize_text(p.text)
                if not text:
                    continue

                style_name = (getattr(p.style, "name", "") or "").strip().lower()
                if style_name.startswith("heading 1") or style_name == "title":
                    _flush_section()
                    current_section_title = text
                    current_section_blocks.append(f"# {text}")
                elif style_name.startswith("heading 2"):
                    current_section_blocks.append(f"## {text}")
                elif style_name.startswith("heading 3"):
                    current_section_blocks.append(f"### {text}")
                else:
                    current_section_blocks.append(text)

            elif tag.endswith("tbl"):
                # Table element
                tbl = Table(elem, doc)
                md_table = self._format_table_to_markdown(tbl)
                if md_table:
                    has_tables = True
                    current_section_blocks.append(md_table)

        _flush_section()

        total_chars = sum(u.character_count for u in units)
        total_words = sum(u.word_count for u in units)

        if total_chars == 0:
            raise EmptyDocumentTextError(
                "DOCX document contains no extractable text.",
                is_scanned_or_empty=True,
            )

        full_text_blocks = [
            f"--- [Section {u.unit_index}: {u.title or 'Content'}] ---\n{u.text}"
            for u in units
        ]
        full_text = "\n\n".join(full_text_blocks)

        return ExtractionResult(
            document_id=document_id,
            file_type="docx",
            total_units=len(units),
            total_characters=total_chars,
            total_words=total_words,
            is_scanned_or_empty=False,
            units=units,
            full_text=full_text,
        )

    def _format_table_to_markdown(self, table: Table) -> str:
        """Convert a python-docx Table into clean, Markdown table syntax."""
        raw_rows = []
        for row in table.rows:
            row_cells = []
            for cell in row.cells:
                cell_text = self.normalize_text(cell.text).replace("\n", " ").replace("|", "\\|")
                row_cells.append(cell_text)
            raw_rows.append(row_cells)

        if not raw_rows or not any(any(c for c in r) for r in raw_rows):
            return ""

        col_count = max(len(r) for r in raw_rows)
        if col_count == 0:
            return ""

        padded_rows = [r + [""] * (col_count - len(r)) for r in raw_rows]
        header = padded_rows[0]
        divider = ["---"] * col_count

        lines = [
            "| " + " | ".join(header) + " |",
            "| " + " | ".join(divider) + " |",
        ]
        for row in padded_rows[1:]:
            lines.append("| " + " | ".join(row) + " |")

        return "\n".join(lines)
