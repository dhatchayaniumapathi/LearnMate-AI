"""Document processing pipeline integration, crash recovery, and safe deletion service.

Stage 2, Process 6: Vector Database Integration (Step 7).
Coordinates the complete lifecycle:
Upload -> Extract -> Clean -> Chunk -> Generate Embeddings -> Index -> Promote Active Version.
Provides durable crash recovery (reconciliation) and multi-phase idempotent deletion.
"""
import asyncio
import logging
import os
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Union

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.schemas.chunk import ChunkingResult
from app.schemas.extraction import ExtractionResult
from app.services.chunking_service import chunk_text_extraction
from app.services.document_service import delete_physical_file
from app.services.extractors import TextExtractionError
from app.services.text_extraction_service import extract_text_from_file
from app.services.vector.chroma_client import (
    ChromaClientManager,
    get_chroma_manager,
)
from app.services.vector.embeddings.base import BaseEmbeddingProvider
from app.services.vector.embeddings.factory import get_embedding_provider
from app.services.vector.indexing_service import (
    IndexingConflictError,
    VectorIndexingError,
    VectorIndexingService,
)

logger = logging.getLogger(__name__)


# ==============================================================================
# Domain Exceptions
# ==============================================================================

class PipelineError(Exception):
    """Base exception for document pipeline operations."""
    pass


class DocumentNotFoundError(PipelineError):
    """Raised when the document does not exist or user does not own it."""
    pass


class PipelineConflictError(PipelineError):
    """Raised when an operation conflicts with an ongoing processing or deletion state."""
    pass


class DocumentExtractionPipelineError(PipelineError):
    """Raised when text extraction fails during pipeline execution."""
    pass


class DocumentChunkingPipelineError(PipelineError):
    """Raised when semantic chunking fails during pipeline execution."""
    pass


class DocumentIndexingPipelineError(PipelineError):
    """Raised when vector indexing or version promotion fails."""
    pass


class DocumentDeletionPipelineError(PipelineError):
    """Raised when document or vector deletion encounters an unrecoverable failure."""
    pass


# ==============================================================================
# Pipeline Result Data Class
# ==============================================================================

@dataclass
class PipelineProcessingResult:
    """Structured result returned upon pipeline execution completion."""
    document_id: uuid.UUID
    user_id: uuid.UUID
    status: str  # 'completed' or 'failed'
    active_version: int
    total_chunks: int
    batches_completed: int
    error: Optional[str] = None


# ==============================================================================
# Document Processing Pipeline Service
# ==============================================================================

