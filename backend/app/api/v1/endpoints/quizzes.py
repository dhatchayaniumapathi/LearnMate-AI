"""AI Quiz Generator and Evaluation API endpoints.

Phase 4.2: AI Quiz Generator.
"""
import logging
import uuid
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.quiz import QuizAttempt
from app.db.models.user import User
from app.schemas.quiz import (
    QuizAnswerResultResponse,
    QuizAttemptDetailResponse,
    QuizAttemptListResponse,
    QuizAttemptSummaryResponse,
    QuizDeleteResponse,
    QuizDifficulty,
    QuizGenerateRequest,
    QuizListResponse,
    QuizQuestionType,
    QuizResponse,
    QuizSubmitRequest,
    QuizSummaryResponse,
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
from app.services.quiz_evaluation_service import (
    QuizAttemptNotFoundError,
    QuizEvaluationService,
    QuizInvalidSubmissionError,
)
from app.services.quiz_generation_service import (
    QuizDocumentNotFoundError,
    QuizGenerationService,
    QuizInsufficientContextError,
    QuizNotFoundError,
    QuizServiceError,
)
from app.services.vector.embeddings.exceptions import MissingAPIKeyError

logger = logging.getLogger(__name__)

router = APIRouter()


def _serialize_attempt_detail(attempt: QuizAttempt) -> QuizAttemptDetailResponse:
    """Build QuizAttemptDetailResponse sorted by question_order without lazy queries."""
    sorted_answers = sorted(attempt.answers, key=lambda ans: ans.question.question_order)
    answer_items = [
        QuizAnswerResultResponse(
            id=ans.id,
            question_id=ans.question_id,
            question_order=ans.question.question_order,
            question_text=ans.question.question_text,
            options=ans.question.options,
            student_answer=ans.student_answer,
            correct_answer=ans.question.correct_answer,
            key_concepts=ans.question.key_concepts,
            explanation=ans.question.explanation,
            is_correct=ans.is_correct,
            feedback=ans.feedback,
        )
        for ans in sorted_answers
    ]
    quiz = attempt.__dict__.get("quiz")
    return QuizAttemptDetailResponse(
        id=attempt.id,
        quiz_id=attempt.quiz_id,
        quiz_title=quiz.title if quiz is not None else None,
        question_type=QuizQuestionType(quiz.question_type) if quiz is not None else None,
        difficulty=QuizDifficulty(quiz.difficulty) if quiz is not None else None,
        user_id=attempt.user_id,
        score=attempt.score,
        total_questions=attempt.total_questions,
        percentage=attempt.percentage,
        submitted_at=attempt.submitted_at,
        answers=answer_items,
    )


@router.post(
    "/generate",
    response_model=QuizResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate Study Quiz",
    description=(
        "Generate a grounded study quiz (mcq, true_false, or short_answer) from a "
        "user-owned indexed document. Correct answers are stored securely and omitted "
        "from the response."
    ),
)
async def generate_quiz(
    request: QuizGenerateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizResponse:
    """Generate and persist an AI study quiz without exposing answer keys."""
    try:
        gen_service = QuizGenerationService()
        quiz = await gen_service.generate_quiz(
            session=db,
            user_id=current_user.id,
            document_id=request.document_id,
            question_type=request.question_type,
            difficulty=request.difficulty,
            num_questions=request.num_questions,
            topic=request.topic,
            title=request.title,
            top_k=request.top_k,
        )
        return QuizResponse.model_validate(quiz)
    except QuizDocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found or access is denied.",
        ) from exc
    except QuizInsufficientContextError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (AssistantMissingAPIKeyError, MissingAPIKeyError) as exc:
        logger.error("Quiz generation requested but Gemini API key is not configured.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Quiz service is not configured.",
        ) from exc
    except AssistantAuthenticationError as exc:
        logger.error(f"Gemini API authentication failure during quiz generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI Quiz upstream authentication failed.",
        ) from exc
    except AssistantRateLimitError as exc:
        logger.warning(f"Gemini API rate limit exceeded during quiz generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI Quiz rate limit reached. Please try again shortly.",
        ) from exc
    except AssistantSafetyBlockError as exc:
        logger.warning(f"Gemini quiz generation blocked by safety filters: {exc}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Content was flagged by safety filters.",
        ) from exc
    except AssistantServiceUnavailableError as exc:
        logger.error(f"Gemini upstream service unavailable during quiz generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Quiz service is temporarily unavailable. Please try again later.",
        ) from exc
    except (AssistantGenerationError, AssistantAPIError) as exc:
        logger.error(f"Gemini generation error during quiz generation: {exc}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to generate quiz from AI service.",
        ) from exc
    except (AssistantError, QuizServiceError) as exc:
        logger.error(f"Unhandled quiz generation error: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while generating quiz.",
        ) from exc


@router.get(
    "",
    response_model=QuizListResponse,
    status_code=status.HTTP_200_OK,
    summary="List User Quizzes",
    description="Retrieve paginated study quizzes owned by the authenticated user.",
)
async def list_quizzes(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional filter by source document ID",
    ),
    question_type: Optional[QuizQuestionType] = Query(
        default=None,
        description="Optional filter by question type",
    ),
    difficulty: Optional[QuizDifficulty] = Query(
        default=None,
        description="Optional filter by difficulty level",
    ),
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of quizzes to return (1 to 100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> QuizListResponse:
    """List quizzes strictly belonging to current_user."""
    gen_service = QuizGenerationService()
    quizzes, total = await gen_service.list_quizzes(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
        question_type=question_type,
        difficulty=difficulty,
        limit=limit,
        offset=offset,
    )
    return QuizListResponse(
        quizzes=[QuizSummaryResponse.model_validate(q) for q in quizzes],
        total=total,
        limit=limit,
        offset=offset,
    )


# Registered before /{quiz_id} so '/attempts/{attempt_id}' is never captured as quiz_id
@router.get(
    "/attempts/{attempt_id}",
    response_model=QuizAttemptDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Quiz Attempt Details",
    description="Retrieve a graded quiz attempt with score, answers, correct answers, explanations, and feedback.",
)
async def get_attempt(
    attempt_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizAttemptDetailResponse:
    """Retrieve a single graded attempt strictly scoped to the authenticated user."""
    eval_service = QuizEvaluationService()
    try:
        attempt = await eval_service.get_attempt(
            session=db,
            user_id=current_user.id,
            attempt_id=attempt_id,
        )
        return _serialize_attempt_detail(attempt)
    except QuizAttemptNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz attempt not found.",
        ) from exc


@router.get(
    "/{quiz_id}",
    response_model=QuizResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Quiz Questions",
    description="Retrieve a user-owned quiz and its questions without exposing answer keys.",
)
async def get_quiz(
    quiz_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizResponse:
    """Retrieve quiz questions strictly scoped to user_id without correct answers."""
    gen_service = QuizGenerationService()
    try:
        quiz = await gen_service.get_quiz(
            session=db,
            user_id=current_user.id,
            quiz_id=quiz_id,
        )
        return QuizResponse.model_validate(quiz)
    except QuizNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz not found.",
        ) from exc


@router.post(
    "/{quiz_id}/submit",
    response_model=QuizAttemptDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit Quiz Answers",
    description="Submit answers for a quiz, evaluate them, persist the attempt, and return detailed feedback.",
)
async def submit_quiz(
    quiz_id: uuid.UUID,
    request: QuizSubmitRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizAttemptDetailResponse:
    """Evaluate student answers for a user-owned quiz and persist the attempt."""
    eval_service = QuizEvaluationService()
    try:
        attempt = await eval_service.submit_quiz(
            session=db,
            user_id=current_user.id,
            quiz_id=quiz_id,
            answers=request.answers,
        )
        return _serialize_attempt_detail(attempt)
    except QuizNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz not found.",
        ) from exc
    except QuizInvalidSubmissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.get(
    "/{quiz_id}/attempts",
    response_model=QuizAttemptListResponse,
    status_code=status.HTTP_200_OK,
    summary="List Quiz Attempts",
    description="Retrieve the authenticated user's submission history for a specific quiz.",
)
async def list_quiz_attempts(
    quiz_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    limit: int = Query(
        default=20,
        ge=1,
        le=100,
        description="Maximum number of attempts to return (1 to 100)",
    ),
    offset: int = Query(
        default=0,
        ge=0,
        description="Pagination offset",
    ),
) -> QuizAttemptListResponse:
    """List submitted attempts for a user-owned quiz."""
    eval_service = QuizEvaluationService()
    try:
        attempts, total = await eval_service.list_attempts(
            session=db,
            user_id=current_user.id,
            quiz_id=quiz_id,
            limit=limit,
            offset=offset,
        )
        return QuizAttemptListResponse(
            attempts=[QuizAttemptSummaryResponse.model_validate(a) for a in attempts],
            total=total,
            limit=limit,
            offset=offset,
        )
    except QuizNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz not found.",
        ) from exc


@router.delete(
    "/{quiz_id}",
    response_model=QuizDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Quiz",
    description="Delete a user-owned quiz along with its questions, attempts, and answers.",
)
async def delete_quiz(
    quiz_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> QuizDeleteResponse:
    """Delete a quiz owned by the authenticated user."""
    gen_service = QuizGenerationService()
    try:
        await gen_service.delete_quiz(
            session=db,
            user_id=current_user.id,
            quiz_id=quiz_id,
        )
        return QuizDeleteResponse(
            message="Quiz deleted successfully.",
            id=quiz_id,
        )
    except QuizNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quiz not found.",
        ) from exc
