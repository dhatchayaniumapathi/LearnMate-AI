"""Vector indexing and immutable version management service.

Stage 2, Process 6: Vector Database Integration (Step 5).
"""
import logging
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.schemas.chunk import Chunk, ChunkingResult
from app.services.vector.chroma_client import (
    ChromaClientManager,
    get_chroma_manager,
    validate_collection_for_provider,
)
from app.services.vector.embeddings.base import BaseEmbeddingProvider
from app.services.vector.embeddings.factory import get_embedding_provider

logger = logging.getLogger(__name__)


# ==============================================================================
# Domain Exceptions
# ==============================================================================

class VectorIndexingError(Exception):
    """Base exception for vector indexing operations."""
    pass


class DocumentNotFoundError(VectorIndexingError):
    """Raised when the document does not exist or user does not own it."""
    pass


class IndexingConflictError(VectorIndexingError):
    """Raised when an indexing or deletion job is already running on the document."""
    pass


class StaleCleanupError(VectorIndexingError):
    """Raised when cleaning up an old index version from ChromaDB fails."""
    pass


# ==============================================================================
# Helper Functions
# ==============================================================================

def generate_vector_id(
    document_id: Union[uuid.UUID, str],
    index_version: int,
    chunk_index: int,
) -> str:
    """Generate immutable, deterministic, versioned vector identifier.

    Format: doc_{document_id}_v{index_version}_{chunk_index:04d}
    Example: doc_123e4567-e89b-12d3-a456-426614174000_v1_0001
    """
    return f"doc_{str(document_id)}_v{index_version}_{chunk_index:04d}"


# ==============================================================================
# Vector Indexing Service
# ==============================================================================

