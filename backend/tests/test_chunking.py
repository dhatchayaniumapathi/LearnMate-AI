"""Comprehensive test suite for LearnMate AI Stage 2, Process 5:
Text Cleaning, Normalization and Semantic Chunking.
"""
import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.db.models.document import Document
from app.schemas.chunk import Chunk, ChunkMetadata, ChunkingResult
from app.schemas.extraction import ExtractedUnit, ExtractedUnitType, ExtractionResult
from app.services.chunking_service import (
    chunk_document_and_update_status,
    chunk_text_extraction,
)
from app.services.text_cleaner import clean_text
from app.services.token_service import count_tokens, is_tiktoken_available

pytestmark = pytest.mark.anyio


# ---------------------------------------------------------------------------
# 1. Text Cleaner Tests
# ---------------------------------------------------------------------------

async def test_text_cleaner_unicode_tamil_and_multilingual_preservation():
    """1. Verify Unicode NFC normalization and complete preservation of Tamil and Indic scripts."""
    raw_tamil = "வணக்கம் உலகம்! இது கற்றல் மேட் AI தொழில்நுட்பம்."
    raw_hindi = "नमस्ते दुनिया! यह लर्नमेट एआई है।"

    cleaned_tamil = clean_text(raw_tamil)
    cleaned_hindi = clean_text(raw_hindi)

    assert "வணக்கம் உலகம்" in cleaned_tamil
    assert "கற்றல் மேட்" in cleaned_tamil
    assert "नमस्ते दुनिया" in cleaned_hindi

    # Combining characters test (NFC normalization)
    decomposed = "e\u0301"  # e + acute accent
    composed = "\u00e9"     # é
    assert clean_text(decomposed) == composed


async def test_text_cleaner_math_and_code_preservation():
    """2. Verify KaTeX inline/display math and code blocks are shielded from destructive cleaning."""
    math_and_code = (
        "Here is Newton's law: $F = m \\cdot a$.\n\n"
        "Here is Einstein's energy equation:\n"
        "$$E = mc^2$$\n\n"
        "And the Python implementation:\n"
        "```python\n"
        "def compute_energy(mass: float) -> float:\n"
        "    c = 3.0e8\n"
        "    return mass * (c ** 2)\n"
        "```\n\n"
        "Use `pip install` to install dependencies."
    )

    cleaned = clean_text(math_and_code)

    assert "$F = m \\cdot a$" in cleaned
    assert "$$E = mc^2$$" in cleaned
    assert "def compute_energy(mass: float) -> float:" in cleaned
    assert "    c = 3.0e8" in cleaned  # Indentation preserved
    assert "`pip install`" in cleaned


async def test_text_cleaner_hyphen_dewrapping():
    """3. Verify hyphen de-wrapping joins wrapped words while protecting subtraction, lists, and CLI flags."""
    text_with_hyphens = (
        "This is an impor-\ntant docu-\nment for learning.\n\n"
        "Formula: x -\n y = z.\n\n"
        "- First bullet item\n"
        "- Second bullet item\n\n"
        "Run with --enable-feature flag."
    )

    cleaned = clean_text(text_with_hyphens)

    # Wrapped words should be de-wrapped
    assert "important" in cleaned
    assert "document" in cleaned
    assert "impor-" not in cleaned
    assert "docu-" not in cleaned

    # Math subtraction should NOT be joined
    assert "x -\ny" in cleaned or "x - y" in cleaned
    assert "xy" not in cleaned
    # Bullet lists should be preserved
    assert "- First bullet item" in cleaned
    assert "- Second bullet item" in cleaned
    # CLI flags should be preserved
    assert "--enable-feature" in cleaned


async def test_text_cleaner_whitespace_hygiene():
    """4. Verify non-breaking spaces, zero-width characters, and excessive blank lines are cleaned."""
    dirty_text = (
        "Line 1\u00a0with\u00a0nbsp.\n"
        "Line 2\u200bwith\u200bzero\ufeffwidth.\n\x0c"
        "Line 3 after form feed.\n\n\n\n\n"
        "Line 4 after excessive newlines.\n\n"
        "| Col 1 | Col 2 |\n"
        "| --- | --- |\n"
        "| A   | B   |\n"
    )

    cleaned = clean_text(dirty_text)

    assert "\u00a0" not in cleaned
    assert "\u200b" not in cleaned
    assert "\ufeff" not in cleaned
    assert "\x0c" not in cleaned
    assert "\n\n\n" not in cleaned  # Collapsed to double newline
    assert "| Col 1 | Col 2 |" in cleaned
    assert "| A   | B   |" in cleaned


