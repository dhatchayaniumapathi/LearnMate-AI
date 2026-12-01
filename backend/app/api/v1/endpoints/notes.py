"""AI Notes Generator API endpoints.

Phase 4.1: AI Notes Generator.
"""
import logging
import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.note import (
    NoteDeleteResponse,
    NoteGenerateRequest,
    NoteListResponse,
    NoteResponse,
    NoteType,
)
from app.services.assistant.exceptions import (
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRateLimitError,
    AssistantSafetyBlockError,
    AssistantServiceUnavailableError,
)
from app.services.notes_service import (
    NoteDocumentNotFoundError,
    NoteInsufficientContextError,
    NoteNotFoundError,
    NotesService,
    NotesServiceError,
)
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/generate",
    response_model=NoteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Study Notes",
    description=(
        "Generate structured study notes (quick_summary, detailed_notes, topic_wise, or "
        "revision_notes) from a user-owned indexed document and save them to the database."
    ),
)
async def generate_notes(
    request: NoteGenerateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NoteResponse:
    """Generate and persist AI study notes grounded in the user's document."""
    try:
        notes_service = NotesService()
        note = await notes_service.generate_note(
            session=db,
            user_id=current_user.id,
            document_id=request.document_id,
            note_type=request.note_type,
            topic=request.topic,
            title=request.title,
            top_k=request.top_k,
        )
        return NoteResponse.model_validate(note)
    except NoteDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access is denied.",
        ) from exc
    except NoteInsufficientContextError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("Notes generation requested but Gemini API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Notes service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini API authentication failure during notes generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Notes upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini API rate limit exceeded during notes generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Notes rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini notes generation blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini upstream service unavailable during notes generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Notes service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error during notes generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate notes from AI service.",
        ) from exc
    except (AssistantError, NotesServiceError) as exc:
        logger.error(f"Unhandled notes generation error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while generating notes.",
        ) from exc


@router.get(
    "",
    response_model=NoteListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Notes",
    description="Retrieve paginated study notes owned by the authenticated user.",
)
async def list_notes(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional document ID to filter notes by source document",
    ),
    note_type: Optional[NoteType] = Query(
        default=None,
        description="Optional note type filter",
    ),
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of notes to return (1 to 100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> NoteListResponse:
    """List persisted study notes strictly belonging to current_user."""
    notes_service = NotesService()
    notes, total = await notes_service.list_notes(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
        note_type=note_type,
        limit=limit,
        offset=offset,
    )
    return NoteListResponse(
        notes=[NoteResponse.model_validate(n) for n in notes],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{note_id}",
    response_model=NoteResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Note Details",
    description="Retrieve a specific study note owned by the authenticated user.",
)
async def get_note(
    note_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NoteResponse:
    """Retrieve a single note strictly scoped to the authenticated user."""
    notes_service = NotesService()
    try:
        note = await notes_service.get_note(
            session=db,
            user_id=current_user.id,
            note_id=note_id,
        )
        return NoteResponse.model_validate(note)
    except NoteNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found.",
        ) from exc


@router.delete(
    "/{note_id}",
    response_model=NoteDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Note",
    description="Delete a specific study note owned by the authenticated user.",
)
async def delete_note(
    note_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NoteDeleteResponse:
    """Delete a note owned by the authenticated user."""
    notes_service = NotesService()
    try:
        await notes_service.delete_note(
            session=db,
            user_id=current_user.id,
            note_id=note_id,
        )
        return NoteDeleteResponse(
            message="Note deleted successfully.",
            id=note_id,
        )
    except NoteNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Note not found.",
        ) from exc
