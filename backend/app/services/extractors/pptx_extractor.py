"""PPTX presentation text extractor using python-pptx preserving slide order, tables, and notes."""
import logging
import uuid
import zipfile
from pathlib import Path
from typing import List, Optional

import pptx
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.schemas.extraction import ExtractedUnit, ExtractedUnitType, ExtractionResult
from app.services.extractors.base import BaseExtractor
from app.services.extractors.exceptions import (
    EmptyDocumentTextError,
    EncryptedDocumentError,
    MalformedDocumentError,
)

logger = logging.getLogger(__name__)


class PPTXExtractor(BaseExtractor):
    """PPTX extractor preserving slide indexing, natural reading order, tables, and speaker notes."""

    def extract(self, file_path: Path, document_id: Optional[uuid.UUID] = None) -> ExtractionResult:
        """Extract slide-by-slide text, tables, and notes from a PowerPoint (.pptx) file."""
        if not file_path.exists():
            raise MalformedDocumentError("Target PPTX file does not exist on disk.")

        # 1. Reliable detection for password-protected OLE Compound containers
        self.check_ole_encryption(file_path)

        # 2. Check for standard encrypted ZIP entries or corrupted archive
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                for info in zf.infolist():
                    if info.flag_bits & 0x1:
                        raise EncryptedDocumentError("PPTX archive contains password-protected or encrypted entries.")
        except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            logger.warning(f"Corrupted or malformed PPTX archive: {exc}")
            raise MalformedDocumentError("Corrupted or malformed PPTX archive.") from exc

        # 3. Open presentation structure
        try:
            prs = pptx.Presentation(str(file_path))
        except Exception as exc:
            logger.warning(f"Failed to parse PPTX presentation structure: {exc}")
            raise MalformedDocumentError("Failed to parse PPTX presentation structure.") from exc

        total_slides = len(prs.slides)
        if total_slides == 0:
            raise EmptyDocumentTextError("PPTX presentation contains 0 slides.", is_scanned_or_empty=True)

        units: List[ExtractedUnit] = []
        total_chars = 0
        total_words = 0

        def _flatten_shapes(shapes_collection):
            """Recursively unnest grouped shapes while collecting all leaf shapes."""
            flat = []
            for s in shapes_collection:
                if getattr(s, "shape_type", None) == MSO_SHAPE_TYPE.GROUP or hasattr(s, "shapes"):
                    try:
                        flat.extend(_flatten_shapes(s.shapes))
                    except Exception as exc:
                        logger.debug(f"Failed unpacking nested group shape: {exc}")
                else:
                    flat.append(s)
            return flat

        for slide_idx, slide in enumerate(prs.slides, start=1):
            slide_title: Optional[str] = None
            slide_blocks: List[str] = []
            has_table = False

            # Detect title shape if available
            try:
                if slide.shapes.title and slide.shapes.title.text:
                    clean_title = self.normalize_text(slide.shapes.title.text)
                    if clean_title:
                        slide_title = clean_title
            except Exception:
                slide_title = None

            # Sort all shapes (including recursively unpacked grouped shapes) by
            # spatial vertical coordinate (top) then horizontal (left)
            # to guarantee natural reading order (top-to-bottom, left-to-right)
            def _shape_sort_key(s):
                top = getattr(s, "top", 0) or 0
                left = getattr(s, "left", 0) or 0
                return (top, left)

            all_leaf_shapes = _flatten_shapes(slide.shapes)
            sorted_shapes = sorted(all_leaf_shapes, key=_shape_sort_key)

            for shape in sorted_shapes:
                # 1. Text frame shapes (titles, text boxes, outlines)
                if getattr(shape, "has_text_frame", False) and shape.text_frame:
                    shape_text = self.normalize_text(shape.text_frame.text)
                    if shape_text:
                        # Avoid duplicating the title if it was already captured
                        if shape == getattr(slide.shapes, "title", None):
                            slide_blocks.append(f"# {shape_text}")
                        else:
                            slide_blocks.append(shape_text)

                # 2. Table shapes
                elif getattr(shape, "has_table", False) and shape.table:
                    md_table = self._format_table_to_markdown(shape.table)
                    if md_table:
                        has_table = True
                        slide_blocks.append(md_table)

            # 3. Speaker notes
            notes_text: Optional[str] = None
            try:
                if getattr(slide, "has_notes_slide", False) and slide.notes_slide:
                    notes_frame = getattr(slide.notes_slide, "notes_text_frame", None)
                    if notes_frame and notes_frame.text:
                        raw_notes = self.normalize_text(notes_frame.text)
                        # Filter out default placeholder slide numbers in notes
                        if raw_notes and raw_notes != str(slide_idx):
                            notes_text = raw_notes
                            slide_blocks.append(f"**Speaker Notes:**\n{notes_text}")
            except Exception as exc:
                logger.debug(f"Could not extract notes from slide {slide_idx}: {exc}")

            slide_text = "\n\n".join(slide_blocks).strip()
            char_count = len(slide_text)
            word_count = len(slide_text.split()) if slide_text else 0

            total_chars += char_count
            total_words += word_count

            unit = ExtractedUnit(
                unit_type=ExtractedUnitType.SLIDE,
                unit_index=slide_idx,
                title=slide_title or f"Slide {slide_idx}",
                text=slide_text,
                character_count=char_count,
                word_count=word_count,
                metadata={
                    "slide_number": slide_idx,
                    "has_table": has_table,
                    "has_notes": bool(notes_text),
                },
            )
            units.append(unit)

        if total_chars == 0:
            raise EmptyDocumentTextError(
                "PPTX presentation contains no extractable text.",
                is_scanned_or_empty=True,
            )

        full_text_blocks = [
            f"--- [Slide {u.unit_index}: {u.title or f'Slide {u.unit_index}'}] ---\n{u.text}"
            for u in units
            if u.text
        ]
        full_text = "\n\n".join(full_text_blocks)

        return ExtractionResult(
            document_id=document_id,
            file_type="pptx",
            total_units=total_slides,
            total_characters=total_chars,
            total_words=total_words,
            is_scanned_or_empty=False,
            units=units,
            full_text=full_text,
        )

    def _format_table_to_markdown(self, table) -> str:
        """Convert a python-pptx Table into clean Markdown table syntax."""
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
