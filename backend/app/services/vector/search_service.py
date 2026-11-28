"""Semantic search and retrieval service with active-version and user isolation.

Stage 2, Process 6: Vector Database Integration (Step 6).
"""
import logging
import uuid
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.schemas.search import SearchResultChunk
from app.services.vector.chroma_client import (
    ChromaClientManager,
    get_chroma_manager,
)
from app.services.vector.embeddings.base import BaseEmbeddingProvider
from app.services.vector.embeddings.factory import get_embedding_provider

logger = logging.getLogger(__name__)


class SemanticSearchError(Exception):
    """Base exception for semantic search and retrieval operations."""
    pass


class SemanticSearchService:
    """Performs semantic similarity search across user-owned, active document index versions.

    Guarantees:
    1. User Isolation: Searches strictly vectors matching the authenticated user's ID.
    2. Version Isolation: Only queries vectors belonging to active document index versions.
       Stale and incomplete target versions are excluded.
    3. Document Scoping: Supports optional filtering to specific document IDs.
    4. Safe Provenance: Returns citation metadata and original filenames, never exposing
       internal server filesystem paths or secrets.
    5. Provider Metadata Validation: Asserts collection metadata matches the active embedding
       provider before executing vector queries.
    6. LLM Layer Decoupling: Returns structured chunks without prompt generation or completion logic.
    """

    DEFAULT_TOP_K: int = 5

    def __init__(
        self,
        embedding_provider: Optional[BaseEmbeddingProvider] = None,
        chroma_manager: Optional[ChromaClientManager] = None,
        collection_name: Optional[str] = None,
    ) -> None:
        self.embedding_provider = embedding_provider or get_embedding_provider()
        self.chroma_manager = chroma_manager or get_chroma_manager()
        self.collection_name = collection_name or settings.CHROMA_COLLECTION_NAME

    async def search(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        similarity_threshold: Optional[float] = None,
        document_ids: Optional[Sequence[uuid.UUID]] = None,
    ) -> List[SearchResultChunk]:
        """Execute semantic search across the authenticated user's active document index versions.

        Parameters:
            session: Active database session for document state lookups.
            user_id: Authenticated user identifier (strictly derived from security context).
            query: User search text query.
            top_k: Maximum number of relevant chunks to retrieve.
            similarity_threshold: Optional minimum cosine similarity score [-1.0, 1.0].
            document_ids: Optional list of document IDs to restrict search scope.

        Returns:
            List[SearchResultChunk]: Ranked list of relevant chunks matching search criteria.
        """
        # 1. Clean query validation
        clean_query = (query or "").strip()
        if not clean_query:
            logger.debug(f"Empty search query received for user {user_id}; returning empty results.")
            return []

        # 2. Retrieve user's active, indexed documents from PostgreSQL
        doc_stmt = (
            select(
                Document.id,
                Document.original_filename,
                DocumentIndexState.active_version,
            )
            .join(DocumentIndexState, Document.id == DocumentIndexState.document_id)
            .where(
                Document.user_id == user_id,
                DocumentIndexState.active_version > 0,
                DocumentIndexState.status == "indexed",
            )
        )
        if document_ids:
            doc_stmt = doc_stmt.where(Document.id.in_(document_ids))

        res = await session.execute(doc_stmt)
        active_docs: Dict[uuid.UUID, Dict[str, Any]] = {
            row[0]: {"filename": row[1], "active_version": row[2]}
            for row in res.all()
        }

        # If user has no active indexed documents matching the criteria, return fast
        if not active_docs:
            logger.info(
                f"No active indexed documents found for user {user_id} (filter: {document_ids}). "
                "Skipping vector query."
            )
            return []

        # 3. Acquire and validate ChromaDB collection against the active embedding provider
        collection = self.chroma_manager.get_validated_collection_for_provider(
            provider=self.embedding_provider,
            collection_name=self.collection_name,
        )

        # 4. Construct ChromaDB metadata filter enforcing user_id AND active_version per document
        if len(active_docs) == 1:
            doc_id, info = next(iter(active_docs.items()))
            where_filter: Dict[str, Any] = {
                "$and": [
                    {"user_id": str(user_id)},
                    {"document_id": str(doc_id)},
                    {"index_version": info["active_version"]},
                ]
            }
        else:
            doc_or_conditions = [
                {
                    "$and": [
                        {"document_id": str(doc_id)},
                        {"index_version": info["active_version"]},
                    ]
                }
                for doc_id, info in active_docs.items()
            ]
            where_filter = {
                "$and": [
                    {"user_id": str(user_id)},
                    {"$or": doc_or_conditions},
                ]
            }

        # 5. Generate query embedding using provider's embed_query (RETRIEVAL_QUERY task type)
        query_vector = await self.embedding_provider.embed_query(clean_query)

        # 6. Query ChromaDB collection
        total_vectors = collection.count()
        if total_vectors == 0:
            return []

        n_results = max(1, min(top_k, total_vectors))

        query_res = collection.query(
            query_embeddings=[query_vector],
            n_results=n_results,
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        # 7. Process, verify, and rank matching chunks
        matched_chunks: List[SearchResultChunk] = []

        ids_list = query_res.get("ids", [[]])[0]
        docs_list = query_res.get("documents", [[]])[0]
        metas_list = query_res.get("metadatas", [[]])[0]
        dists_list = query_res.get("distances", [[]])[0]

        for v_id, text, meta, dist in zip(ids_list, docs_list, metas_list, dists_list):
            if not meta:
                continue

            # Defense-in-depth: Strict user isolation check
            meta_user_id = str(meta.get("user_id", ""))
            if meta_user_id != str(user_id):
                logger.warning(
                    f"Cross-user vector detected and rejected in search: expected {user_id}, got {meta_user_id}."
                )
                continue

            # Defense-in-depth: Active version verification
            try:
                meta_doc_id = uuid.UUID(str(meta.get("document_id")))
            except (ValueError, TypeError):
                continue

            if meta_doc_id not in active_docs:
                continue

            expected_version = active_docs[meta_doc_id]["active_version"]
            stored_version = meta.get("index_version")
            if stored_version != expected_version:
                logger.warning(
                    f"Stale vector version {stored_version} detected for doc {meta_doc_id}; "
                    f"active is {expected_version}. Skipping."
                )
                continue

            # Calculate cosine similarity score (similarity = 1.0 - distance)
            distance_val = float(dist)
            similarity_score = round(1.0 - distance_val, 4)

            # Apply similarity threshold filter
            if similarity_threshold is not None and similarity_score < similarity_threshold:
                continue

            filename = (
                active_docs[meta_doc_id]["filename"]
                or str(meta.get("source_filename", "document"))
            )

            chunk = SearchResultChunk(
                chunk_id=str(meta.get("chunk_id", v_id)),
                document_id=meta_doc_id,
                filename=filename,
                text=text,
                similarity_score=similarity_score,
                distance=round(distance_val, 6),
                index_version=int(stored_version),
                chunk_index=int(meta.get("chunk_index", 1)),
                source_file_type=str(meta.get("source_file_type", "pdf")),
                unit_type=str(meta.get("unit_type", "page")),
                start_page=meta.get("start_page"),
                end_page=meta.get("end_page"),
                slide_number=meta.get("slide_number"),
                section_heading=meta.get("section_heading"),
                token_count=meta.get("token_count"),
                word_count=meta.get("word_count"),
                character_count=meta.get("character_count"),
            )
            matched_chunks.append(chunk)

        # Sort results by similarity score descending (highest relevance first)
        matched_chunks.sort(key=lambda c: c.similarity_score, reverse=True)
        return matched_chunks[:top_k]
