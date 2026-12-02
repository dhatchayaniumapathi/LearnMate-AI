"""Adaptive Learning & Weak Topic Detection API endpoints.

Phase 5.3: Adaptive Learning & Weak Topic Detection.
"""
import logging
import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.adaptive import (
    AdaptiveOverviewResponse,
    AdaptivePracticeFlashcardsRequest,
    AdaptivePracticeQuizRequest,
    WeakTopicsResponse,
)
from app.schemas.flashcard import FlashcardSetResponse
from app.schemas.quiz import QuizResponse
from app.services.adaptive_service import (
    AdaptiveLearningService,
    AdaptiveNoTargetTopicError,
    AdaptiveServiceError,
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
    FlashcardServiceError,
)
from app.services.quiz_generation_service import (
    QuizDocumentNotFoundError,
    QuizInsufficientContextError,
    QuizServiceError,
)
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


def _map_practice_generation_exception(exc: Exception) -> HTTPException:
    """Translate domain and upstream AI exceptions into consistent HTTP status responses."""
    if isinstance(exc, (QuizDocumentNotFoundError, FlashcardDocumentNotFoundError)):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access is denied.",
        )
    if isinstance(
        exc,
        (
            AdaptiveNoTargetTopicError,
            QuizInsufficientContextError,
            FlashcardInsufficientContextError,
        ),
    ):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    if isinstance(exc, (AssistantMissingAPIKeyError, MissingAPIKeyError)):
        logger.error("Adaptive practice requested but Gemini API key is not configured.")
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Adaptive AI service is not configured.",
        )
    if isinstance(exc, AssistantAuthenticationError):
        logger.error(f"Gemini authentication failure during adaptive practice: {exc}")
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Adaptive AI upstream authentication failed.",
        )
    if isinstance(exc, AssistantRateLimitError):
        logger.warning(f"Gemini rate limit exceeded during adaptive practice: {exc}")
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Adaptive AI rate limit reached. Please try again shortly.",
        )
    if isinstance(exc, AssistantSafetyBlockError):
        logger.warning(f"Gemini adaptive generation blocked by safety filters: {exc}")
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        )
    if isinstance(exc, AssistantServiceUnavailableError):
        logger.error(f"Gemini service unavailable during adaptive practice: {exc}")
        return HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Adaptive AI service is temporarily unavailable. Please try again later.",
        )
    if isinstance(exc, (AssistantGenerationError, AssistantAPIError)):
        logger.error(f"Gemini generation error during adaptive practice: {exc}")
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate adaptive practice material.",
        )
    logger.error(f"Unhandled adaptive practice error: {exc}")
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="An error occurred while generating adaptive practice.",
    )


@router.get(
    "/weak-topics",
    response_model=WeakTopicsResponse,
    status_code=status.HTTP_200_OK,
    summary="Detect Weak Topics",
    description=(
        "Analyze the authenticated student's quiz attempts and flashcard reviews to "
        "identify and rank weak topics deterministically."
    ),
)
async def get_weak_topics(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional document ID filter",
    ),
    min_weakness_score: float = Query(
        default=0.2,
        ge=0.0,
        le=1.0,
        description="Minimum composite weakness score threshold (0.0 to 1.0)",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=50,
        description="Maximum number of ranked weak topics to return (1 to 50)",
    ),
) -> WeakTopicsResponse:
    """Return ranked weak/moderate topics strictly scoped to current_user.id."""
    service = AdaptiveLearningService()
    return await service.get_weak_topics(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
        min_weakness_score=min_weakness_score,
        limit=limit,
    )


@router.get(
    "/overview",
    response_model=AdaptiveOverviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Adaptive Learning Overview",
    description=(
        "Retrieve overall mastery statistics, weak/strong topic counts, active profile "
        "preferences, and personalized study recommendations."
    ),
)
async def get_adaptive_overview(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional document ID filter",
    ),
) -> AdaptiveOverviewResponse:
    """Return student mastery overview and personalized study recommendations."""
    service = AdaptiveLearningService()
    return await service.get_adaptive_overview(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
    )


@router.post(
    "/practice-quiz",
    response_model=QuizResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Adaptive Practice Quiz",
    description=(
        "Generate a targeted practice quiz for a specified or auto-detected weak topic "
        "with automatically calibrated difficulty."
    ),
)
async def generate_adaptive_practice_quiz(
    request: AdaptivePracticeQuizRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizResponse:
    """Generate and persist an adaptive practice quiz delegating to QuizGenerationService."""
    service = AdaptiveLearningService()
    try:
        quiz = await service.generate_adaptive_practice_quiz(
            session=db,
            user_id=current_user.id,
            request=request,
        )
        return QuizResponse.model_validate(quiz)
    except (
        AdaptiveServiceError,
        QuizServiceError,
        AssistantError,
        MissingAPIKeyError,
    ) as exc:
        raise _map_practice_generation_exception(exc) from exc


@router.post(
    "/practice-flashcards",
    response_model=FlashcardSetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Adaptive Practice Flashcards",
    description=(
        "Generate a targeted remediation flashcard deck for a specified or auto-detected "
        "weak topic with automatically calibrated difficulty."
    ),
)
async def generate_adaptive_practice_flashcards(
    request: AdaptivePracticeFlashcardsRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> FlashcardSetResponse:
    """Generate and persist an adaptive flashcard deck delegating to FlashcardService."""
    service = AdaptiveLearningService()
    try:
        fc_set = await service.generate_adaptive_practice_flashcards(
            session=db,
            user_id=current_user.id,
            request=request,
        )
        return FlashcardSetResponse.model_validate(fc_set)
    except (
        AdaptiveServiceError,
        FlashcardServiceError,
        AssistantError,
        MissingAPIKeyError,
    ) as exc:
        raise _map_practice_generation_exception(exc) from exc
