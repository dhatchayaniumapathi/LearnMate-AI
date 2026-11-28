"""Semantic search and retrieval API endpoints."""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.search import SearchRequest, SearchResponse
from app.services.vector.search_service import SemanticSearchService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "",
    response_model=SearchResponse,
    status_code=status.HTTP_200_OK,
    summary="Semantic Document Search",
    description="Search active indexed document chunks for the authenticated user using vector similarity.",
)
async def semantic_search(
    request: SearchRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> SearchResponse:
    """Execute semantic similarity search strictly scoped to the authenticated user.

    Security Guarantees:
    1. Authenticated Scope: user_id is derived strictly from verified JWT credentials (never from request body).
    2. Version Isolation: Only chunks from active document index versions are retrieved.
    3. Privacy Guard: Internal server storage paths and secrets are never returned.
    """
    search_service = SemanticSearchService()
    results = await search_service.search(
        session=db,
        user_id=current_user.id,
        query=request.query,
        top_k=request.top_k,
        similarity_threshold=request.similarity_threshold,
        document_ids=request.document_ids,
    )

    return SearchResponse(
        query=request.query,
        total_results=len(results),
        results=results,
    )
