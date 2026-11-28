"""Document text extraction service managing format dispatch, async offloading, and lifecycle status."""
import asyncio
import logging
import uuid
from pathlib import Path
from typing import Dict, Optional, Type, Union

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.schemas.extraction import ExtractionResult
from app.services.extractors import (
    BaseExtractor,
    DOCXExtractor,
    EmptyDocumentTextError,
    EncryptedDocumentError,
    MalformedDocumentError,
    PDFExtractor,
    PPTXExtractor,
    TextExtractionError,
    UnsupportedExtractionFormatError,
)

logger = logging.getLogger(__name__)

# Registry mapping normalized file extensions to extractor implementations
EXTRACTOR_REGISTRY: Dict[str, Type[BaseExtractor]] = {
    "pdf": PDFExtractor,
    "docx": DOCXExtractor,
    "pptx": PPTXExtractor,
}


def get_extractor_for_format(file_type: str) -> BaseExtractor:
    """Resolve the appropriate format extractor for a given file extension.

    Raises:
        UnsupportedExtractionFormatError: If the extension is not in EXTRACTOR_REGISTRY.
    """
    normalized = file_type.lower().strip().lstrip(".")
    extractor_cls = EXTRACTOR_REGISTRY.get(normalized)
    if not extractor_cls:
        raise UnsupportedExtractionFormatError(
            f"No text extractor configured for file format: '{normalized}'. "
            f"Supported formats are: {list(EXTRACTOR_REGISTRY.keys())}."
        )
    return extractor_cls()


async def extract_text_from_file(
    file_path: Union[str, Path],
    file_type: str,
    document_id: Optional[uuid.UUID] = None,
    upload_dir: Optional[Union[str, Path]] = None,
) -> ExtractionResult:
    """Extract structured text from a document file without blocking the async event loop.

    Runs synchronous file reading and parsing on a worker thread via asyncio.to_thread.

    Args:
        file_path: Absolute or relative filesystem path to the target document.
        file_type: Normalized file extension (e.g. 'pdf', 'docx', 'pptx').
        document_id: Optional document identifier to link with the result.
        upload_dir: Optional base directory override (defaults to settings.UPLOAD_DIR).

    Returns:
        ExtractionResult containing structured units, word/character counts, and full text.

    Raises:
        EncryptedDocumentError: If document is password-protected or encrypted.
        MalformedDocumentError: If document structure is corrupted or unreadable.
        EmptyDocumentTextError: If document contains no extractable digital text.
        UnsupportedExtractionFormatError: If file format is not supported.
    """
    base_dir = Path(upload_dir or settings.UPLOAD_DIR).resolve()
    path_obj = Path(file_path).resolve()

    # Defense-in-depth: Ensure path is strictly contained within UPLOAD_DIR
    try:
        path_obj.relative_to(base_dir)
    except ValueError as exc:
        logger.warning(
            f"Path containment violation rejected during extraction: target='{path_obj}' base='{base_dir}'"
        )
        raise MalformedDocumentError(
            "Document storage path is invalid or outside the permitted upload directory."
        ) from exc

    if not path_obj.exists():
        raise MalformedDocumentError("Document file does not exist or has been removed from storage.")

    extractor = get_extractor_for_format(file_type)

    logger.info(f"Starting text extraction for format='{file_type}' file='{path_obj.name}'")

    # Offload CPU-bound file parsing to background worker thread
    result: ExtractionResult = await asyncio.to_thread(extractor.extract, path_obj, document_id)

    logger.info(
        f"Text extraction completed for file='{path_obj.name}': "
        f"units={result.total_units}, words={result.total_words}, chars={result.total_characters}"
    )
    return result


async def extract_text_from_document(
    db: AsyncSession,
    document: Document,
) -> ExtractionResult:
    """Execute text extraction for a database-backed Document, updating its processing lifecycle.

    Lifecycle Progression:
    - Transition: 'pending' -> 'extracting'
    - On Success: 'extracting' -> 'extracted'
    - On Failure: 'extracting' -> 'failed'

    Guarantees:
    1. Operates within an async session with safe rollback on database failures.
    2. Runs parser on a worker thread via asyncio.to_thread.
    3. Updates database status on failure without exposing internal file paths or raw server details.
    """
    doc_id = document.id
    file_type = document.file_type
    file_path = document.file_path

    # 1. Update status to 'extracting'
    document.processing_status = "extracting"
    await db.commit()
    logger.info(f"Document {doc_id} status updated to 'extracting'")

    # 2. Execute extraction
    try:
        result = await extract_text_from_file(
            file_path=file_path,
            file_type=file_type,
            document_id=doc_id,
        )

        # 3. Transition to 'extracted' on success (Process 5 will advance to 'chunking' -> 'completed')
        document.processing_status = "extracted"
        await db.commit()
        logger.info(f"Document {doc_id} status updated to 'extracted'")
        return result

    except TextExtractionError as err:
        logger.warning(f"Text extraction failed for document {doc_id}: {err.message}")
        try:
            await db.rollback()
            document.processing_status = "failed"
            await db.commit()
        except Exception as db_exc:
            logger.error(f"Failed to record 'failed' status for document {doc_id}: {db_exc}")
        # Re-raise clean domain error without exposing internal paths
        raise

    except Exception as exc:
        logger.exception(f"Unexpected internal error during extraction for document {doc_id}: {exc}")
        try:
            await db.rollback()
            document.processing_status = "failed"
            await db.commit()
        except Exception as db_exc:
            logger.error(f"Failed to record 'failed' status for document {doc_id}: {db_exc}")
        raise MalformedDocumentError(
            "An unexpected error occurred while parsing the document content."
        ) from exc
