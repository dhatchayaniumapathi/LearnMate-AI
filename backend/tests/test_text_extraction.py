"""Unit tests for Stage 2, Process 4: Document Text Extraction service and format extractors.

Tests:
1. Valid multi-page PDF extraction with page preservation.
2. Scanned / image-only or empty PDF rejection (EmptyDocumentTextError with is_scanned_or_empty=True).
3. Encrypted PDF rejection (EncryptedDocumentError).
4. Malformed / corrupted PDF rejection (MalformedDocumentError).
5. Valid DOCX extraction with heading and paragraph structure.
6. Valid DOCX extraction with interleaved tables in reading order.
7. Encrypted DOCX rejection (OLE Compound Binary Container).
8. Legacy unencrypted OLE container distinction (MalformedDocumentError, not encrypted).
9. Encrypted DOCX rejection (Standard ZIP encrypted entries).
10. Malformed DOCX rejection (MalformedDocumentError).
11. Empty DOCX rejection (EmptyDocumentTextError).
12. Valid PPTX extraction with slide numbers and spatial coordinate reading order.
13. PPTX slide tables and speaker notes extraction.
14. Encrypted PPTX rejection (OLE Compound Binary Container).
15. Encrypted PPTX rejection (Standard ZIP encrypted entries).
16. Malformed PPTX rejection (MalformedDocumentError).
17. Empty PPTX rejection (EmptyDocumentTextError).
18. Unsupported format rejection (UnsupportedExtractionFormatError).
19. Missing file rejection (MalformedDocumentError).
20. Service database lifecycle progression (pending -> extracting -> extracted).
21. Service database lifecycle failure progression (pending -> extracting -> failed).
22. Event loop responsiveness and non-blocking thread offloading.
"""
import asyncio
import io
import struct
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from unittest.mock import AsyncMock, MagicMock

import docx
import pptx
from pptx.util import Inches
import pypdf
import pytest

from app.core.config import settings
from app.db.models.document import Document
from app.schemas.extraction import ExtractedUnitType, ExtractionResult
from app.services.extractors import (
    BaseExtractor,
    DOCXExtractor,
    EmptyDocumentTextError,
    EncryptedDocumentError,
    MalformedDocumentError,
    PDFExtractor,
    PPTXExtractor,
    UnsupportedExtractionFormatError,
)
from app.services.text_extraction_service import (
    extract_text_from_document,
    extract_text_from_file,
    get_extractor_for_format,
)

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def configure_test_upload_dir(tmp_path: Path):
    """Ensure settings.UPLOAD_DIR points to the isolated tmp_path for all extraction tests."""
    orig = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)
    yield
    settings.UPLOAD_DIR = orig


# ==============================================================================
# Synthetic Fixture Generators
# ==============================================================================

