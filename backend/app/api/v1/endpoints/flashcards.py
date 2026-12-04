"""AI Flashcard Generator and review tracking API endpoints.

Phase 4.3: AI Flashcard Generator.
"""
import logging
import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.flashcard import (
    DueFlashcardsResponse,
    FlashcardDifficulty,
    FlashcardGenerateRequest,
    FlashcardProgressResponse,
    FlashcardResponse,
    FlashcardReviewRequest,
    FlashcardSetDeleteResponse,
    FlashcardSetListResponse,
    FlashcardSetResponse,
    FlashcardSetSummaryResponse,
    FlashcardType,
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
from app.services.flashcard_service import (
    FlashcardDocumentNotFoundError,
    FlashcardInsufficientContextError,
    FlashcardNotFoundError,
    FlashcardService,
    FlashcardServiceError,
    FlashcardSetNotFoundError,
)
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/generate",
    response_model=FlashcardSetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Flashcard Set",
    description=(
        "Generate a grounded flashcard set (question_answer, term_definition, or concept_example) "
        "from an uploaded document, a topic across the user's documents, or both."
    ),
)
async def generate_flashcards(
    request: FlashcardGenerateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardSetResponse:
    """Generate and persist a grounded flashcard set for the authenticated user."""
    try:
        flashcard_service = FlashcardService()
        flashcard_set = await flashcard_service.generate_flashcard_set(
            session=db,
            user_id=current_user.id,
            card_type=request.card_type,
            difficulty=request.difficulty,
            num_cards=request.num_cards,
            document_id=request.document_id,
            topic=request.topic,
            title=request.title,
            top_k=request.top_k,
        )
        return FlashcardSetResponse.model_validate(flashcard_set)
    except FlashcardDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access is denied.",
        ) from exc
    except FlashcardInsufficientContextError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("Flashcard generation requested but Gemini API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Flashcard service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini API authentication failure during flashcard generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Flashcard upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini API rate limit exceeded during flashcard generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Flashcard rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini flashcard generation blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini upstream service unavailable during flashcard generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Flashcard service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error during flashcard generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate flashcards from AI service.",
        ) from exc
    except (AssistantError, FlashcardServiceError) as exc:
        logger.error(f"Unhandled flashcard generation error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while generating flashcards.",
        ) from exc


@router.get(
    "",
    response_model=FlashcardSetListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Flashcard Sets",
    description="Retrieve paginated flashcard sets owned by the authenticated user.",
)
async def list_flashcard_sets(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional filter by source document ID",
    ),
    card_type: Optional[FlashcardType] = Query(
        default=None,
        description="Optional filter by flashcard format",
    ),
    difficulty: Optional[FlashcardDifficulty] = Query(
        default=None,
        description="Optional filter by difficulty level",
    ),
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of sets to return (1 to 100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> FlashcardSetListResponse:
    """List flashcard sets strictly owned by current_user."""
    flashcard_service = FlashcardService()
    sets, total = await flashcard_service.list_flashcard_sets(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
        card_type=card_type,
        difficulty=difficulty,
        limit=limit,
        offset=offset,
    )
    return FlashcardSetListResponse(
        flashcard_sets=[FlashcardSetSummaryResponse.model_validate(s) for s in sets],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/due",
    response_model=DueFlashcardsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Due Flashcards (SM-2 Queue)",
    description=(
        "Retrieve flashcards currently due for SM-2 spaced repetition review "
        "(overdue scheduled cards first, followed by unscheduled/new cards)."
    ),
)
async def get_due_flashcards(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    set_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional filter by flashcard set ID",
    ),
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional filter by source document ID",
    ),
    limit: int = Query(
        default=50,
        ge=1,
        le=200,
        description="Maximum number of due flashcards to return (1 to 200)",
    ),
    include_new: bool = Query(
        default=True,
        description="Include never-reviewed ('new') cards in the due queue",
    ),
) -> DueFlashcardsResponse:
    """List due flashcards strictly owned by current_user."""
    flashcard_service = FlashcardService()
    try:
        return await flashcard_service.get_due_flashcards(
            session=db,
            user_id=current_user.id,
            set_id=set_id,
            document_id=document_id,
            limit=limit,
            include_new=include_new,
        )
    except FlashcardSetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flashcard set not found.",
        ) from exc
    except FlashcardDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access is denied.",
        ) from exc


@router.get(
    "/{set_id}/progress",
    response_model=FlashcardProgressResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Flashcard Set Progress",
    description="Retrieve card mastery breakdown and completion percentage for a flashcard set.",
)
async def get_flashcard_progress(
    set_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardProgressResponse:
    """Calculate review progress metrics for a user-owned flashcard set."""
    flashcard_service = FlashcardService()
    try:
        return await flashcard_service.get_progress(
            session=db,
            user_id=current_user.id,
            set_id=set_id,
        )
    except FlashcardSetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flashcard set not found.",
        ) from exc


@router.get(
    "/{set_id}",
    response_model=FlashcardSetResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Flashcard Set",
    description="Retrieve a user-owned flashcard set with its ordered cards and review tracking.",
)
async def get_flashcard_set(
    set_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardSetResponse:
    """Retrieve a single flashcard set strictly scoped to user_id."""
    flashcard_service = FlashcardService()
    try:
        flashcard_set = await flashcard_service.get_flashcard_set(
            session=db,
            user_id=current_user.id,
            set_id=set_id,
        )
        return FlashcardSetResponse.model_validate(flashcard_set)
    except FlashcardSetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flashcard set not found.",
        ) from exc


@router.patch(
    "/{set_id}/cards/{card_id}/review",
    response_model=FlashcardResponse,
    status_code=status.HTTP_200_OK,
    summary="Review Flashcard (SM-2)",
    description=(
        "Submit an SM-2 quality score (0-5) to schedule the next review interval and "
        "update mastery status, or supply a legacy status update."
    ),
)
async def review_flashcard(
    set_id: uuid.UUID,
    card_id: uuid.UUID,
    request: FlashcardReviewRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardResponse:
    """Record an SM-2 review or legacy status transition for the authenticated user."""
    flashcard_service = FlashcardService()
    try:
        card = await flashcard_service.review_card(
            session=db,
            user_id=current_user.id,
            set_id=set_id,
            card_id=card_id,
            quality=request.quality,
            status=request.status,
        )
        return FlashcardResponse.model_validate(card)
    except (FlashcardSetNotFoundError, FlashcardNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


@router.delete(
    "/{set_id}",
    response_model=FlashcardSetDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Flashcard Set",
    description="Delete a user-owned flashcard set along with all its flashcards and review records.",
)
async def delete_flashcard_set(
    set_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardSetDeleteResponse:
    """Delete a flashcard set owned by the authenticated user."""
    flashcard_service = FlashcardService()
    try:
        await flashcard_service.delete_flashcard_set(
            session=db,
            user_id=current_user.id,
            set_id=set_id,
        )
        return FlashcardSetDeleteResponse(
            message="Flashcard set deleted successfully.",
            id=set_id,
        )
    except FlashcardSetNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Flashcard set not found.",
        ) from exc