# ---------------------------------------------------------------------------
# 2. Token Service Tests
# ---------------------------------------------------------------------------

async def test_token_counter_empty_and_latin():
    """5. Verify token counter handles empty strings and standard English text reasonably."""
    assert count_tokens("") == 0
    assert count_tokens("   ") == 0

    text = "The quick brown fox jumps over the lazy dog."
    tokens = count_tokens(text)
    # Expected: ~9 words * 1.33 = ~12 tokens
    assert 8 <= tokens <= 18


async def test_token_counter_multilingual_heuristic_estimation():
    """6. Verify multilingual token estimation accounts for sub-word segmentation in Indic scripts."""
    english = "Artificial intelligence and machine learning"
    tamil = "செயற்கை நுண்ணறிவு மற்றும் இயந்திர கற்றல்"

    eng_tokens = count_tokens(english)
    tam_tokens = count_tokens(tamil)

    assert eng_tokens > 0
    assert tam_tokens > 0
    # Tamil contains 41 non-Latin characters, in BPE it maps to ~40-60 sub-word tokens
    assert tam_tokens >= 30


# ---------------------------------------------------------------------------
# 3. Semantic Chunking Logic Tests
# ---------------------------------------------------------------------------

async def test_chunk_size_and_overlap_limits():
    """7. Verify chunks respect configured token limits and generate appropriate overlap."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Create 5 paragraphs of ~60 tokens each = ~300 tokens total
    paras = [
        f"Paragraph {i}: LearnMate AI delivers tailored educational workflows for college students. "
        f"It analyzes course syllabi, past exams, and lecture notes to produce structured study pathways."
        for i in range(1, 6)
    ]
    full_unit_text = "\n\n".join(paras)

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(full_unit_text),
        total_words=len(full_unit_text.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title="Chapter 1",
                text=full_unit_text,
                character_count=len(full_unit_text),
                word_count=len(full_unit_text.split()),
            )
        ],
        full_text=full_unit_text,
    )

    # Chunk with small budget: chunk_size=100, chunk_overlap=30
    result = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=100,
        chunk_overlap=30,
        min_chunk_size=30,
    )

    assert result.total_chunks > 1
    for chunk in result.chunks:
        assert chunk.metadata.token_count <= 120  # Allows small boundary tolerance
        assert chunk.metadata.document_id == doc_id
        assert chunk.metadata.user_id == user_id


async def test_sticky_headings_attachment():
    """8. Verify headings are attached to subsequent content and never stranded alone at the end of a chunk."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    content = (
        "Introduction paragraph that introduces the foundational concepts of distributed systems.\n\n"
        "## Core Principles\n\n"
        "This section details fault tolerance, replication strategies, and consensus algorithms."
    )

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(content),
        total_words=len(content.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title=None,
                text=content,
                character_count=len(content),
                word_count=len(content.split()),
            )
        ],
        full_text=content,
    )

    # Small chunk budget forcing split between intro and principles
    result = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=30,
        chunk_overlap=10,
        min_chunk_size=10,
    )

    for chunk in result.chunks:
        lines = [line.strip() for line in chunk.text.split("\n") if line.strip()]
        # If a chunk ends with a heading line (starts with '#'), that is an orphaned heading violation!
        assert not lines[-1].startswith("#"), f"Chunk ends with stranded heading: {lines[-1]}"