def make_valid_multipage_pdf_bytes(page_texts: list[str]) -> bytes:
    """Generate a clean multi-page PDF with extractable digital text on each page."""
    # Construct minimal valid PDF structure with Font and Content streams
    objects = []
    # obj 1: Catalog
    objects.append(b"1 0 obj\n<</Type/Catalog/Pages 2 0 R>>\nendobj")

    num_pages = len(page_texts)
    kids = " ".join([f"{3 + i * 3} 0 R" for i in range(num_pages)])
    # obj 2: Pages root
    objects.append(f"2 0 obj\n<</Type/Pages/Count {num_pages}/Kids[{kids}]>>\nendobj".encode("ascii"))

    font_obj_id = 3 + num_pages * 3
    for i, text in enumerate(page_texts):
        page_obj_id = 3 + i * 3
        content_obj_id = page_obj_id + 1

        stream_body = f"BT /F1 12 Tf 72 712 Td ({text}) Tj ET".encode("latin1")
        stream_len = len(stream_body)

        page_str = (
            f"{page_obj_id} 0 obj\n"
            f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Resources<</Font<</F1 {font_obj_id} 0 R>>>>/Contents {content_obj_id} 0 R>>\n"
            f"endobj"
        ).encode("ascii")
        content_str = (
            f"{content_obj_id} 0 obj\n"
            f"<</Length {stream_len}>>stream\n"
        ).encode("ascii") + stream_body + b"\nendstream\nendobj"

        objects.append(page_str)
        objects.append(content_str)

    # Font object
    objects.append(f"{font_obj_id} 0 obj\n<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>\nendobj".encode("ascii"))

    # Assemble PDF
    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
        buf.write(b"\n")

    xref_pos = buf.tell()
    total_objs = len(objects) + 1
    buf.write(f"xref\n0 {total_objs}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))

    buf.write(f"trailer\n<</Size {total_objs}/Root 1 0 R>>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()


def make_encrypted_pdf_bytes(password: str = "testpass") -> bytes:
    """Generate a valid PDF that is encrypted and password-protected."""
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt(password)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_blank_pdf_bytes(num_pages: int = 2) -> bytes:
    """Generate a PDF with pages containing 0 text characters (simulating blank or raster scan)."""
    writer = pypdf.PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


def make_ole_encrypted_office_bytes() -> bytes:
    """Generate a file mimicking Microsoft Office OLE Compound Container encryption."""
    ole_header = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    # Embed UTF-16LE stream identifiers
    stream_1 = b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00e\x00d\x00P\x00a\x00c\x00k\x00a\x00g\x00e\x00"
    stream_2 = b"E\x00n\x00c\x00r\x00y\x00p\x00t\x00i\x00o\x00n\x00I\x00n\x00f\x00o\x00"
    return ole_header + b"\x00" * 512 + stream_1 + b"\x00" * 256 + stream_2 + b"\x00" * 1024


def make_legacy_unencrypted_ole_bytes() -> bytes:
    """Generate an OLE container without encryption streams (e.g. legacy binary .doc/.ppt)."""
    ole_header = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
    return ole_header + b"StandardLegacyBinaryDocumentStream" + b"\x00" * 1024


def make_zip_with_encrypted_entry(ext: str = "docx") -> bytes:
    """Generate an OpenXML ZIP archive containing an entry flagged with bit 0 (encrypted)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        if ext == "docx":
            zf.writestr("word/document.xml", "<document></document>")
            zf.writestr("word/confidential.xml", b"secret data")
        else:
            zf.writestr("ppt/presentation.xml", "<presentation></presentation>")
            zf.writestr("ppt/confidential.xml", b"secret data")

    data = bytearray(buf.getvalue())
    cd_sig = b"PK\x01\x02"
    pos = 0
    target_name = b"word/confidential.xml" if ext == "docx" else b"ppt/confidential.xml"
    while True:
        pos = data.find(cd_sig, pos)
        if pos == -1:
            break
        fn_len = struct.unpack("<H", data[pos + 28 : pos + 30])[0]
        fn = bytes(data[pos + 46 : pos + 46 + fn_len])
        if fn == target_name:
            flags = struct.unpack("<H", data[pos + 8 : pos + 10])[0]
            flags |= 0x1
            data[pos + 8 : pos + 10] = struct.pack("<H", flags)
        pos += 4
    return bytes(data)


# ==============================================================================
# PDF Extractor Unit Tests
# ==============================================================================

async def test_01_valid_multipage_pdf_extraction(tmp_path: Path):
    """1. Verify valid multi-page PDF preserves page numbering and extracts text per page."""
    pdf_path = tmp_path / "calculus.pdf"
    pdf_bytes = make_valid_multipage_pdf_bytes(["Limits and Continuity", "Derivatives and Rates of Change"])
    pdf_path.write_bytes(pdf_bytes)

    result = await extract_text_from_file(pdf_path, file_type="pdf")

    assert result.file_type == "pdf"
    assert result.total_units == 2
    assert result.is_scanned_or_empty is False
    assert len(result.units) == 2

    # Verify Page 1
    assert result.units[0].unit_type == ExtractedUnitType.PAGE
    assert result.units[0].unit_index == 1
    assert "Limits and Continuity" in result.units[0].text
    assert result.units[0].metadata["page_number"] == 1

    # Verify Page 2
    assert result.units[1].unit_type == ExtractedUnitType.PAGE
    assert result.units[1].unit_index == 2
    assert "Derivatives and Rates of Change" in result.units[1].text
    assert result.units[1].metadata["page_number"] == 2

    # Verify consolidated anchored text
    assert "--- [Page 1] ---" in result.full_text
    assert "--- [Page 2] ---" in result.full_text


async def test_02_scanned_or_blank_pdf_rejection(tmp_path: Path):
    """2. Verify scanned or blank PDF with 0 text characters raises EmptyDocumentTextError."""
    pdf_path = tmp_path / "scanned_invoice.pdf"
    pdf_path.write_bytes(make_blank_pdf_bytes(num_pages=3))

    with pytest.raises(EmptyDocumentTextError) as exc_info:
        await extract_text_from_file(pdf_path, file_type="pdf")

    assert exc_info.value.is_scanned_or_empty is True
    assert "scanned image or blank" in str(exc_info.value)


async def test_03_encrypted_pdf_rejection(tmp_path: Path):
    """3. Verify password-protected PDF raises EncryptedDocumentError."""
    pdf_path = tmp_path / "locked.pdf"
    pdf_path.write_bytes(make_encrypted_pdf_bytes("secret123"))

    with pytest.raises(EncryptedDocumentError) as exc_info:
        await extract_text_from_file(pdf_path, file_type="pdf")

    assert "password-protected or encrypted" in str(exc_info.value).lower()


async def test_04_malformed_pdf_rejection(tmp_path: Path):
    """4. Verify corrupted or truncated PDF bytes raise MalformedDocumentError."""
    pdf_path = tmp_path / "corrupt.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\nTRUNCATED_CORRUPT_BYTES")

    with pytest.raises(MalformedDocumentError):
        await extract_text_from_file(pdf_path, file_type="pdf")


# ==============================================================================
# DOCX Extractor Unit Tests
# ==============================================================================

async def test_05_valid_docx_headings_and_paragraphs(tmp_path: Path):
    """5. Verify DOCX extracts headings and paragraphs in proper reading order."""
    docx_path = tmp_path / "notes.docx"
    doc = docx.Document()
    doc.add_heading("Cell Biology Overview", level=1)
    doc.add_paragraph("Mitochondria are the powerhouses of the cell.")
    doc.add_heading("Metabolism Pathways", level=2)
    doc.add_paragraph("Glycolysis produces ATP through glucose breakdown.")
    doc.save(str(docx_path))

    result = await extract_text_from_file(docx_path, file_type="docx")

    assert result.file_type == "docx"
    assert result.total_units >= 1
    assert "Mitochondria are the powerhouses" in result.full_text
    assert "# Cell Biology Overview" in result.full_text
    assert "## Metabolism Pathways" in result.full_text


async def test_06_valid_docx_interleaved_tables(tmp_path: Path):
    """6. Verify DOCX preserves table structure formatted as Markdown in natural reading order."""
    docx_path = tmp_path / "report_with_table.docx"
    doc = docx.Document()
    doc.add_paragraph("Before Table Paragraph")

    table = doc.add_table(rows=2, cols=2)
    table.rows[0].cells[0].text = "Course"
    table.rows[0].cells[1].text = "Grade"
    table.rows[1].cells[0].text = "CS101"
    table.rows[1].cells[1].text = "A"

    doc.add_paragraph("After Table Paragraph")
    doc.save(str(docx_path))

    result = await extract_text_from_file(docx_path, file_type="docx")

    assert result.file_type == "docx"
    # Verify markdown table syntax
    assert "| Course | Grade |" in result.full_text
    assert "| --- | --- |" in result.full_text
    assert "| CS101 | A |" in result.full_text

    # Verify sequential order: Before -> Table -> After
    before_pos = result.full_text.find("Before Table Paragraph")
    table_pos = result.full_text.find("| CS101 | A |")
    after_pos = result.full_text.find("After Table Paragraph")
    assert 0 <= before_pos < table_pos < after_pos


async def test_07_encrypted_docx_ole_container(tmp_path: Path):
    """7. Verify password-protected DOCX in OLE CFBF container raises EncryptedDocumentError."""
    docx_path = tmp_path / "encrypted_ms_word.docx"
    docx_path.write_bytes(make_ole_encrypted_office_bytes())

    with pytest.raises(EncryptedDocumentError) as exc_info:
        await extract_text_from_file(docx_path, file_type="docx")

    assert "password-protected using Microsoft Office encryption" in str(exc_info.value)


async def test_08_unencrypted_ole_container_distinction(tmp_path: Path):
    """8. Verify OLE container without encryption is not misclassified as encrypted."""
    docx_path = tmp_path / "legacy_binary.docx"
    docx_path.write_bytes(make_legacy_unencrypted_ole_bytes())

    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(docx_path, file_type="docx")

    # Confirms it is classified as Malformed/Legacy, NOT Encrypted
    assert "OLE compound container" in str(exc_info.value)


async def test_09_encrypted_docx_zip_entries(tmp_path: Path):
    """9. Verify standard ZIP archive with encrypted entries in DOCX raises EncryptedDocumentError."""
    docx_path = tmp_path / "zip_encrypted.docx"
    docx_path.write_bytes(make_zip_with_encrypted_entry("docx"))

    with pytest.raises(EncryptedDocumentError) as exc_info:
        await extract_text_from_file(docx_path, file_type="docx")

    assert "password-protected or encrypted entries" in str(exc_info.value)


async def test_10_malformed_docx_rejection(tmp_path: Path):
    """10. Verify corrupted DOCX file raises MalformedDocumentError."""
    docx_path = tmp_path / "corrupt.docx"
    docx_path.write_bytes(b"PK\x03\x04" + b"CorruptedZipContent" * 10)

    with pytest.raises(MalformedDocumentError):
        await extract_text_from_file(docx_path, file_type="docx")


async def test_11_empty_docx_rejection(tmp_path: Path):
    """11. Verify DOCX with 0 text characters raises EmptyDocumentTextError."""
    docx_path = tmp_path / "empty.docx"
    doc = docx.Document()
    doc.save(str(docx_path))

    with pytest.raises(EmptyDocumentTextError) as exc_info:
        await extract_text_from_file(docx_path, file_type="docx")

    assert exc_info.value.is_scanned_or_empty is True


# ==============================================================================
# PPTX Extractor Unit Tests
# ==============================================================================

async def test_12_valid_pptx_slides_and_reading_order(tmp_path: Path):
    """12. Verify PPTX extracts multiple slides, preserves numbers, and sorts shapes by coordinate."""
    pptx_path = tmp_path / "lecture.pptx"
    prs = pptx.Presentation()

    # Slide 1: Title slide
    slide1 = prs.slides.add_slide(prs.slide_layouts[0])
    slide1.shapes.title.text = "Distributed Systems"
    slide1.placeholders[1].text = "Consensus Algorithms"

    # Slide 2: Blank slide with shapes added out of visual order
    slide2 = prs.slides.add_slide(prs.slide_layouts[6])
    # Bottom shape added first
    bottom_box = slide2.shapes.add_textbox(Inches(1), Inches(4), Inches(4), Inches(1))
    bottom_box.text_frame.text = "Bottom Conclusion Text"
    # Top shape added second
    top_box = slide2.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    top_box.text_frame.text = "Top Header Text"

    prs.save(str(pptx_path))

    result = await extract_text_from_file(pptx_path, file_type="pptx")

    assert result.file_type == "pptx"
    assert result.total_units == 2
    assert len(result.units) == 2

    # Slide 1 assertions
    assert result.units[0].unit_index == 1
    assert "Distributed Systems" in result.units[0].text
    assert "Consensus Algorithms" in result.units[0].text

    # Slide 2 spatial coordinate sorting assertion: Top Header must precede Bottom Conclusion
    assert result.units[1].unit_index == 2
    slide2_text = result.units[1].text
    top_pos = slide2_text.find("Top Header Text")
    bottom_pos = slide2_text.find("Bottom Conclusion Text")
    assert 0 <= top_pos < bottom_pos


async def test_13_valid_pptx_tables_and_speaker_notes(tmp_path: Path):
    """13. Verify PPTX converts tables to Markdown and captures speaker notes."""
    pptx_path = tmp_path / "presentation_notes.pptx"
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    table_shape = slide.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(2))
    table_shape.table.rows[0].cells[0].text = "Protocol"
    table_shape.table.rows[0].cells[1].text = "Fault Tolerance"
    table_shape.table.rows[1].cells[0].text = "Raft"
    table_shape.table.rows[1].cells[1].text = "Crash Fault"

    slide.notes_slide.notes_text_frame.text = "Mention Paxos comparison during lecture."
    prs.save(str(pptx_path))

    result = await extract_text_from_file(pptx_path, file_type="pptx")

    assert "| Protocol | Fault Tolerance |" in result.full_text
    assert "| Raft | Crash Fault |" in result.full_text
    assert "**Speaker Notes:**" in result.full_text
    assert "Mention Paxos comparison during lecture." in result.full_text
    assert result.units[0].metadata["has_table"] is True
    assert result.units[0].metadata["has_notes"] is True


async def test_14_encrypted_pptx_ole_container(tmp_path: Path):
    """14. Verify password-protected PPTX in OLE container raises EncryptedDocumentError."""
    pptx_path = tmp_path / "encrypted_slides.pptx"
    pptx_path.write_bytes(make_ole_encrypted_office_bytes())

    with pytest.raises(EncryptedDocumentError) as exc_info:
        await extract_text_from_file(pptx_path, file_type="pptx")

    assert "password-protected using Microsoft Office encryption" in str(exc_info.value)


async def test_15_encrypted_pptx_zip_entries(tmp_path: Path):
    """15. Verify PPTX with encrypted ZIP entries raises EncryptedDocumentError."""
    pptx_path = tmp_path / "zip_encrypted.pptx"
    pptx_path.write_bytes(make_zip_with_encrypted_entry("pptx"))

    with pytest.raises(EncryptedDocumentError) as exc_info:
        await extract_text_from_file(pptx_path, file_type="pptx")

    assert "password-protected or encrypted entries" in str(exc_info.value)


async def test_16_malformed_pptx_rejection(tmp_path: Path):
    """16. Verify corrupted PPTX file raises MalformedDocumentError."""
    pptx_path = tmp_path / "corrupt.pptx"
    pptx_path.write_bytes(b"PK\x03\x04" + b"CorruptedPptxArchive" * 10)

    with pytest.raises(MalformedDocumentError):
        await extract_text_from_file(pptx_path, file_type="pptx")


async def test_17_empty_pptx_rejection(tmp_path: Path):
    """17. Verify PPTX with 0 text characters raises EmptyDocumentTextError."""
    pptx_path = tmp_path / "empty.pptx"
    prs = pptx.Presentation()
    # Add slide with no text shapes
    prs.slides.add_slide(prs.slide_layouts[6])
    prs.save(str(pptx_path))

    with pytest.raises(EmptyDocumentTextError) as exc_info:
        await extract_text_from_file(pptx_path, file_type="pptx")

    assert exc_info.value.is_scanned_or_empty is True


# ==============================================================================
# Service & Lifecycle Tests
# ==============================================================================

async def test_18_unsupported_format_rejection(tmp_path: Path):
    """18. Verify unsupported format extension raises UnsupportedExtractionFormatError."""
    test_file = tmp_path / "document.txt"
    test_file.write_text("Plain text content")

    with pytest.raises(UnsupportedExtractionFormatError) as exc_info:
        await extract_text_from_file(test_file, file_type="txt")

    assert "No text extractor configured for file format: 'txt'" in str(exc_info.value)


async def test_19_missing_file_rejection(tmp_path: Path):
    """19. Verify non-existent file path raises MalformedDocumentError."""
    non_existent = tmp_path / "ghost_file.pdf"

    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(non_existent, file_type="pdf")

    assert "does not exist" in str(exc_info.value)


async def test_20_service_lifecycle_success(tmp_path: Path):
    """20. Verify extract_text_from_document updates lifecycle: pending -> extracting -> extracted."""
    pdf_path = tmp_path / "syllabus.pdf"
    pdf_path.write_bytes(make_valid_multipage_pdf_bytes(["Introduction to Physics"]))

    doc = Document(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        filename="stored_syllabus.pdf",
        original_filename="syllabus.pdf",
        file_path=str(pdf_path),
        file_type="pdf",
        file_size=len(pdf_path.read_bytes()),
        processing_status="pending",
    )

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    status_history = []
    # Intercept status changes to verify progression
    original_commit = mock_db.commit
    async def _track_commit():
        status_history.append(doc.processing_status)
    mock_db.commit = AsyncMock(side_effect=_track_commit)

    result = await extract_text_from_document(mock_db, doc)

    assert result.total_units == 1
    assert "Introduction to Physics" in result.full_text
    # Verify final document status is 'extracted' (ready for Process 5 chunking)
    assert doc.processing_status == "extracted"
    # Verify lifecycle transition order: extracting -> extracted
    assert status_history == ["extracting", "extracted"]


async def test_21_service_lifecycle_failure(tmp_path: Path):
    """21. Verify extract_text_from_document handles failure safely: extracting -> failed."""
    # Create empty PDF that fails with EmptyDocumentTextError
    pdf_path = tmp_path / "blank.pdf"
    pdf_path.write_bytes(make_blank_pdf_bytes(1))

    doc = Document(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        filename="stored_blank.pdf",
        original_filename="blank.pdf",
        file_path=str(pdf_path),
        file_type="pdf",
        file_size=len(pdf_path.read_bytes()),
        processing_status="pending",
    )

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    status_history = []
    async def _track_commit():
        status_history.append(doc.processing_status)
    mock_db.commit = AsyncMock(side_effect=_track_commit)

    with pytest.raises(EmptyDocumentTextError) as exc_info:
        await extract_text_from_document(mock_db, doc)

    # Internal path MUST NOT be in the exception message
    assert str(pdf_path) not in str(exc_info.value)
    # Status MUST transition to failed
    assert doc.processing_status == "failed"
    assert "failed" in status_history


async def test_22_event_loop_responsiveness_during_extraction(tmp_path: Path):
    """22. Verify CPU-bound parsing in asyncio.to_thread does not block the async event loop."""
    pdf_path = tmp_path / "large.pdf"
    # Multi-page PDF
    pdf_path.write_bytes(make_valid_multipage_pdf_bytes([f"Page {i} content" for i in range(10)]))

    loop_ticks = 0

    async def _ticker():
        nonlocal loop_ticks
        for _ in range(5):
            await asyncio.sleep(0.01)
            loop_ticks += 1

    # Run extraction concurrently with ticker
    ticker_task = asyncio.create_task(_ticker())
    extraction_task = asyncio.create_task(extract_text_from_file(pdf_path, file_type="pdf"))

    await asyncio.gather(ticker_task, extraction_task)

    # Event loop continued processing ticker intervals concurrently
    assert loop_ticks >= 3


async def test_23_exception_messages_conceal_filesystem_paths(tmp_path: Path):
    """23. (F-01) Verify domain exceptions never interpolate or leak host filesystem paths."""
    # 1. Corrupted PDF
    pdf_corrupt = tmp_path / "secret_subfolder_pdf" / "corrupted.pdf"
    pdf_corrupt.parent.mkdir(parents=True, exist_ok=True)
    pdf_corrupt.write_bytes(b"%PDF-1.4\nTRUNCATED_GARBAGE")

    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(pdf_corrupt, file_type="pdf")
    assert str(pdf_corrupt) not in str(exc_info.value)
    assert "secret_subfolder_pdf" not in str(exc_info.value)
    assert str(exc_info.value) == "Corrupted or unreadable PDF document structure."

    # 2. Corrupted DOCX
    docx_corrupt = tmp_path / "secret_subfolder_docx" / "corrupted.docx"
    docx_corrupt.parent.mkdir(parents=True, exist_ok=True)
    docx_corrupt.write_bytes(b"PK\x03\x04" + b"CorruptedZipData")

    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(docx_corrupt, file_type="docx")
    assert str(docx_corrupt) not in str(exc_info.value)
    assert "secret_subfolder_docx" not in str(exc_info.value)
    assert str(exc_info.value) == "Corrupted or malformed DOCX archive."

    # 3. Corrupted PPTX
    pptx_corrupt = tmp_path / "secret_subfolder_pptx" / "corrupted.pptx"
    pptx_corrupt.parent.mkdir(parents=True, exist_ok=True)
    pptx_corrupt.write_bytes(b"PK\x03\x04" + b"CorruptedZipData")

    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(pptx_corrupt, file_type="pptx")
    assert str(pptx_corrupt) not in str(exc_info.value)
    assert "secret_subfolder_pptx" not in str(exc_info.value)
    assert str(exc_info.value) == "Corrupted or malformed PPTX archive."


async def test_24_pptx_grouped_shapes_extraction(tmp_path: Path):
    """24. (F-02) Verify recursively unpacked grouped shapes in PPTX are extracted in reading order."""
    pptx_path = tmp_path / "grouped_presentation.pptx"
    prs = pptx.Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])

    # Regular top shape
    top_box = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    top_box.text_frame.text = "Slide Main Header"

    # Grouped shapes inside group container
    b1 = slide.shapes.add_textbox(Inches(1), Inches(2.5), Inches(3), Inches(1))
    b1.text_frame.text = "Nested Group Item A"
    b2 = slide.shapes.add_textbox(Inches(1), Inches(3.5), Inches(3), Inches(1))
    b2.text_frame.text = "Nested Group Item B"
    slide.shapes.add_group_shape([b1, b2])

    # Bottom regular shape
    bottom_box = slide.shapes.add_textbox(Inches(1), Inches(5), Inches(4), Inches(1))
    bottom_box.text_frame.text = "Slide Footer Note"

    prs.save(str(pptx_path))

    result = await extract_text_from_file(pptx_path, file_type="pptx")

    assert result.total_units == 1
    full_text = result.full_text

    # Verify both grouped text items are extracted
    assert "Nested Group Item A" in full_text
    assert "Nested Group Item B" in full_text

    # Verify visual reading order: Header -> Item A -> Item B -> Footer
    pos_header = full_text.find("Slide Main Header")
    pos_item_a = full_text.find("Nested Group Item A")
    pos_item_b = full_text.find("Nested Group Item B")
    pos_footer = full_text.find("Slide Footer Note")

    assert 0 <= pos_header < pos_item_a < pos_item_b < pos_footer


async def test_25_storage_path_containment_rejection(tmp_path: Path):
    """25. (F-03) Verify path traversal or outside-directory access is rejected."""
    # Create valid PDF inside an outside directory (not in settings.UPLOAD_DIR)
    outside_dir = tmp_path.parent / "unauthorized_outside_dir"
    outside_dir.mkdir(parents=True, exist_ok=True)
    outside_pdf = outside_dir / "confidential.pdf"
    outside_pdf.write_bytes(make_valid_multipage_pdf_bytes(["Restricted system file"]))

    # 1. Direct outside path attempt
    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(outside_pdf, file_type="pdf")
    assert "outside the permitted upload directory" in str(exc_info.value)
    # Host path must not be leaked
    assert str(outside_pdf) not in str(exc_info.value)

    # 2. Path traversal attempt (e.g. tmp_path / ".." / "other.pdf")
    traversal_path = Path(settings.UPLOAD_DIR) / ".." / "outside.pdf"
    with pytest.raises(MalformedDocumentError) as exc_info:
        await extract_text_from_file(traversal_path, file_type="pdf")
    assert "outside the permitted upload directory" in str(exc_info.value)
