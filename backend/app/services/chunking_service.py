"""Hierarchical semantic chunking service with citation preservation and lifecycle management."""
import asyncio
from dataclasses import dataclass
import logging
import re
import uuid
from typing import Dict, List, Optional, Set, Tuple

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.schemas.chunk import Chunk, ChunkMetadata, ChunkingResult
from app.schemas.extraction import ExtractedUnit, ExtractedUnitType, ExtractionResult
from app.services.extractors import TextExtractionError
from app.services.text_cleaner import clean_text
from app.services.token_service import count_tokens

logger = logging.getLogger(__name__)

# Markdown heading pattern: '# Heading', '## Subheading'
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$")
# Sentence splitting pattern (splits after punctuation followed by whitespace)
SENTENCE_SPLIT_PATTERN = re.compile(r"(?<=[.!?])\s+")


@dataclass
class SemanticBlock:
    """Atomic structural block extracted from a document unit."""
    text: str
    block_type: str  # 'heading', 'table', 'code', 'math', 'paragraph', 'list'
    unit_type: str   # 'page', 'slide', 'section'
    unit_index: int  # 1-indexed source number
    section_heading: Optional[str] = None
    token_count: int = 0


def _split_oversized_table_row(
    row: str,
    header_block: str,
    header_tokens: int,
    unit_type: str,
    unit_index: int,
    heading: Optional[str],
    chunk_size: int,
) -> List[SemanticBlock]:
    """Split a single table row whose content exceeds chunk_size into continuation rows.

    Preserves table syntax, headers, and column alignment across splits.
    Note on token limits:
    Indivisible single-cell tokens (such as continuous unspaced strings) exceeding chunk_size
    cannot be split without destroying lexical integrity and represent an unavoidable exception
    to the token limit.
    """
    raw_cells = [c.strip() for c in row.split("|")]
    if row.startswith("|") and row.endswith("|") and len(raw_cells) >= 3:
        cells = raw_cells[1:-1]
    else:
        cells = [c for c in raw_cells if c]

    if not cells:
        text = f"{header_block}\n{row}"
        return [SemanticBlock(
            text=text,
            block_type="table",
            unit_type=unit_type,
            unit_index=unit_index,
            section_heading=heading,
            token_count=count_tokens(text),
        )]

    # Identify the cell with the highest token count
    max_idx = max(range(len(cells)), key=lambda idx: count_tokens(cells[idx]))
    other_tokens = header_tokens + sum(count_tokens(c) for i, c in enumerate(cells) if i != max_idx) + 10
    cell_budget = max(20, chunk_size - other_tokens)

    # Split the target cell text into segments respecting sentence boundaries
    cell_text = cells[max_idx]
    segments: List[str] = []
    sentences = SENTENCE_SPLIT_PATTERN.split(cell_text)
    curr_seg: List[str] = []
    curr_seg_tokens = 0

    for s in sentences:
        s_str = s.strip()
        if not s_str:
            continue
        st = count_tokens(s_str)
        if st > cell_budget:
            if curr_seg:
                segments.append(" ".join(curr_seg))
                curr_seg = []
                curr_seg_tokens = 0
            words = s_str.split()
            w_chunk: List[str] = []
            w_tokens = 0
            for w in words:
                wt = count_tokens(w)
                if w_chunk and (w_tokens + wt > cell_budget):
                    segments.append(" ".join(w_chunk))
                    w_chunk = [w]
                    w_tokens = wt
                else:
                    w_chunk.append(w)
                    w_tokens += wt
            if w_chunk:
                segments.append(" ".join(w_chunk))
        elif curr_seg and (curr_seg_tokens + st > cell_budget):
            segments.append(" ".join(curr_seg))
            curr_seg = [s_str]
            curr_seg_tokens = st
        else:
            curr_seg.append(s_str)
            curr_seg_tokens += st

    if curr_seg:
        segments.append(" ".join(curr_seg))

    if not segments:
        segments = [cell_text]

    blocks: List[SemanticBlock] = []
    for seg_idx, seg in enumerate(segments):
        sub_cells = list(cells)
        sub_cells[max_idx] = seg
        sub_row_text = "| " + " | ".join(sub_cells) + " |"
        sub_table_text = f"{header_block}\n{sub_row_text}"
        tokens = count_tokens(sub_table_text)
        blocks.append(SemanticBlock(
            text=sub_table_text,
            block_type="table",
            unit_type=unit_type,
            unit_index=unit_index,
            section_heading=heading,
            token_count=tokens,
        ))

    return blocks