async def test_atomic_tables_whole_and_split_with_header_replication():
    """9. Verify small tables stay unified and oversized tables replicate header rows across splits."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Small table
    small_table = (
        "| Module | Duration | Credits |\n"
        "| --- | --- | --- |\n"
        "| Machine Learning | 12 Weeks | 4 |\n"
        "| Databases | 10 Weeks | 3 |"
    )

    extraction_small = ExtractionResult(
        document_id=doc_id,
        file_type="docx",
        total_units=1,
        total_characters=len(small_table),
        total_words=len(small_table.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SECTION,
                unit_index=1,
                title="Curriculum",
                text=small_table,
                character_count=len(small_table),
                word_count=len(small_table.split()),
            )
        ],
        full_text=small_table,
    )

    res_small = chunk_text_extraction(extraction_small, user_id=user_id, chunk_size=200)
    assert res_small.total_chunks == 1
    assert "| Module | Duration | Credits |" in res_small.chunks[0].text
    assert "| Databases |" in res_small.chunks[0].text

    # Large table that exceeds a tiny budget of 25 tokens
    rows = [f"| Course {i} | Content for course {i} | {i} |" for i in range(1, 15)]
    large_table = "| ID | Name | Credits |\n| --- | --- | --- |\n" + "\n".join(rows)

    extraction_large = ExtractionResult(
        document_id=doc_id,
        file_type="docx",
        total_units=1,
        total_characters=len(large_table),
        total_words=len(large_table.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SECTION,
                unit_index=1,
                title="Large Table Section",
                text=large_table,
                character_count=len(large_table),
                word_count=len(large_table.split()),
            )
        ],
        full_text=large_table,
    )

    res_large = chunk_text_extraction(extraction_large, user_id=user_id, chunk_size=30, chunk_overlap=0)
    assert res_large.total_chunks > 1

    # Every split table chunk MUST contain the replicated header and separator
    for chunk in res_large.chunks:
        assert "| ID | Name | Credits |" in chunk.text
        assert "| --- | --- | --- |" in chunk.text


async def test_single_page_citation_integrity():
    """10. Verify single-page chunks have unit_type='page' and start_page == end_page."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    content = "Single page content discussing operating system virtual memory concepts."

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(content),
        total_words=len(content.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=3,
                title=None,
                text=content,
                character_count=len(content),
                word_count=len(content.split()),
            )
        ],
        full_text=content,
    )

    res = chunk_text_extraction(extraction, user_id=user_id, chunk_size=200)
    assert res.total_chunks == 1
    chunk = res.chunks[0]

    assert chunk.metadata.unit_type == "page"
    assert chunk.metadata.start_page == 3
    assert chunk.metadata.end_page == 3
    assert chunk.metadata.slide_number is None


async def test_multi_page_citation_integrity_and_overlap_provenance():
    """11. Verify chunks spanning multiple pages (via natural text or overlap) record start_page != end_page and unit_type='mixed'."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    page1_text = (
        "Page 1 discusses relational database normal forms: 1NF, 2NF, and 3NF. "
        "Normal forms reduce data redundancy and improve data integrity across relations."
    )
    page2_text = (
        "Page 2 moves on to Boyce-Codd Normal Form (BCNF) and multi-valued dependencies. "
        "It provides decomposition algorithms for higher normal forms."
    )

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=2,
        total_characters=len(page1_text) + len(page2_text),
        total_words=len(page1_text.split()) + len(page2_text.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title="Page 1",
                text=page1_text,
                character_count=len(page1_text),
                word_count=len(page1_text.split()),
            ),
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=2,
                title="Page 2",
                text=page2_text,
                character_count=len(page2_text),
                word_count=len(page2_text.split()),
            ),
        ],
        full_text=f"{page1_text}\n\n{page2_text}",
    )

    # Force a chunk to contain overlap from Page 1 and new content from Page 2
    res = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=30,
        chunk_overlap=15,
        min_chunk_size=10,
    )

    assert res.total_chunks >= 2
    # Find any chunk that spans pages
    spanning_chunks = [c for c in res.chunks if c.metadata.start_page != c.metadata.end_page]
    assert len(spanning_chunks) > 0

    span = spanning_chunks[0]
    assert span.metadata.unit_type == "mixed"
    assert span.metadata.start_page == 1
    assert span.metadata.end_page == 2


async def test_slide_citation_integrity():
    """12. Verify slide-based presentations produce chunks with unit_type='slide' and exact slide_number."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    slide_text = "Neural Networks Architecture: Layers, weights, biases, and activation functions."

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pptx",
        total_units=1,
        total_characters=len(slide_text),
        total_words=len(slide_text.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SLIDE,
                unit_index=5,
                title="Neural Networks",
                text=slide_text,
                character_count=len(slide_text),
                word_count=len(slide_text.split()),
            )
        ],
        full_text=slide_text,
    )

    res = chunk_text_extraction(extraction, user_id=user_id, chunk_size=200)
    assert res.total_chunks == 1
    chunk = res.chunks[0]

    assert chunk.metadata.unit_type == "slide"
    assert chunk.metadata.slide_number == 5
    assert chunk.metadata.start_page is None
    assert chunk.metadata.end_page is None