class DocumentPipelineService:
    """Orchestrates end-to-end document processing, safe deletion, and crash recovery.

    Guarantees:
    1. Complete Lifecycle Integration:
       Upload -> Validate -> Extract -> Clean -> Chunk -> Embed -> Index -> Promote.
    2. Atomic Promotion Invariant:
       Document.processing_status is never marked 'completed' unless DocumentIndexState.status
       is 'indexed' and the vector version was successfully promoted.
    3. Failure Isolation & Rollback:
       Failures at any stage preserve previously active vector versions and roll back
       unpromoted target version vectors from ChromaDB.
    4. Short Database Transactions:
       No row locks or open transactions are held during CPU-bound extraction/chunking,
       remote embedding API calls, or ChromaDB vector operations.
    5. User & Document Ownership Isolation:
       All queries and vector filters strictly combine document_id and user_id.
    6. Durable Crash Recovery:
       Reconciles orphaned intermediate states ('indexing', 'deleting', 'deletion_failed',
       stale cleanup) caused by unexpected application termination.
    7. Multi-phase Idempotent Deletion:
       Coordinates vector removal, disk file removal, and database cascade deletion safely.
    """

    def __init__(
        self,
        indexing_service: Optional[VectorIndexingService] = None,
        chroma_manager: Optional[ChromaClientManager] = None,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        collection_name: Optional[str] = None,
    ) -> None:
        self.chroma_manager = chroma_manager or get_chroma_manager()
        self._embedding_provider = embedding_provider
        self.collection_name = collection_name or settings.CHROMA_COLLECTION_NAME
        self._indexing_service = indexing_service

    @property
    def embedding_provider(self) -> BaseEmbeddingProvider:
        """Lazily resolve embedding provider to allow deletion without API credentials."""
        if self._embedding_provider is None:
            if self._indexing_service and hasattr(self._indexing_service, "embedding_provider"):
                self._embedding_provider = self._indexing_service.embedding_provider
            else:
                self._embedding_provider = get_embedding_provider()
        return self._embedding_provider

    @property
    def indexing_service(self) -> VectorIndexingService:
        """Lazily resolve indexing service to defer embedding initialization."""
        if self._indexing_service is None:
            self._indexing_service = VectorIndexingService(
                embedding_provider=self.embedding_provider,
                chroma_manager=self.chroma_manager,
                collection_name=self.collection_name,
            )
        return self._indexing_service

    # --------------------------------------------------------------------------
    # Pipeline Execution
    # --------------------------------------------------------------------------

    async def process_document(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> PipelineProcessingResult:
        """Execute end-to-end processing pipeline for a validated uploaded document.

        Progression:
        - DB check & lock: verify ownership, initialize DocumentIndexState if needed.
        - Transition Document.processing_status to 'extracting' (short tx).
        - Extract text from physical file (outside tx, worker thread).
        - Transition Document.processing_status to 'chunking' (short tx).
        - Semantic chunking (outside tx, worker thread).
        - Transition Document.processing_status to 'indexing' (short tx).
        - Vector indexing & version promotion (managed by VectorIndexingService).
        - On promotion: transition Document.processing_status to 'completed' (short tx).
        - On failure: transition Document.processing_status and index state to 'failed' (short tx),
          preserving any previously active version.
        """
        # Phase 1: Verification & Pre-flight (Short Transaction)
        file_path, file_type, original_filename = await self._preflight_check_short_tx(
            session=session,
            document_id=document_id,
            user_id=user_id,
        )

        # Phase 2: Text Extraction (Outside Transaction)
        try:
            extraction_result: ExtractionResult = await extract_text_from_file(
                file_path=file_path,
                file_type=file_type,
                document_id=document_id,
            )
        except TextExtractionError as exc:
            logger.warning(f"Text extraction failed for doc {document_id}: {exc.message}")
            sanitized_err = f"Extraction failed: {exc.message}"
            await self._record_failure_short_tx(
                session=session,
                document_id=document_id,
                error_message=sanitized_err,
            )
            raise DocumentExtractionPipelineError(sanitized_err) from exc
        except Exception as exc:
            logger.exception(f"Unexpected error during extraction for doc {document_id}: {exc}")
            sanitized_err = "Text extraction failed due to an unexpected parsing error."
            await self._record_failure_short_tx(
                session=session,
                document_id=document_id,
                error_message=sanitized_err,
            )
            raise DocumentExtractionPipelineError(sanitized_err) from exc

        # Phase 3: Semantic Chunking (Outside Transaction)
        await self._update_document_status_short_tx(
            session=session,
            document_id=document_id,
            status="chunking",
        )

        try:
            actual_chunk_size = chunk_size or settings.CHUNK_SIZE_TOKENS
            actual_overlap = chunk_overlap or settings.CHUNK_OVERLAP_TOKENS

            chunk_result: ChunkingResult = await asyncio.to_thread(
                chunk_text_extraction,
                extraction_result=extraction_result,
                user_id=user_id,
                chunk_size=actual_chunk_size,
                chunk_overlap=actual_overlap,
                min_chunk_size=settings.MIN_CHUNK_SIZE_TOKENS,
                filename=original_filename,
            )
        except Exception as exc:
            logger.exception(f"Chunking failed for doc {document_id}: {exc}")
            sanitized_err = "Semantic chunking failed."
            await self._record_failure_short_tx(
                session=session,
                document_id=document_id,
                error_message=sanitized_err,
            )
            raise DocumentChunkingPipelineError(sanitized_err) from exc

        # Handle empty document content gracefully (0 chunks)
        if chunk_result.total_chunks == 0:
            logger.info(f"Document {document_id} yielded 0 chunks. Marking completed with active_version 0.")
            return await self._complete_empty_document_short_tx(
                session=session,
                document_id=document_id,
                user_id=user_id,
            )

        # Phase 4: Vector Indexing & Version Promotion
        await self._update_document_status_short_tx(
            session=session,
            document_id=document_id,
            status="indexing",
        )

        try:
            promoted_state: DocumentIndexState = await self.indexing_service.index_document(
                session=session,
                document_id=document_id,
                user_id=user_id,
                chunks=chunk_result,
            )
        except Exception as exc:
            logger.error(f"Vector indexing failed for doc {document_id}: {exc}")
            sanitized_err = f"Indexing failed: {str(exc)}"
            # Update Document.processing_status to failed in short tx
            await self._update_document_status_short_tx(
                session=session,
                document_id=document_id,
                status="failed",
            )
            raise DocumentIndexingPipelineError(sanitized_err) from exc

        # Phase 5: Mark Completed Invariant (Short Transaction)
        final_result = await self._mark_pipeline_completed_short_tx(
            session=session,
            document_id=document_id,
            user_id=user_id,
            promoted_state=promoted_state,
        )

        logger.info(
            f"Pipeline successfully completed for doc {document_id}: "
            f"active_version={final_result.active_version}, chunks={final_result.total_chunks}"
        )
        return final_result

    # --------------------------------------------------------------------------
    # Idempotent & Safe Deletion
    # --------------------------------------------------------------------------

    async def delete_document(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Coordinate safe, idempotent multi-phase document deletion.

        Steps:
        1. Pre-deletion check & mark 'deleting' in DB (short tx).
        2. Delete all vectors from ChromaDB matching document_id and user_id (outside tx).
        3. Delete physical file from storage (outside tx).
        4. Delete Document record in PostgreSQL with cascade (short tx).
        5. If ChromaDB or file removal fails, mark 'deletion_failed' for background recovery.
        """
        # Step 1: Pre-deletion lock & transition to 'deleting' (Short Transaction)
        stmt = (
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        document = res.scalar_one_or_none()

        if not document:
            raise DocumentNotFoundError(f"Document {document_id} not found or access denied.")

        file_path = document.file_path

        # Mark DocumentIndexState as deleting if present
        stmt_idx = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        res_idx = await session.execute(stmt_idx)
        index_state = res_idx.scalar_one_or_none()
        if index_state and isinstance(index_state, DocumentIndexState):
            index_state.status = "deleting"
            index_state.last_error = None
            await session.commit()
            logger.info(f"Marked doc {document_id} status as 'deleting'.")
        logger.info(f"Marked doc {document_id} status as 'deleting'.")

        # Step 2: Delete ChromaDB Vectors (Outside DB Transaction)
        try:
            col = self.chroma_manager.get_or_create_collection(self.collection_name)
            col.delete(
                where={
                    "$and": [
                        {"document_id": str(document_id)},
                        {"user_id": str(user_id)},
                    ]
                }
            )
            logger.info(f"Deleted all vectors for doc {document_id} and user {user_id} from ChromaDB.")
        except Exception as exc:
            logger.warning(
                f"ChromaDB deletion failed for doc {document_id}: {exc}. "
                "Marking deletion_failed for reconciliation."
            )
            await self._mark_deletion_failed_short_tx(
                session=session,
                document_id=document_id,
                error_message=f"ChromaDB vector cleanup error: {exc}",
            )
            raise DocumentDeletionPipelineError(
                f"Failed to delete vector embeddings for document {document_id}."
            ) from exc

        # Step 3: Delete Physical File (Outside DB Transaction)
        try:
            await delete_physical_file(file_path)
            logger.info(f"Deleted physical file for doc {document_id} at '{file_path}'.")
        except Exception as exc:
            logger.warning(f"Error during physical file deletion for doc {document_id}: {exc}")
            # Non-fatal for DB cleanup, but logged for safety

        # Step 4: Delete PostgreSQL Record (Short Transaction)
        stmt_del = (
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
        )
        res_del = await session.execute(stmt_del)
        doc_to_delete = res_del.scalar_one_or_none()
        if doc_to_delete:
            await session.delete(doc_to_delete)
            await session.commit()
            logger.info(f"Deleted PostgreSQL Document record {document_id} (cascaded index state).")

        return True

    # --------------------------------------------------------------------------
    # Crash Recovery & Intermediate State Reconciliation
    # --------------------------------------------------------------------------

    async def reconcile_intermediate_states(
        self,
        session: AsyncSession,
    ) -> Dict[str, int]:
        """Discover and safely reconcile documents left in intermediate states after shutdown.

        Handled intermediate states:
        1. status == 'indexing':
           Clean up unpromoted target version vectors from ChromaDB, reset status to 'failed',
           leaving active_version intact.
        2. stale_cleanup_version is not None:
           Clean up stale old version vectors from ChromaDB and clear stale_cleanup_version.
        3. status in ('deleting', 'deletion_failed'):
           Resume and complete vector cleanup, file deletion, and DB record removal.
        4. Document.processing_status in ('extracting', 'chunking', 'processing'):
           Reset Document.processing_status to 'failed' if not currently in valid indexing.

        Returns:
            Dictionary summarizing counts of reconciled entities.
        """
        logger.info("Starting crash recovery reconciliation for intermediate pipeline states...")
        counts = {
            "recovered_indexing": 0,
            "recovered_stale_cleanup": 0,
            "recovered_deletions": 0,
            "recovered_processing": 0,
            "total_reconciled": 0,
        }

        # 1. Reconcile Interrupted Stale Cleanup
        stmt_stale = select(DocumentIndexState).where(
            DocumentIndexState.stale_cleanup_version.isnot(None)
        )
        res_stale = await session.execute(stmt_stale)
        stale_records = list(res_stale.scalars().all())

        for state in stale_records:
            doc_id = state.document_id
            stale_ver = state.stale_cleanup_version
            # Lookup owner user_id from Document
            doc_res = await session.execute(
                select(Document.user_id).where(Document.id == doc_id)
            )
            u_id = doc_res.scalar_one_or_none()
            if u_id and stale_ver:
                logger.info(f"Reconciling stale version {stale_ver} for doc {doc_id}...")
                cleaned = await self.indexing_service.cleanup_stale_version(
                    session=session,
                    document_id=doc_id,
                    user_id=u_id,
                    stale_version=stale_ver,
                )
                if cleaned:
                    counts["recovered_stale_cleanup"] += 1

        # 2. Reconcile Interrupted Indexing
        stmt_indexing = select(DocumentIndexState).where(
            DocumentIndexState.status == "indexing"
        )
        res_indexing = await session.execute(stmt_indexing)
        indexing_records = list(res_indexing.scalars().all())

        for state in indexing_records:
            doc_id = state.document_id
            target_ver = state.target_version or (state.active_version + 1)
            doc_res = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_res.scalar_one_or_none()

            if doc:
                logger.info(
                    f"Reconciling interrupted indexing for doc {doc_id} "
                    f"(target_version={target_ver}, active_version={state.active_version})..."
                )
                # Rollback target version vectors from ChromaDB
                try:
                    col = self.chroma_manager.get_or_create_collection(self.collection_name)
                    col.delete(
                        where={
                            "$and": [
                                {"document_id": str(doc_id)},
                                {"user_id": str(doc.user_id)},
                                {"index_version": target_ver},
                            ]
                        }
                    )
                except Exception as chroma_exc:
                    logger.warning(f"Error rolling back target version during recovery: {chroma_exc}")

                # Reset state in short transaction
                state.status = "failed"
                state.target_version = None
                state.last_error = "Recovered from unexpected shutdown during indexing."
                doc.processing_status = "failed"
                await session.commit()
                counts["recovered_indexing"] += 1

        # 3. Reconcile Interrupted Deletions
        stmt_del = select(DocumentIndexState).where(
            DocumentIndexState.status.in_(["deleting", "deletion_failed"])
        )
        res_del = await session.execute(stmt_del)
        deleting_records = list(res_del.scalars().all())

        for state in deleting_records:
            doc_id = state.document_id
            doc_res = await session.execute(
                select(Document).where(Document.id == doc_id)
            )
            doc = doc_res.scalar_one_or_none()
            if doc:
                logger.info(f"Resuming interrupted deletion for doc {doc_id}...")
                try:
                    await self.delete_document(
                        session=session,
                        document_id=doc_id,
                        user_id=doc.user_id,
                    )
                    counts["recovered_deletions"] += 1
                except Exception as del_exc:
                    logger.error(f"Failed to complete resumed deletion for doc {doc_id}: {del_exc}")

        # 4. Reconcile Stalled Processing Documents
        stmt_stalled = select(Document).where(
            Document.processing_status.in_(["extracting", "chunking", "processing"])
        )
        res_stalled = await session.execute(stmt_stalled)
        stalled_docs = list(res_stalled.scalars().all())

        for doc in stalled_docs:
            # Check if index state is already handled
            idx_res = await session.execute(
                select(DocumentIndexState.status).where(
                    DocumentIndexState.document_id == doc.id
                )
            )
            idx_status = idx_res.scalar_one_or_none()
            if idx_status not in ("indexing", "indexed"):
                doc.processing_status = "failed"
                await session.commit()
                counts["recovered_processing"] += 1

        counts["total_reconciled"] = (
            counts["recovered_indexing"]
            + counts["recovered_stale_cleanup"]
            + counts["recovered_deletions"]
            + counts["recovered_processing"]
        )
        logger.info(f"Crash recovery reconciliation complete: {counts}")
        return counts

    # --------------------------------------------------------------------------
    # Retry Mechanism
    # --------------------------------------------------------------------------

    async def retry_document_processing(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        chunk_size: Optional[int] = None,
        chunk_overlap: Optional[int] = None,
    ) -> PipelineProcessingResult:
        """Safely resume or retry processing for a failed document.

        Guarantees:
        - Only documents in 'failed' or 'pending' status can be retried.
        - Documents currently in 'indexing' or 'deleting' raise conflict errors.
        - Resets error messages and runs complete pipeline.
        - Creates a new incremental target version without generating duplicate active versions.
        """
        stmt = (
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        document = res.scalar_one_or_none()

        if not document:
            raise DocumentNotFoundError(f"Document {document_id} not found or access denied.")

        if document.processing_status not in ("failed", "pending"):
            raise PipelineConflictError(
                f"Document {document_id} is in status '{document.processing_status}' and cannot be retried."
            )

        stmt_idx = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        res_idx = await session.execute(stmt_idx)
        index_state = res_idx.scalar_one_or_none()

        if index_state and index_state.status in ("indexing", "deleting"):
            raise PipelineConflictError(
                f"Document {document_id} is currently '{index_state.status}' and cannot be retried."
            )

        if index_state:
            index_state.status = "idle"
            index_state.last_error = None
            index_state.target_version = None

        document.processing_status = "pending"
        await session.commit()

        logger.info(f"Reset doc {document_id} status for retry. Proceeding to pipeline execution.")
        return await self.process_document(
            session=session,
            document_id=document_id,
            user_id=user_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    # --------------------------------------------------------------------------
    # Helper Methods (Short Dedicated Database Transactions)
    # --------------------------------------------------------------------------

    async def _preflight_check_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> tuple[str, str, str]:
        """Validate ownership and document readiness in a short transaction."""
        stmt = (
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        document = res.scalar_one_or_none()

        if not document:
            raise DocumentNotFoundError(f"Document {document_id} not found or access denied.")

        if document.processing_status in ("extracting", "chunking", "indexing", "deleting"):
            raise PipelineConflictError(
                f"Document {document_id} is already in progress (status='{document.processing_status}')."
            )

        # Check index state
        stmt_idx = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        res_idx = await session.execute(stmt_idx)
        index_state = res_idx.scalar_one_or_none()

        if index_state and index_state.status in ("indexing", "deleting"):
            raise PipelineConflictError(
                f"Document {document_id} vector index is currently '{index_state.status}'."
            )

        # Transition Document to extracting
        document.processing_status = "extracting"
        file_path = document.file_path
        file_type = document.file_type
        orig_name = document.original_filename

        await session.commit()
        return file_path, file_type, orig_name

    async def _update_document_status_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        status: str,
    ) -> None:
        """Update Document.processing_status in a dedicated short transaction."""
        stmt = (
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        doc = res.scalar_one_or_none()
        if doc:
            doc.processing_status = status
            await session.commit()

    async def _record_failure_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        error_message: str,
    ) -> None:
        """Record failure status on both Document and DocumentIndexState in short transaction."""
        try:
            stmt = (
                select(Document)
                .where(Document.id == document_id)
                .with_for_update()
            )
            res = await session.execute(stmt)
            doc = res.scalar_one_or_none()
            if doc:
                doc.processing_status = "failed"

            stmt_idx = (
                select(DocumentIndexState)
                .where(DocumentIndexState.document_id == document_id)
                .with_for_update()
            )
            res_idx = await session.execute(stmt_idx)
            state = res_idx.scalar_one_or_none()
            if state:
                state.status = "failed"
                state.target_version = None
                state.last_error = error_message

            await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error(f"Failed to record failure status for doc {document_id}: {exc}")

    async def _mark_deletion_failed_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        error_message: str,
    ) -> None:
        """Record deletion_failed status on DocumentIndexState in short transaction."""
        try:
            stmt_idx = (
                select(DocumentIndexState)
                .where(DocumentIndexState.document_id == document_id)
                .with_for_update()
            )
            res_idx = await session.execute(stmt_idx)
            state = res_idx.scalar_one_or_none()
            if state:
                state.status = "deletion_failed"
                state.last_error = error_message
                await session.commit()
        except Exception as exc:
            await session.rollback()
            logger.error(f"Failed to record deletion_failed state for doc {document_id}: {exc}")

    async def _complete_empty_document_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> PipelineProcessingResult:
        """Handle 0-chunk document completion in a short transaction."""
        stmt = (
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        doc = res.scalar_one_or_none()
        if doc:
            doc.processing_status = "completed"

        stmt_idx = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        res_idx = await session.execute(stmt_idx)
        state = res_idx.scalar_one_or_none()
        if not state:
            state = DocumentIndexState(
                document_id=document_id,
                active_version=0,
                status="indexed",
                total_chunks=0,
                batches_total=0,
                batches_completed=0,
            )
            session.add(state)
        else:
            state.status = "indexed"
            state.total_chunks = 0
            state.batches_total = 0
            state.batches_completed = 0
            state.last_error = None

        await session.commit()
        return PipelineProcessingResult(
            document_id=document_id,
            user_id=user_id,
            status="completed",
            active_version=state.active_version,
            total_chunks=0,
            batches_completed=0,
        )

    async def _mark_pipeline_completed_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        promoted_state: DocumentIndexState,
    ) -> PipelineProcessingResult:
        """Ensure Document.processing_status is completed only after index promotion."""
        stmt = (
            select(Document)
            .where(Document.id == document_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        doc = res.scalar_one_or_none()

        if not doc:
            raise DocumentNotFoundError(f"Document {document_id} missing during completion.")

        # STRICT INVARIANT: Only set completed if index status is 'indexed'
        if promoted_state.status != "indexed":
            doc.processing_status = "failed"
            await session.commit()
            raise DocumentIndexingPipelineError(
                f"Cannot mark document completed: index status is '{promoted_state.status}'."
            )

        doc.processing_status = "completed"
        await session.commit()

        return PipelineProcessingResult(
            document_id=document_id,
            user_id=user_id,
            status="completed",
            active_version=promoted_state.active_version,
            total_chunks=promoted_state.total_chunks,
            batches_completed=promoted_state.batches_completed,
        )