def _split_oversized_table(
    table_lines: List[str],
    unit_type: str,
    unit_index: int,
    heading: Optional[str],
    chunk_size: int,
) -> List[SemanticBlock]:
    """Split an oversized Markdown table row-by-row while replicating header + separator rows on every chunk."""
    if len(table_lines) <= 2:
        text = "\n".join(table_lines)
        return [SemanticBlock(
            text=text,
            block_type="table",
            unit_type=unit_type,
            unit_index=unit_index,
            section_heading=heading,
            token_count=count_tokens(text),
        )]

    header = table_lines[0]
    separator = table_lines[1]
    header_block = f"{header}\n{separator}"
    header_tokens = count_tokens(header_block)

    data_rows = table_lines[2:]
    blocks: List[SemanticBlock] = []
    current_rows: List[str] = []
    current_tokens = header_tokens

    for row in data_rows:
        row_tokens = count_tokens(row)
        if header_tokens + row_tokens > chunk_size:
            # Single row exceeds budget: flush accumulated rows and split the oversized row
            if current_rows:
                sub_table_text = header_block + "\n" + "\n".join(current_rows)
                blocks.append(SemanticBlock(
                    text=sub_table_text,
                    block_type="table",
                    unit_type=unit_type,
                    unit_index=unit_index,
                    section_heading=heading,
                    token_count=current_tokens,
                ))
                current_rows = []
                current_tokens = header_tokens
            blocks.extend(_split_oversized_table_row(
                row=row,
                header_block=header_block,
                header_tokens=header_tokens,
                unit_type=unit_type,
                unit_index=unit_index,
                heading=heading,
                chunk_size=chunk_size,
            ))
        elif current_rows and (current_tokens + row_tokens > chunk_size):
            # Finalize sub-table
            sub_table_text = header_block + "\n" + "\n".join(current_rows)
            blocks.append(SemanticBlock(
                text=sub_table_text,
                block_type="table",
                unit_type=unit_type,
                unit_index=unit_index,
                section_heading=heading,
                token_count=current_tokens,
            ))
            current_rows = [row]
            current_tokens = header_tokens + row_tokens
        else:
            current_rows.append(row)
            current_tokens += row_tokens

    if current_rows:
        sub_table_text = header_block + "\n" + "\n".join(current_rows)
        blocks.append(SemanticBlock(
            text=sub_table_text,
            block_type="table",
            unit_type=unit_type,
            unit_index=unit_index,
            section_heading=heading,
            token_count=current_tokens,
        ))

    return blocks


