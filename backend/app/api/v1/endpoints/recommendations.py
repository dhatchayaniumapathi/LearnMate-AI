"""Next-Step Learning Recommendations API endpoints.

Phase 5.5: Next-Step Learning Recommendations.
"""
import logging
from typing import Annotated, Optional
import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.recommendations import (
    NextStepRecommendationsResponse,
    StudyPlanResponse,
)
from app.services.recommendations_service import RecommendationsService

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/next-steps",
    response_model=NextStepRecommendationsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Next-Step Learning Recommendations",
    description=(
        "Analyze weak topics, unfinished quizzes, pending flashcards, uncovered indexed "
        "documents, recent tutor sessions, and learning goals to return prioritized, "
        "executable next-step recommendations."
    ),
)
async def get_next_step_recommendations(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional document ID filter to scope recommendations",
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=30,
        description="Maximum number of ranked recommendations to return (1 to 30)",
    ),
) -> NextStepRecommendationsResponse:
    """Return prioritized next-step study recommendations strictly scoped to current_user."""
    service = RecommendationsService()
    return await service.get_next_steps(
        session=db,
        user_id=current_user.id,
        document_id=document_id,
        limit=limit,
    )


@router.get(
    "/study-plan",
    response_model=StudyPlanResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Daily Study Plan",
    description=(
        "Generate an ordered, time-budgeted daily study plan from prioritized next-step "
        "recommendations fitting within the student's daily study goal or available_minutes."
    ),
)
async def get_daily_study_plan(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    available_minutes: Optional[int] = Query(
        default=None,
        ge=5,
        le=720,
        description="Available study time budget in minutes (defaults to profile daily_study_goal_minutes)",
    ),
    document_id: Optional[uuid.UUID] = Query(
        default=None,
        description="Optional document ID filter to scope the study plan",
    ),
) -> StudyPlanResponse:
    """Return a time-boxed daily study plan strictly scoped to current_user."""
    service = RecommendationsService()
    return await service.get_study_plan(
        session=db,
        user_id=current_user.id,
        available_minutes=available_minutes,
        document_id=document_id,
    )
