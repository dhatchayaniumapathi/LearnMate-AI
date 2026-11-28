"""AI Study Assistant API endpoints.

Stage 3: AI Study Assistant (RAG Question Answering).
"""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.assistant import AssistantAskRequest, AssistantAskResponse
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
from app.services.assistant.rag_service import AssistantRAGService
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "/ask",
    response_model=AssistantAskResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask AI Study Assistant",
    description="Ask a question grounded in user-owned indexed study documents with citations.",
)
async def ask_assistant(
    request: AssistantAskRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AssistantAskResponse:
    """Answer student questions using RAG over indexed study materials.

    Security & Architectural Guarantees:
    1. Authenticated User Scope: User ID is strictly derived from the verified JWT.
    2. Document Ownership: Any specified document IDs are strictly validated to belong
       to the current user; unauthorized or missing IDs return 404 to prevent ID enumeration.
    3. Untrusted Data Isolation: Document excerpts are isolated inside delimiter tags
       and treated as passive data, mitigating prompt injection.
    4. Credential Privacy: Gemini API keys are never exposed in error responses or logs.
    """
    try:
        rag_service = AssistantRAGService()
        response = await rag_service.answer_question(
            session=db,
            user_id=current_user.id,
            question=request.question,
            document_ids=request.document_ids,
            top_k=request.top_k,
        )
        return response
    except AssistantDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="One or more specified documents were not found or access is denied.",
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("AI assistant requested but embedding/LLM API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Assistant service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini API authentication failure: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Assistant upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini API rate limit exceeded: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Assistant rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini generation blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini upstream service unavailable: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Assistant service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate answer from AI Assistant.",
        ) from exc
    except AssistantError as exc:
        logger.error(f"Unhandled assistant error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while processing your request.",
        ) from exc