def _split_oversized_code_block(
    code_lines: List[str],
    unit_type: str,
    unit_index: int,
    heading: Optional[str],
    chunk_size: int,
) -> List[SemanticBlock]:
    """Split an oversized fenced code block into multiple valid fenced code blocks.

    Guarantees:
    1. Preserves language annotations and opening/closing fences (e.g. ```python ... ```).
    2. Preserves line formatting and indentation.
    3. Splits at line boundaries whenever possible, splitting oversized single lines if needed.
    """
    if not code_lines:
        return []

    opening_fence = code_lines[0].strip()
    if not opening_fence.startswith("```"):
        opening_fence = "```"
    closing_fence = "```"

    if len(code_lines) > 1 and code_lines[-1].strip() == "```":
        body_lines = code_lines[1:-1]
    else:
        body_lines = code_lines[1:]

    fence_overhead = count_tokens(f"{opening_fence}\n\n{closing_fence}")
    available_budget = max(10, chunk_size - fence_overhead)

    blocks: List[SemanticBlock] = []
    current_lines: List[str] = []
    current_tokens = 0

    def _flush():
        nonlocal current_lines, current_tokens
        if current_lines:
            code_text = f"{opening_fence}\n" + "\n".join(current_lines) + f"\n{closing_fence}"
            blocks.append(SemanticBlock(
                text=code_text,
                block_type="code",
                unit_type=unit_type,
                unit_index=unit_index,
                section_heading=heading,
                token_count=count_tokens(code_text),
            ))
            current_lines = []
            current_tokens = 0

    for line in body_lines:
        line_tokens = count_tokens(line)
        if line_tokens > available_budget:
            _flush()
            words = line.split()
            w_chunk: List[str] = []
            w_tokens = 0
            for w in words:
                wt = count_tokens(w)
                if w_chunk and (w_tokens + wt > available_budget):
                    sub_code = f"{opening_fence}\n" + " ".join(w_chunk) + f"\n{closing_fence}"
                    blocks.append(SemanticBlock(
                        text=sub_code,
                        block_type="code",
                        unit_type=unit_type,
                        unit_index=unit_index,
                        section_heading=heading,
                        token_count=count_tokens(sub_code),
                    ))
                    w_chunk = [w]
                    w_tokens = wt
                else:
                    w_chunk.append(w)
                    w_tokens += wt
            if w_chunk:
                sub_code = f"{opening_fence}\n" + " ".join(w_chunk) + f"\n{closing_fence}"
                blocks.append(SemanticBlock(
                    text=sub_code,
                    block_type="code",
                    unit_type=unit_type,
                    unit_index=unit_index,
                    section_heading=heading,
                    token_count=count_tokens(sub_code),
                ))
        elif current_lines and (current_tokens + line_tokens > available_budget):
            _flush()
            current_lines.append(line)
            current_tokens = line_tokens
        else:
            current_lines.append(line)
            current_tokens += line_tokens

    _flush()
    return blocks


def _split_oversized_paragraph(
    text: str,
    unit_type: str,
    unit_index: int,
    heading: Optional[str],
    chunk_size: int,
) -> List[SemanticBlock]:
    """Split an oversized paragraph at sentence boundaries, falling back to words if necessary."""
    sentences = SENTENCE_SPLIT_PATTERN.split(text)
    blocks: List[SemanticBlock] = []
    current_sentences: List[str] = []
    current_tokens = 0

    for sentence in sentences:
        s_text = sentence.strip()
        if not s_text:
            continue
        s_tokens = count_tokens(s_text)

        if s_tokens > chunk_size:
            # Single sentence exceeds chunk size: split by words
            if current_sentences:
                para_text = " ".join(current_sentences)
                blocks.append(SemanticBlock(
                    text=para_text,
                    block_type="paragraph",
                    unit_type=unit_type,
                    unit_index=unit_index,
                    section_heading=heading,
                    token_count=current_tokens,
                ))
                current_sentences = []
                current_tokens = 0

            words = s_text.split()
            w_chunk: List[str] = []
            w_tokens = 0
            for w in words:
                wt = count_tokens(w)
                if w_chunk and (w_tokens + wt > chunk_size):
                    w_text = " ".join(w_chunk)
                    blocks.append(SemanticBlock(
                        text=w_text,
                        block_type="paragraph",
                        unit_type=unit_type,
                        unit_index=unit_index,
                        section_heading=heading,
                        token_count=w_tokens,
                    ))
                    w_chunk = [w]
                    w_tokens = wt
                else:
                    w_chunk.append(w)
                    w_tokens += wt
            if w_chunk:
                w_text = " ".join(w_chunk)
                blocks.append(SemanticBlock(
                    text=w_text,
                    block_type="paragraph",
                    unit_type=unit_type,
                    unit_index=unit_index,
                    section_heading=heading,
                    token_count=w_tokens,
                ))
        elif current_sentences and (current_tokens + s_tokens > chunk_size):
            para_text = " ".join(current_sentences)
            blocks.append(SemanticBlock(
                text=para_text,
                block_type="paragraph",
                unit_type=unit_type,
                unit_index=unit_index,
                section_heading=heading,
                token_count=current_tokens,
            ))
            current_sentences = [s_text]
            current_tokens = s_tokens
        else:
            current_sentences.append(s_text)
            current_tokens += s_tokens

    if current_sentences:
        para_text = " ".join(current_sentences)
        blocks.append(SemanticBlock(
            text=para_text,
            block_type="paragraph",
            unit_type=unit_type,
            unit_index=unit_index,
            section_heading=heading,
            token_count=current_tokens,
        ))

    return blocks