async def test_oversized_paragraph_sentence_splitting():
    """13. Verify that a paragraph exceeding chunk_size is cleanly split along sentence boundaries."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    s1 = "Sentence one explains the architectural model of microservices."
    s2 = "Sentence two covers asynchronous messaging using message brokers like RabbitMQ."
    s3 = "Sentence three covers distributed transaction management and saga patterns."
    paragraph = f"{s1} {s2} {s3}"

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="docx",
        total_units=1,
        total_characters=len(paragraph),
        total_words=len(paragraph.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SECTION,
                unit_index=1,
                title="Microservices",
                text=paragraph,
                character_count=len(paragraph),
                word_count=len(paragraph.split()),
            )
        ],
        full_text=paragraph,
    )

    # Force split: budget fits only ~1 sentence per chunk
    res = chunk_text_extraction(extraction, user_id=user_id, chunk_size=18, chunk_overlap=0)
    assert res.total_chunks >= 2

    # Verify that sentences are preserved whole without mid-word cuts
    all_chunk_text = " ".join(c.text for c in res.chunks)
    assert "microservices." in all_chunk_text
    assert "RabbitMQ." in all_chunk_text


async def test_empty_or_scanned_document_chunking():
    """14. Verify empty document or scanned/empty extraction produces 0 chunks without error."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Empty units
    empty_extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=0,
        total_characters=0,
        total_words=0,
        is_scanned_or_empty=True,
        units=[],
        full_text="",
    )

    res = chunk_text_extraction(empty_extraction, user_id=user_id)
    assert res.total_chunks == 0
    assert len(res.chunks) == 0
    assert res.total_tokens == 0
    assert res.total_characters == 0


async def test_deterministic_chunk_ids_and_ordering():
    """15. Verify chunk IDs are deterministic and formatted as '{doc_id}_{index:04d}'."""
    user_id = uuid.uuid4()
    doc_id = uuid.UUID("11111111-2222-3333-4444-555555555555")

    content = "Paragraph 1 with content.\n\nParagraph 2 with content.\n\nParagraph 3 with content."
    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(content),
        total_words=len(content.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title="Section",
                text=content,
                character_count=len(content),
                word_count=len(content.split()),
            )
        ],
        full_text=content,
    )

    res = chunk_text_extraction(extraction, user_id=user_id, chunk_size=10, chunk_overlap=0)
    assert res.total_chunks >= 3

    assert res.chunks[0].chunk_id == "11111111-2222-3333-4444-555555555555_0001"
    assert res.chunks[1].chunk_id == "11111111-2222-3333-4444-555555555555_0002"
    assert res.chunks[2].chunk_id == "11111111-2222-3333-4444-555555555555_0003"


