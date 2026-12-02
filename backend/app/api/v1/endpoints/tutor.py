"""Personalized AI Tutor API endpoint.

Phase 5.2: Personalized AI Tutor.
"""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.tutor import TutorAskRequest, TutorAskResponse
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
from app.services.tutor_service import (
    TutorInvalidQuestionError,
    TutorService,
    TutorServiceError,
)
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/ask",
    response_model=TutorAskResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask Personalized AI Tutor",
    description=(
        "Ask a study question answered strictly from user-owned indexed documents, "
        "personalized according to the authenticated student's learning profile."
    ),
)
async def ask_tutor(
    request: TutorAskRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TutorAskResponse:
    """Answer student question personalized to StudentLearningProfile and grounded via RAG."""
    try:
        tutor_service = TutorService()
        return await tutor_service.ask_tutor(
            session=db,
            user_id=current_user.id,
            question=request.question,
            document_ids=request.document_ids,
            top_k=request.top_k,
        )
    except AssistantDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more specified documents were not found or access is denied.",
        ) from exc
    except TutorInvalidQuestionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("Personalized tutor requested but Gemini API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Tutor service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini API authentication failure during tutor request: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Tutor upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini API rate limit exceeded during tutor request: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Tutor rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini tutor response blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini upstream service unavailable during tutor request: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Tutor service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error during tutor request: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate personalized tutor response.",
        ) from exc
    except (AssistantError, TutorServiceError) as exc:
        logger.error(f"Unhandled tutor error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your tutor request.",
        ) from exc