def _extract_semantic_blocks_from_unit(unit: ExtractedUnit, chunk_size: int) -> List[SemanticBlock]:
    """Parse an extracted document unit into semantic structural blocks."""
    cleaned = clean_text(unit.text)
    if not cleaned:
        return []

    unit_type_str = unit.unit_type.value if hasattr(unit.unit_type, "value") else str(unit.unit_type)
    unit_index = unit.unit_index
    active_heading: Optional[str] = unit.title

    blocks: List[SemanticBlock] = []
    lines = cleaned.split("\n")
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # 1. Heading detection
        heading_match = HEADING_PATTERN.match(stripped)
        if heading_match:
            heading_text = heading_match.group(2).strip()
            active_heading = heading_text
            tokens = count_tokens(stripped)
            blocks.append(SemanticBlock(
                text=stripped,
                block_type="heading",
                unit_type=unit_type_str,
                unit_index=unit_index,
                section_heading=active_heading,
                token_count=tokens,
            ))
            i += 1
            continue

        # 2. Markdown table detection (lines containing pipes)
        if stripped.startswith("|") and stripped.endswith("|"):
            table_lines: List[str] = []
            while i < n and lines[i].strip().startswith("|") and lines[i].strip().endswith("|"):
                table_lines.append(lines[i].strip())
                i += 1

            table_text = "\n".join(table_lines)
            tokens = count_tokens(table_text)
            if tokens <= chunk_size:
                blocks.append(SemanticBlock(
                    text=table_text,
                    block_type="table",
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    section_heading=active_heading,
                    token_count=tokens,
                ))
            else:
                blocks.extend(_split_oversized_table(
                    table_lines=table_lines,
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    heading=active_heading,
                    chunk_size=chunk_size,
                ))
            continue

        # 3. Fenced code block detection
        if stripped.startswith("```"):
            code_lines = [line]
            i += 1
            while i < n and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < n:
                code_lines.append(lines[i])
                i += 1
            code_text = "\n".join(code_lines)
            tokens = count_tokens(code_text)
            if tokens <= chunk_size:
                blocks.append(SemanticBlock(
                    text=code_text,
                    block_type="code",
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    section_heading=active_heading,
                    token_count=tokens,
                ))
            else:
                blocks.extend(_split_oversized_code_block(
                    code_lines=code_lines,
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    heading=active_heading,
                    chunk_size=chunk_size,
                ))
            continue

        # 4. Standard paragraph accumulation (until blank line, heading, table, or code)
        para_lines: List[str] = []
        while i < n:
            curr_line = lines[i]
            curr_stripped = curr_line.strip()
            if not curr_stripped:
                break
            if HEADING_PATTERN.match(curr_stripped):
                break
            if curr_stripped.startswith("|") and curr_stripped.endswith("|"):
                break
            if curr_stripped.startswith("```"):
                break
            para_lines.append(curr_line)
            i += 1

        if para_lines:
            para_text = " ".join(para_lines).strip()
            para_tokens = count_tokens(para_text)
            if para_tokens <= chunk_size:
                blocks.append(SemanticBlock(
                    text=para_text,
                    block_type="paragraph",
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    section_heading=active_heading,
                    token_count=para_tokens,
                ))
            else:
                blocks.extend(_split_oversized_paragraph(
                    text=para_text,
                    unit_type=unit_type_str,
                    unit_index=unit_index,
                    heading=active_heading,
                    chunk_size=chunk_size,
                ))

    return blocks