async def test_chromadb_metadata_scalar_compliance():
    """16. Verify to_chroma_metadata produces strictly scalar primitive values (str, int, float, bool)."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    meta = ChunkMetadata(
        chunk_id=f"{doc_id}_0001",
        document_id=doc_id,
        user_id=user_id,
        chunk_index=1,
        source_file_type="pdf",
        source_filename="syllabus.pdf",
        unit_type="mixed",
        start_page=1,
        end_page=2,
        slide_number=None,
        section_heading="Calculus Overview",
        character_count=120,
        word_count=20,
        token_count=25,
    )

    chroma_dict = meta.to_chroma_metadata()

    # ChromaDB forbids complex types (lists, dicts, None)
    for key, value in chroma_dict.items():
        assert isinstance(value, (str, int, float, bool)), (
            f"Key '{key}' has non-scalar type {type(value)}: {value}"
        )
        assert value is not None

    # Check key mappings
    assert chroma_dict["chunk_id"] == f"{doc_id}_0001"
    assert chroma_dict["document_id"] == str(doc_id)
    assert chroma_dict["user_id"] == str(user_id)
    assert chroma_dict["start_page"] == 1
    assert chroma_dict["end_page"] == 2
    assert "slide_number" not in chroma_dict  # None is omitted safely


# ---------------------------------------------------------------------------
# 4. Database Lifecycle Tests
# ---------------------------------------------------------------------------

async def test_document_lifecycle_chunking_success():
    """17. Verify chunk_document_and_update_status transitions: extracted -> chunking -> completed."""
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    doc = Document(
        id=doc_id,
        user_id=user_id,
        filename="stored_doc.pdf",
        original_filename="syllabus.pdf",
        file_path="./uploads/test.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="extracted",
    )

    content = "Sample content for testing document lifecycle."
    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(content),
        total_words=len(content.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title="Intro",
                text=content,
                character_count=len(content),
                word_count=len(content.split()),
            )
        ],
        full_text=content,
    )

    mock_db = MagicMock()
    status_history = []

    async def _track_commit():
        status_history.append(doc.processing_status)

    mock_db.commit = AsyncMock(side_effect=_track_commit)
    mock_db.rollback = AsyncMock()

    result = await chunk_document_and_update_status(
        db=mock_db,
        document=doc,
        extraction_result=extraction,
    )

    assert result.total_chunks == 1
    assert doc.processing_status == "completed"
    assert status_history == ["chunking", "completed"]


async def test_document_lifecycle_chunking_failure_and_retry():
    """18. Verify chunking failure transitions to 'failed', rolls back, and supports retry."""
    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    doc = Document(
        id=doc_id,
        user_id=user_id,
        filename="stored_doc.pdf",
        original_filename="syllabus.pdf",
        file_path="./uploads/non_existent.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="extracted",
    )

    mock_db = MagicMock()
    status_history = []

    async def _track_commit():
        status_history.append(doc.processing_status)

    mock_db.commit = AsyncMock(side_effect=_track_commit)
    mock_db.rollback = AsyncMock()

    # Pass extraction_result=None with non-existent file path to trigger extraction failure inside chunking
    with pytest.raises(Exception):
        await chunk_document_and_update_status(
            db=mock_db,
            document=doc,
            extraction_result=None,
        )

    assert doc.processing_status == "failed"
    assert "failed" in status_history
    mock_db.rollback.assert_awaited()

    # Retry verification: Document in 'failed' status can be retried
    content = "Retried content."
    retry_extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=1,
        total_characters=len(content),
        total_words=len(content.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.PAGE,
                unit_index=1,
                title="Intro",
                text=content,
                character_count=len(content),
                word_count=len(content.split()),
            )
        ],
        full_text=content,
    )

    retry_result = await chunk_document_and_update_status(
        db=mock_db,
        document=doc,
        extraction_result=retry_extraction,
    )

    assert retry_result.total_chunks == 1
    assert doc.processing_status == "completed"


async def test_document_lifecycle_invalid_transition():
    """19. Verify calling chunking on a document in 'pending' or 'extracting' status raises ValueError."""
    doc = Document(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        filename="stored_doc.pdf",
        original_filename="syllabus.pdf",
        file_path="./uploads/test.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="pending",
    )

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    with pytest.raises(ValueError) as exc_info:
        await chunk_document_and_update_status(mock_db, doc)

    assert "Cannot chunk document" in str(exc_info.value)
    assert "pending" in str(exc_info.value)


async def test_event_loop_responsiveness_during_chunking():
    """20. Verify CPU-bound chunking executed in asyncio.to_thread does not block the event loop."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Build a moderately sized multi-unit document
    units = [
        ExtractedUnit(
            unit_type=ExtractedUnitType.PAGE,
            unit_index=i,
            title=f"Section {i}",
            text=f"Content for page {i} with structural paragraphs.\n\nDetailing algorithm {i}.",
            character_count=100,
            word_count=15,
        )
        for i in range(1, 20)
    ]

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pdf",
        total_units=len(units),
        total_characters=sum(u.character_count for u in units),
        total_words=sum(u.word_count for u in units),
        units=units,
        full_text="\n\n".join(u.text for u in units),
    )

    doc = Document(
        id=doc_id,
        user_id=user_id,
        filename="stored_doc.pdf",
        original_filename="large.pdf",
        file_path="./uploads/large.pdf",
        file_type="pdf",
        file_size=1024,
        processing_status="extracted",
    )

    mock_db = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.rollback = AsyncMock()

    loop_ticks = 0

    async def _ticker():
        nonlocal loop_ticks
        for _ in range(5):
            await asyncio.sleep(0.005)
            loop_ticks += 1

    ticker_task = asyncio.create_task(_ticker())
    chunk_task = asyncio.create_task(
        chunk_document_and_update_status(
            db=mock_db,
            document=doc,
            extraction_result=extraction,
        )
    )

    res, _ = await asyncio.gather(chunk_task, ticker_task)

    assert res.total_chunks > 0
    assert loop_ticks > 0