class VectorIndexingService:
    """Manages versioned vector indexing, durable progress tracking, and atomic version promotion.

    Guarantees:
    1. Provider-Validated Vector Storage: Enforces collection metadata matches active provider.
    2. Versioned Vector IDs: doc_{document_id}_v{index_version}_{chunk_index:04d}.
    3. Metadata Preservation: Preserves document_id, user_id, chunk_index, index_version, and provenance.
    4. Short Database Transactions: Releases locks and commits before any external embedding API
       or ChromaDB vector operation.
    5. Atomic Version Promotion: Incomplete versions never replace the active version.
       active_version is only updated once all chunks are safely stored in ChromaDB.
    6. Durable Garbage Collection: Old index versions are marked in stale_cleanup_version
       before deletion and cleared only after ChromaDB deletion succeeds.
    7. Concurrency Protection: Uses PostgreSQL row locking to prevent racing indexing or deletion jobs.
    8. User/Document Ownership: Strictly checks document ownership before allowing indexing.
    """

    DEFAULT_BATCH_SIZE: int = 50

    def __init__(
        self,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        chroma_manager: Optional[ChromaClientManager] = None,
        collection_name: Optional[str] = None,
        batch_size: int = DEFAULT_BATCH_SIZE,
    ) -> None:
        self.embedding_provider = embedding_provider or get_embedding_provider()
        self.chroma_manager = chroma_manager or get_chroma_manager()
        self.collection_name = collection_name or settings.CHROMA_COLLECTION_NAME
        self.batch_size = max(1, batch_size)

    async def _get_or_create_index_state_locked(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> Tuple[Document, DocumentIndexState]:
        """Verify document ownership and return locked Document and DocumentIndexState rows."""
        # 1. Lock Document row to serialize concurrent initialization
        doc_stmt = (
            select(Document)
            .where(Document.id == document_id, Document.user_id == user_id)
            .with_for_update()
        )
        doc_res = await session.execute(doc_stmt)
        doc = doc_res.scalar_one_or_none()
        if not doc:
            raise DocumentNotFoundError(
                f"Document {document_id} not found or not owned by user {user_id}."
            )

        # 2. Check if DocumentIndexState exists with row lock
        state_stmt = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        state_res = await session.execute(state_stmt)
        state = state_res.scalar_one_or_none()

        if state is None:
            # Historical document backfill: active_version = 0, status = "idle"
            state = DocumentIndexState(
                document_id=document_id,
                active_version=0,
                target_version=None,
                stale_cleanup_version=None,
                status="idle",
                total_chunks=0,
                batches_total=0,
                batches_completed=0,
                last_error=None,
            )
            session.add(state)
            await session.flush()

        return doc, state

    async def prepare_indexing(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        total_chunks: int,
    ) -> Tuple[int, int]:
        """Phase 1: Acquire lock, validate state, transition to 'indexing', and commit immediately.

        Returns:
            Tuple[int, int]: (target_version, batches_total)

        Raises:
            DocumentNotFoundError: If document does not exist or user is unauthorized.
            IndexingConflictError: If document is currently indexing or deleting.
        """
        doc, state = await self._get_or_create_index_state_locked(session, document_id, user_id)

        # Concurrency & State Guard
        if state.status in ("deleting", "deletion_failed"):
            raise IndexingConflictError(
                f"Cannot index document {document_id}: document deletion is in progress (status '{state.status}')."
            )

        if state.status == "indexing":
            raise IndexingConflictError(
                f"Cannot index document {document_id}: an indexing job is already in progress."
            )

        target_version = state.active_version + 1
        batches_total = (
            (total_chunks + self.batch_size - 1) // self.batch_size
            if total_chunks > 0
            else 0
        )

        state.target_version = target_version
        state.status = "indexing"
        state.total_chunks = total_chunks
        state.batches_total = batches_total
        state.batches_completed = 0
        state.last_error = None

        # Explicitly commit Phase 1 to release row lock before external API / vector operations
        await session.commit()
        logger.info(
            f"Indexing prepared for doc {document_id} (target_version={target_version}, total_chunks={total_chunks})"
        )
        return target_version, batches_total

    async def _update_progress_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        batches_completed: int,
    ) -> None:
        """Update batches_completed in a short, dedicated database transaction."""
        stmt = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
        )
        res = await session.execute(stmt)
        state = res.scalar_one_or_none()
        if state and state.status == "indexing":
            state.batches_completed = batches_completed
            await session.commit()

    async def _rollback_target_version_from_chroma(
        self,
        collection: Any,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        target_version: int,
    ) -> None:
        """Safely delete uncommitted target version vectors from ChromaDB."""
        try:
            collection.delete(
                where={
                    "$and": [
                        {"document_id": str(document_id)},
                        {"user_id": str(user_id)},
                        {"index_version": target_version},
                    ]
                }
            )
            logger.info(
                f"Cleaned up target version {target_version} vectors for doc {document_id} from ChromaDB."
            )
        except Exception as exc:
            logger.error(
                f"Failed to delete target version {target_version} from ChromaDB for doc {document_id}: {exc}"
            )

    async def _record_failure_short_tx(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        error_message: str,
    ) -> None:
        """Record failed indexing status in a short database transaction without touching active_version."""
        try:
            stmt = (
                select(DocumentIndexState)
                .where(DocumentIndexState.document_id == document_id)
                .with_for_update()
            )
            res = await session.execute(stmt)
            state = res.scalar_one_or_none()
            if state and state.status == "indexing":
                state.status = "failed"
                state.target_version = None
                state.last_error = error_message
                await session.commit()
                logger.info(f"Recorded failed indexing state for doc {document_id}: {error_message}")
        except Exception as db_exc:
            await session.rollback()
            logger.error(f"Failed to record failure state for doc {document_id}: {db_exc}")

    async def cleanup_stale_version(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        stale_version: Optional[int] = None,
        collection: Optional[Any] = None,
    ) -> bool:
        """Delete a stale index version from ChromaDB and clear the durable cleanup state.

        Guarantees:
        - Scoped strictly to both document_id and user_id.
        - Idempotent and crash-resilient: if ChromaDB deletion fails, durable state remains in DB.
        """
        col = collection or self.chroma_manager.get_validated_collection_for_provider(
            provider=self.embedding_provider,
            collection_name=self.collection_name,
        )

        # 1. Determine stale version to clean if not passed
        ver_to_clean = stale_version
        if ver_to_clean is None:
            stmt = select(DocumentIndexState.stale_cleanup_version).where(
                DocumentIndexState.document_id == document_id
            )
            res = await session.execute(stmt)
            ver_to_clean = res.scalar_one_or_none()

        if not ver_to_clean or ver_to_clean <= 0:
            return False

        # 2. Delete old version from ChromaDB
        try:
            col.delete(
                where={
                    "$and": [
                        {"document_id": str(document_id)},
                        {"user_id": str(user_id)},
                        {"index_version": ver_to_clean},
                    ]
                }
            )
            logger.info(
                f"Successfully deleted stale version {ver_to_clean} for doc {document_id} from ChromaDB."
            )
        except Exception as exc:
            logger.warning(
                f"Failed to delete stale version {ver_to_clean} for doc {document_id} from ChromaDB: {exc}. "
                "Durable cleanup state will be retained for reconciliation."
            )
            return False

        # 3. Short transaction: Clear durable stale_cleanup_version
        stmt = (
            select(DocumentIndexState)
            .where(DocumentIndexState.document_id == document_id)
            .with_for_update()
        )
        res = await session.execute(stmt)
        state = res.scalar_one_or_none()
        if state and state.stale_cleanup_version == ver_to_clean:
            state.stale_cleanup_version = None
            await session.commit()
            logger.info(
                f"Cleared stale_cleanup_version for doc {document_id} (cleaned version {ver_to_clean})."
            )

        return True

    async def index_document(
        self,
        session: AsyncSession,
        document_id: uuid.UUID,
        user_id: uuid.UUID,
        chunks: Union[Sequence[Chunk], ChunkingResult],
    ) -> DocumentIndexState:
        """Execute full versioned vector indexing workflow for document chunks.

        Steps:
        1. Validate ownership & initiate state transition to 'indexing' (Phase 1, commit).
        2. Validate ChromaDB collection metadata against active embedding provider.
        3. Partition chunks into batches, generate embeddings, and upsert vectors (Phase 2, outside DB tx).
        4. Promote active_version atomically in a short transaction (Phase 3, commit).
        5. Clean up old version from ChromaDB and clear durable state (Phase 4).
        6. On failure: delete partial target_version vectors and record 'failed' status (Phase 5).
        """
        chunk_list: List[Chunk] = (
            chunks.chunks if isinstance(chunks, ChunkingResult) else list(chunks)
        )
        total_chunks = len(chunk_list)

        # ----------------------------------------------------------------------
        # Phase 1: Prepare Indexing & Lock Guard (Short Transaction)
        # ----------------------------------------------------------------------
        target_version, batches_total = await self.prepare_indexing(
            session=session,
            document_id=document_id,
            user_id=user_id,
            total_chunks=total_chunks,
        )

        # ----------------------------------------------------------------------
        # Phase 2: Embeddings & ChromaDB Upsert (Outside DB Transaction)
        # ----------------------------------------------------------------------
        try:
            collection = self.chroma_manager.get_validated_collection_for_provider(
                provider=self.embedding_provider,
                collection_name=self.collection_name,
            )
        except Exception as exc:
            await self._record_failure_short_tx(session, document_id, str(exc))
            raise

        try:
            batches_completed = 0
            if total_chunks > 0:
                for batch_idx in range(0, total_chunks, self.batch_size):
                    chunk_slice = chunk_list[batch_idx : batch_idx + self.batch_size]
                    texts = [c.text for c in chunk_slice]

                    # 1. Generate embeddings using configured provider
                    embeddings = await self.embedding_provider.embed_documents(texts)

                    # 2. Build versioned vector IDs and metadata
                    vector_ids: List[str] = []
                    metadatas: List[Dict[str, Any]] = []

                    for chunk in chunk_slice:
                        v_id = generate_vector_id(
                            document_id=document_id,
                            index_version=target_version,
                            chunk_index=chunk.metadata.chunk_index,
                        )
                        vector_ids.append(v_id)

                        meta = chunk.metadata.to_chroma_metadata()
                        meta["document_id"] = str(document_id)
                        meta["user_id"] = str(user_id)
                        meta["index_version"] = target_version
                        meta["chunk_index"] = chunk.metadata.chunk_index
                        metadatas.append(meta)

                    # 3. Idempotent upsert into ChromaDB
                    collection.upsert(
                        ids=vector_ids,
                        embeddings=embeddings,
                        documents=texts,
                        metadatas=metadatas,
                    )

                    # 4. Progress update in short transaction
                    batches_completed += 1
                    await self._update_progress_short_tx(
                        session=session,
                        document_id=document_id,
                        batches_completed=batches_completed,
                    )

            # ------------------------------------------------------------------
            # Phase 3: Version Promotion (Short Database Transaction)
            # ------------------------------------------------------------------
            stmt = (
                select(DocumentIndexState)
                .where(DocumentIndexState.document_id == document_id)
                .with_for_update()
            )
            res = await session.execute(stmt)
            state = res.scalar_one_or_none()

            if not state:
                raise VectorIndexingError(
                    f"DocumentIndexState row missing for doc {document_id} during promotion."
                )

            # Check if document was marked for deletion during indexing
            if state.status in ("deleting", "deletion_failed"):
                await self._rollback_target_version_from_chroma(
                    collection=collection,
                    document_id=document_id,
                    user_id=user_id,
                    target_version=target_version,
                )
                await session.commit()
                raise IndexingConflictError(
                    f"Document {document_id} was marked for deletion during indexing."
                )

            old_version = state.active_version
            state.active_version = target_version
            state.target_version = None
            state.status = "indexed"
            state.last_error = None
            if old_version > 0:
                state.stale_cleanup_version = old_version

            await session.commit()
            logger.info(
                f"Successfully promoted doc {document_id} to active_version {target_version}."
            )

            # ------------------------------------------------------------------
            # Phase 4: Stale Version Cleanup (Outside DB Transaction)
            # ------------------------------------------------------------------
            if old_version > 0:
                await self.cleanup_stale_version(
                    session=session,
                    document_id=document_id,
                    user_id=user_id,
                    stale_version=old_version,
                    collection=collection,
                )

            return state

        except Exception as exc:
            # ------------------------------------------------------------------
            # Phase 5: Error Handling & Target Version Rollback
            # ------------------------------------------------------------------
            logger.error(
                f"Indexing failed for doc {document_id} at target_version {target_version}: {exc}"
            )
            # 1. Rollback partial target_version vectors from ChromaDB
            await self._rollback_target_version_from_chroma(
                collection=collection,
                document_id=document_id,
                user_id=user_id,
                target_version=target_version,
            )

            # 2. Record failure status without touching active_version
            await self._record_failure_short_tx(
                session=session,
                document_id=document_id,
                error_message=str(exc),
            )
            raise