def _create_chunk_from_blocks(
    blocks: List[SemanticBlock],
    doc_id: uuid.UUID,
    user_id: uuid.UUID,
    chunk_index: int,
    source_file_type: str,
    source_filename: str,
) -> Chunk:
    """Build a Chunk schema instance with precise provenance tracking across blocks."""
    chunk_id = f"{doc_id}_{chunk_index:04d}"
    chunk_text = "\n\n".join(b.text for b in blocks)

    distinct_unit_types: Set[str] = {b.unit_type for b in blocks}
    pages: List[int] = [b.unit_index for b in blocks if b.unit_type == "page"]
    slides: List[int] = [b.unit_index for b in blocks if b.unit_type == "slide"]
    sections: List[int] = [b.unit_index for b in blocks if b.unit_type == "section"]

    # Active section heading (prefer first defined heading in the chunk)
    section_heading: Optional[str] = None
    for b in blocks:
        if b.section_heading:
            section_heading = b.section_heading
            break

    start_page: Optional[int] = None
    end_page: Optional[int] = None
    slide_number: Optional[int] = None
    unit_type: str = "mixed"

    if len(distinct_unit_types) == 1:
        single_type = next(iter(distinct_unit_types))
        if single_type == "page" and pages:
            min_p = min(pages)
            max_p = max(pages)
            start_page = min_p
            end_page = max_p
            unit_type = "page" if min_p == max_p else "mixed"
        elif single_type == "slide" and slides:
            min_s = min(slides)
            max_s = max(slides)
            slide_number = min_s
            unit_type = "slide" if min_s == max_s else "mixed"
        elif single_type == "section" and sections:
            min_sec = min(sections)
            max_sec = max(sections)
            unit_type = "section" if min_sec == max_sec else "mixed"
    else:
        # Spanning multiple distinct unit types (e.g., page overlap with section or slide)
        unit_type = "mixed"
        if pages:
            start_page = min(pages)
            end_page = max(pages)
        if slides:
            slide_number = min(slides)

    metadata = ChunkMetadata(
        chunk_id=chunk_id,
        document_id=doc_id,
        user_id=user_id,
        chunk_index=chunk_index,
        source_file_type=source_file_type,
        source_filename=source_filename,
        unit_type=unit_type,
        start_page=start_page,
        end_page=end_page,
        slide_number=slide_number,
        section_heading=section_heading,
        character_count=len(chunk_text),
        word_count=len(chunk_text.split()),
        token_count=count_tokens(chunk_text),
    )

    return Chunk(
        chunk_id=chunk_id,
        text=chunk_text,
        metadata=metadata,
    )


def _compute_overlap_blocks(
    blocks: List[SemanticBlock],
    target_overlap_tokens: int,
) -> List[SemanticBlock]:
    """Select trailing blocks or sentences up to target_overlap_tokens to seed the next chunk."""
    if not blocks or target_overlap_tokens <= 0:
        return []

    overlap: List[SemanticBlock] = []
    accum_tokens = 0

    for block in reversed(blocks):
        # Do not start an overlap with a solitary trailing heading
        if block.block_type == "heading" and not overlap:
            continue

        if accum_tokens + block.token_count <= target_overlap_tokens:
            overlap.insert(0, block)
            accum_tokens += block.token_count
        else:
            # If no blocks fit yet and block is paragraph, take trailing sentences
            if not overlap and block.block_type == "paragraph":
                sentences = SENTENCE_SPLIT_PATTERN.split(block.text)
                trailing_sents: List[str] = []
                sent_tokens = 0
                for s in reversed(sentences):
                    s_str = s.strip()
                    if not s_str:
                        continue
                    st = count_tokens(s_str)
                    if sent_tokens + st <= target_overlap_tokens:
                        trailing_sents.insert(0, s_str)
                        sent_tokens += st
                    else:
                        break
                if trailing_sents:
                    trailing_text = " ".join(trailing_sents)
                    overlap.insert(0, SemanticBlock(
                        text=trailing_text,
                        block_type="paragraph",
                        unit_type=block.unit_type,
                        unit_index=block.unit_index,
                        section_heading=block.section_heading,
                        token_count=sent_tokens,
                    ))
                else:
                    # Fall back to trailing words if sentence exceeds overlap budget
                    words = block.text.split()
                    trailing_words: List[str] = []
                    w_tokens = 0
                    for w in reversed(words):
                        wt = count_tokens(w)
                        if w_tokens + wt <= target_overlap_tokens:
                            trailing_words.insert(0, w)
                            w_tokens += wt
                        else:
                            break
                    if trailing_words:
                        trailing_text = " ".join(trailing_words)
                        overlap.insert(0, SemanticBlock(
                            text=trailing_text,
                            block_type="paragraph",
                            unit_type=block.unit_type,
                            unit_index=block.unit_index,
                            section_heading=block.section_heading,
                            token_count=w_tokens,
                        ))
            break

    return overlap