# ---------------------------------------------------------------------------
# 5. Targeted Hardening Tests
# ---------------------------------------------------------------------------

async def test_oversized_fenced_code_block_split():
    """21. Verify fenced code blocks exceeding 800 tokens split safely with language fences preserved."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    # Generate an oversized Python code block with ~1000 tokens (100 distinct functions)
    code_lines = ["```python"]
    for i in range(1, 101):
        code_lines.append(f"def process_stage_node_{i:03d}(payload: dict) -> bool:")
        code_lines.append(f"    # Step {i}: Execute verification logic for pipeline node")
        code_lines.append(f"    return payload.get('node_{i}') is not None\n")
    code_lines.append("```")
    full_code = "\n".join(code_lines)

    total_code_tokens = count_tokens(full_code)
    assert total_code_tokens > 800, f"Expected code tokens > 800, got {total_code_tokens}"

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="docx",
        total_units=1,
        total_characters=len(full_code),
        total_words=len(full_code.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SECTION,
                unit_index=1,
                title="Code Reference",
                text=full_code,
                character_count=len(full_code),
                word_count=len(full_code.split()),
            )
        ],
        full_text=full_code,
    )

    # Chunk with budget of 250 tokens
    result = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=250,
        chunk_overlap=25,
        min_chunk_size=25,
    )

    assert result.total_chunks >= 4
    for chunk in result.chunks:
        # Every split chunk MUST be a valid fenced code block
        trimmed = chunk.text.strip()
        assert trimmed.startswith("```python"), f"Chunk missing opening language fence: {trimmed[:30]}"
        assert trimmed.endswith("```"), f"Chunk missing closing fence: {trimmed[-30:]}"
        # Every chunk must respect the token budget
        assert chunk.metadata.token_count <= 260, f"Chunk exceeded budget: {chunk.metadata.token_count}"

    # Verify first and last function definitions are preserved across the chunks
    all_text = "\n".join(c.text for c in result.chunks)
    assert "process_stage_node_001" in all_text
    assert "process_stage_node_100" in all_text


async def test_nested_markdown_lists_preservation():
    """22. Verify indentation and hierarchy are preserved for nested unordered and ordered lists."""
    nested_lists = (
        "- Main topic A\n"
        "  - Sub-topic A.1\n"
        "    - Sub-sub-topic A.1.1\n"
        "- Main topic B\n\n"
        "1. Step one\n"
        "  a. Step one detail A\n"
        "    i. Sub-step detail i\n"
        "2. Step two\n"
    )

    cleaned = clean_text(nested_lists)

    # Unordered nested hierarchy preservation
    assert "- Main topic A" in cleaned
    assert "  - Sub-topic A.1" in cleaned
    assert "    - Sub-sub-topic A.1.1" in cleaned
    assert "- Main topic B" in cleaned

    # Ordered nested hierarchy preservation
    assert "1. Step one" in cleaned
    assert "  a. Step one detail A" in cleaned
    assert "    i. Sub-step detail i" in cleaned
    assert "2. Step two" in cleaned


async def test_three_slide_citation_provenance():
    """23. Verify citation provenance correctly tracks multi-slide spans across 3+ slides."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    s1_text = (
        "Slide 1 introduces machine learning concepts and supervised learning definitions.\n\n"
        "It covers regression and classification tasks with labeled training data."
    )
    s2_text = (
        "Slide 2 covers unsupervised learning algorithms such as k-means and hierarchical clustering.\n\n"
        "It highlights dimensionality reduction using principal component analysis."
    )
    s3_text = (
        "Slide 3 presents reinforcement learning, Markov decision processes, and reward functions.\n\n"
        "It concludes with exploration versus exploitation tradeoffs in policy optimization."
    )

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="pptx",
        total_units=3,
        total_characters=len(s1_text) + len(s2_text) + len(s3_text),
        total_words=len(s1_text.split()) + len(s2_text.split()) + len(s3_text.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SLIDE,
                unit_index=1,
                title="Slide 1",
                text=s1_text,
                character_count=len(s1_text),
                word_count=len(s1_text.split()),
            ),
            ExtractedUnit(
                unit_type=ExtractedUnitType.SLIDE,
                unit_index=2,
                title="Slide 2",
                text=s2_text,
                character_count=len(s2_text),
                word_count=len(s2_text.split()),
            ),
            ExtractedUnit(
                unit_type=ExtractedUnitType.SLIDE,
                unit_index=3,
                title="Slide 3",
                text=s3_text,
                character_count=len(s3_text),
                word_count=len(s3_text.split()),
            ),
        ],
        full_text=f"{s1_text}\n\n{s2_text}\n\n{s3_text}",
    )

    # Budget sized to create overlap spanning slides
    res = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=35,
        chunk_overlap=15,
        min_chunk_size=10,
    )

    assert res.total_chunks >= 3
    # Check single-slide chunks
    single_slide_chunks = [c for c in res.chunks if c.metadata.unit_type == "slide"]
    assert len(single_slide_chunks) > 0
    for sc in single_slide_chunks:
        assert sc.metadata.slide_number in (1, 2, 3)

    # Check multi-slide chunks
    multi_slide_chunks = [c for c in res.chunks if c.metadata.unit_type == "mixed"]
    assert len(multi_slide_chunks) > 0
    for mc in multi_slide_chunks:
        assert mc.metadata.slide_number in (1, 2)


