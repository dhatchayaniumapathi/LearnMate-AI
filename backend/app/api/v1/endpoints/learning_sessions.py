"""API endpoints for persistent AI Tutor Learning Sessions & Conversation History.

Phase 5.4: Learning Sessions & Conversation History.
"""
import logging
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.learning_session import (
    LearningSessionCreateRequest,
    LearningSessionDeleteResponse,
    LearningSessionDetailResponse,
    LearningSessionListResponse,
    LearningSessionMessageCreateRequest,
    LearningSessionTurnResponse,
    LearningSessionUpdateRequest,
)
from app.services.assistant.exceptions import (
    AssistantAPIError,
    AssistantAuthenticationError,
    AssistantDocumentNotFoundError,
    AssistantError,
    AssistantGenerationError,
    AssistantMissingAPIKeyError,
    AssistantRateLimitError,
    AssistantSafetyBlockError,
    AssistantServiceUnavailableError,
)
from app.services.learning_session_service import (
    LearningSessionConflictError,
    LearningSessionNotFoundError,
    LearningSessionService,
    LearningSessionServiceError,
)
from app.services.tutor_service import TutorInvalidQuestionError, TutorServiceError
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "",
    response_model=LearningSessionDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Learning Session",
    description="Create a persistent conversational learning session for the authenticated student.",
)
async def create_learning_session(
    request: LearningSessionCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningSessionDetailResponse:
    """Create a new learning session and validate ownership of any scoped document_ids."""
    service = LearningSessionService()
    try:
        return await service.create_session(
            session=db,
            user_id=current_user.id,
            data=request,
        )
    except AssistantDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more specified documents were not found or access is denied.",
        ) from exc


@router.get(
    "",
    response_model=LearningSessionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Learning Sessions",
    description="Retrieve paginated learning sessions owned by the authenticated student.",
)
async def list_learning_sessions(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of sessions to return (1 to 100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> LearningSessionListResponse:
    """List learning sessions belonging strictly to current_user."""
    service = LearningSessionService()
    sessions, total = await service.list_sessions(
        session=db,
        user_id=current_user.id,
        limit=limit,
        offset=offset,
    )
    return LearningSessionListResponse(
        sessions=sessions,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{session_id}",
    response_model=LearningSessionDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Learning Session",
    description="Retrieve a user-owned learning session and its chronological message history.",
)
async def get_learning_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningSessionDetailResponse:
    """Retrieve session metadata and ordered messages strictly scoped to user_id."""
    service = LearningSessionService()
    try:
        return await service.get_session(
            session=db,
            user_id=current_user.id,
            session_id=session_id,
        )
    except LearningSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning session not found.",
        ) from exc


@router.patch(
    "/{session_id}",
    response_model=LearningSessionDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Learning Session",
    description="Update title, topic, or document scope on a user-owned learning session.",
)
async def update_learning_session(
    session_id: uuid.UUID,
    request: LearningSessionUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningSessionDetailResponse:
    """Update metadata on a user-owned learning session."""
    service = LearningSessionService()
    try:
        return await service.update_session(
            session=db,
            user_id=current_user.id,
            session_id=session_id,
            data=request,
        )
    except LearningSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning session not found.",
        ) from exc
    except AssistantDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more specified documents were not found or access is denied.",
        ) from exc


@router.post(
    "/{session_id}/messages",
    response_model=LearningSessionTurnResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Send Message in Learning Session",
    description=(
        "Continue a personalized tutoring conversation inside a session, passing bounded "
        "prior history to Gemini and persisting both the student question and tutor response."
    ),
)
async def send_session_message(
    session_id: uuid.UUID,
    request: LearningSessionMessageCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningSessionTurnResponse:
    """Append a conversational tutoring turn using RAG, learning profile, and history."""
    service = LearningSessionService()
    try:
        return await service.send_message(
            session=db,
            user_id=current_user.id,
            session_id=session_id,
            data=request,
        )
    except LearningSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning session not found.",
        ) from exc
    except AssistantDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more specified documents were not found or access is denied.",
        ) from exc
    except LearningSessionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except TutorInvalidQuestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("Learning session message requested but Gemini API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Tutor service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini authentication failure during session message: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Tutor upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini rate limit exceeded during session message: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Tutor rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini session reply blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini service unavailable during session message: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Tutor service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error during session message: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate personalized tutor response.",
        ) from exc
    except (AssistantError, TutorServiceError, LearningSessionServiceError) as exc:
        logger.error(f"Unhandled session message error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your message.",
        ) from exc


@router.delete(
    "/{session_id}",
    response_model=LearningSessionDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Learning Session",
    description="Delete a user-owned learning session along with all its stored messages.",
)
async def delete_learning_session(
    session_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningSessionDeleteResponse:
    """Delete a learning session owned by current_user."""
    service = LearningSessionService()
    try:
        await service.delete_session(
            session=db,
            user_id=current_user.id,
            session_id=session_id,
        )
        return LearningSessionDeleteResponse(
            message="Learning session deleted successfully.",
            id=session_id,
        )
    except LearningSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning session not found.",
        ) from exc