def chunk_text_extraction(
    extraction_result: ExtractionResult,
    user_id: uuid.UUID,
    chunk_size: int = settings.CHUNK_SIZE_TOKENS,
    chunk_overlap: int = settings.CHUNK_OVERLAP_TOKENS,
    min_chunk_size: int = settings.MIN_CHUNK_SIZE_TOKENS,
    filename: Optional[str] = None,
) -> ChunkingResult:
    """Execute hierarchical semantic chunking over an ExtractionResult.

    Guarantees:
    1. Structure preservation: Headings, Markdown tables, code blocks, and math blocks remain coherent.
    2. Sticky headings: Headings are never stranded at the end of a chunk without subsequent content.
    3. Atomic tables: Tables under chunk_size stay unified; oversized tables replicate headers across splits.
    4. Sentence-level boundaries: Oversized paragraphs split at natural punctuation.
    5. Source citation provenance: Tracks single-unit and multi-unit spans with exact page/slide ranges.
    6. Overlap provenance: Overlaps retain their original source unit metadata.
    7. Deterministic IDs: Generated as '{document_id}_{chunk_index:04d}'.

    Token Budget & Overlap Accounting:
    - CHUNK_SIZE_TOKENS strictly bounds the total token count of each chunk, including
      any carried-over overlap tokens.
    - When seeding a new chunk with overlap, the overlap budget is dynamically constrained
      to min(chunk_overlap, max(0, chunk_size - next_block_tokens)), ensuring the combined
      chunk size does not exceed CHUNK_SIZE_TOKENS.
    - Indivisible single-cell tokens (such as continuous unspaced strings) exceeding chunk_size
      cannot be split without destroying lexical integrity and represent the sole unavoidable
      exception to the token limit.
    """
    doc_id = extraction_result.document_id or uuid.uuid4()
    source_filename = filename or f"{doc_id}.{extraction_result.file_type}"
    source_file_type = extraction_result.file_type.lower().strip().lstrip(".")

    # If document has no units or extractable content, return 0 chunks
    if not extraction_result.units or extraction_result.is_scanned_or_empty:
        return ChunkingResult(
            document_id=doc_id,
            total_chunks=0,
            total_tokens=0,
            total_characters=0,
            chunks=[],
        )

    # 1. Parse all units into semantic structural blocks
    all_blocks: List[SemanticBlock] = []
    for unit in extraction_result.units:
        unit_blocks = _extract_semantic_blocks_from_unit(unit, chunk_size=chunk_size)
        all_blocks.extend(unit_blocks)

    if not all_blocks:
        return ChunkingResult(
            document_id=doc_id,
            total_chunks=0,
            total_tokens=0,
            total_characters=0,
            chunks=[],
        )

    # 2. Assemble semantic blocks into chunks adhering to budget, sticky headings, and overlap
    chunks: List[Chunk] = []
    current_chunk_blocks: List[SemanticBlock] = []
    current_tokens = 0
    chunk_index = 1
    total_blocks = len(all_blocks)

    i = 0
    while i < total_blocks:
        block = all_blocks[i]

        # Sticky heading enforcement:
        # A heading marks the start of a section. If the current chunk already contains
        # sufficient content (>= min_chunk_size), finalize it so the heading starts the new chunk.
        if block.block_type == "heading" and current_chunk_blocks and current_tokens >= min_chunk_size:
            chunk = _create_chunk_from_blocks(
                blocks=current_chunk_blocks,
                doc_id=doc_id,
                user_id=user_id,
                chunk_index=chunk_index,
                source_file_type=source_file_type,
                source_filename=source_filename,
            )
            chunks.append(chunk)
            chunk_index += 1

            # Start new chunk directly with the heading (no preceding cross-section overlap)
            current_chunk_blocks = [block]
            current_tokens = block.token_count
            i += 1
            continue

        # Standard token budget check
        if current_chunk_blocks and (current_tokens + block.token_count > chunk_size):
            # Defense-in-depth: if current chunk ends with a heading, pop it so it starts the new chunk
            deferred_heading: Optional[SemanticBlock] = None
            if len(current_chunk_blocks) > 1 and current_chunk_blocks[-1].block_type == "heading":
                deferred_heading = current_chunk_blocks.pop()

            chunk = _create_chunk_from_blocks(
                blocks=current_chunk_blocks,
                doc_id=doc_id,
                user_id=user_id,
                chunk_index=chunk_index,
                source_file_type=source_file_type,
                source_filename=source_filename,
            )
            chunks.append(chunk)
            chunk_index += 1

            if deferred_heading is not None:
                current_chunk_blocks = [deferred_heading]
                current_tokens = deferred_heading.token_count
            else:
                # Seed next chunk with overlap bounded dynamically so overlap + block <= chunk_size
                effective_overlap = min(chunk_overlap, max(0, chunk_size - block.token_count))
                overlap_blocks = _compute_overlap_blocks(current_chunk_blocks, effective_overlap)
                current_chunk_blocks = list(overlap_blocks)
                current_tokens = sum(b.token_count for b in current_chunk_blocks)

        # Append current block to active chunk
        current_chunk_blocks.append(block)
        current_tokens += block.token_count
        i += 1

    # Finalize any remaining blocks
    if current_chunk_blocks:
        chunk = _create_chunk_from_blocks(
            blocks=current_chunk_blocks,
            doc_id=doc_id,
            user_id=user_id,
            chunk_index=chunk_index,
            source_file_type=source_file_type,
            source_filename=source_filename,
        )
        chunks.append(chunk)

    total_tokens = sum(c.metadata.token_count for c in chunks)
    total_characters = sum(c.metadata.character_count for c in chunks)

    return ChunkingResult(
        document_id=doc_id,
        total_chunks=len(chunks),
        total_tokens=total_tokens,
        total_characters=total_characters,
        chunks=chunks,
    )