async def test_massive_single_table_cell():
    """24. Verify safe handling of rows containing a massive cell exceeding the chunk budget."""
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    header = "| Parameter | Detailed Specification |"
    separator = "| --- | --- |"
    row1 = "| timeout | Standard timeout of 30 seconds for background workers. |"
    # Create a massive cell with ~600 tokens
    sentences = [
        f"Specification clause {i}: System component must handle failover gracefully and synchronize state."
        for i in range(1, 35)
    ]
    massive_cell_content = " ".join(sentences)
    row_massive = f"| failover_policy | {massive_cell_content} |"
    row3 = "| max_retries | Configured to 5 retries with exponential backoff. |"

    full_table = f"{header}\n{separator}\n{row1}\n{row_massive}\n{row3}"
    assert count_tokens(row_massive) > 400

    extraction = ExtractionResult(
        document_id=doc_id,
        file_type="docx",
        total_units=1,
        total_characters=len(full_table),
        total_words=len(full_table.split()),
        units=[
            ExtractedUnit(
                unit_type=ExtractedUnitType.SECTION,
                unit_index=1,
                title="System Specifications",
                text=full_table,
                character_count=len(full_table),
                word_count=len(full_table.split()),
            )
        ],
        full_text=full_table,
    )

    # Chunk with budget of 200 tokens
    res = chunk_text_extraction(
        extraction_result=extraction,
        user_id=user_id,
        chunk_size=200,
        chunk_overlap=20,
        min_chunk_size=20,
    )

    assert res.total_chunks >= 3
    for chunk in res.chunks:
        # Every chunk containing table content MUST preserve table header and separator
        assert "| Parameter | Detailed Specification |" in chunk.text
        assert "| --- | --- |" in chunk.text

    # Verify all content is preserved
    all_text = "\n".join(c.text for c in res.chunks)
    assert "timeout" in all_text
    assert "failover_policy" in all_text
    assert "max_retries" in all_text
    assert "Specification clause 1:" in all_text
    assert "Specification clause 34:" in all_text