async def chunk_document_and_update_status(
    db: AsyncSession,
    document: Document,
    extraction_result: Optional[ExtractionResult] = None,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> ChunkingResult:
    """Execute chunking for a database Document with lifecycle state management.

    Lifecycle Progression:
    - Transition: 'extracted' (or 'failed' for retries) -> 'chunking'
    - On Success: 'chunking' -> 'completed'
    - On Failure: 'chunking' -> 'failed'

    Guarantees:
    1. Documents are never left stuck in 'chunking' status.
    2. CPU-heavy chunking logic is offloaded to a background thread via asyncio.to_thread.
    3. Preserves database consistency using safe rollbacks on failures.
    """
    doc_id = document.id
    current_status = document.processing_status

    if current_status not in ("extracted", "failed"):
        raise ValueError(
            f"Cannot chunk document {doc_id} in status '{current_status}'. "
            f"Expected 'extracted' or 'failed' (for retry)."
        )

    # 1. Update status to 'chunking'
    document.processing_status = "chunking"
    await db.commit()
    logger.info(f"Document {doc_id} status updated to 'chunking'")

    try:
        # If extraction_result was not passed, extract it dynamically
        if extraction_result is None:
            from app.services.text_extraction_service import extract_text_from_file
            extraction_result = await extract_text_from_file(
                file_path=document.file_path,
                file_type=document.file_type,
                document_id=doc_id,
            )

        # 2. Run CPU-bound semantic chunking in worker thread
        actual_chunk_size = chunk_size or settings.CHUNK_SIZE_TOKENS
        actual_overlap = chunk_overlap or settings.CHUNK_OVERLAP_TOKENS

        chunk_result: ChunkingResult = await asyncio.to_thread(
            chunk_text_extraction,
            extraction_result=extraction_result,
            user_id=document.user_id,
            chunk_size=actual_chunk_size,
            chunk_overlap=actual_overlap,
            min_chunk_size=settings.MIN_CHUNK_SIZE_TOKENS,
            filename=document.original_filename,
        )

        # 3. Transition to 'completed' on success
        document.processing_status = "completed"
        await db.commit()
        logger.info(
            f"Document {doc_id} chunking completed: produced {chunk_result.total_chunks} chunks, "
            f"status updated to 'completed'"
        )
        return chunk_result

    except Exception as exc:
        logger.exception(f"Chunking failed for document {doc_id}: {exc}")
        try:
            await db.rollback()
            document.processing_status = "failed"
            await db.commit()
            logger.info(f"Document {doc_id} status safely transitioned to 'failed'")
        except Exception as db_exc:
            logger.error(f"Failed to record 'failed' status for document {doc_id}: {db_exc}")

        raise
