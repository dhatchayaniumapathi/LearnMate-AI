"""Student Learning Profile API endpoints.

Phase 5.1: Student Learning Profile.
"""
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.user import User
from app.schemas.learning_profile import (
    LearningProfileCreateRequest,
    LearningProfileDeleteResponse,
    LearningProfileResponse,
    LearningProfileUpdateRequest,
)
from app.services.learning_profile_service import (
    LearningProfileAlreadyExistsError,
    LearningProfileNotFoundError,
    LearningProfileService,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post(
    "",
    response_model=LearningProfileResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Learning Profile",
    description="Create a personalized learning profile for the authenticated student.",
)
async def create_learning_profile(
    request: LearningProfileCreateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningProfileResponse:
    """Create one learning profile strictly bound to current_user.id."""
    service = LearningProfileService()
    try:
        profile = await service.create_profile(
            session=db,
            user_id=current_user.id,
            data=request,
        )
        return LearningProfileResponse.model_validate(profile)
    except LearningProfileAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Learning profile already exists for this user.",
        ) from exc


@router.get(
    "",
    response_model=LearningProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Learning Profile",
    description="Retrieve the authenticated student's learning profile.",
)
async def get_learning_profile(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningProfileResponse:
    """Retrieve the learning profile belonging strictly to current_user."""
    service = LearningProfileService()
    try:
        profile = await service.get_profile(
            session=db,
            user_id=current_user.id,
        )
        return LearningProfileResponse.model_validate(profile)
    except LearningProfileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning profile not found.",
        ) from exc


@router.put(
    "",
    response_model=LearningProfileResponse,
    status_code=status.HTTP_200_OK,
    summary="Update Learning Profile",
    description="Update preferences, goals, difficulty, or study settings on the student's profile.",
)
async def update_learning_profile(
    request: LearningProfileUpdateRequest,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningProfileResponse:
    """Update the authenticated user's learning profile."""
    service = LearningProfileService()
    try:
        profile = await service.update_profile(
            session=db,
            user_id=current_user.id,
            data=request,
        )
        return LearningProfileResponse.model_validate(profile)
    except LearningProfileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning profile not found.",
        ) from exc


@router.delete(
    "",
    response_model=LearningProfileDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Learning Profile",
    description="Delete the authenticated student's learning profile.",
)
async def delete_learning_profile(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> LearningProfileDeleteResponse:
    """Delete the authenticated user's learning profile."""
    service = LearningProfileService()
    try:
        deleted_id = await service.delete_profile(
            session=db,
            user_id=current_user.id,
        )
        return LearningProfileDeleteResponse(
            message="Learning profile deleted successfully.",
            id=deleted_id,
        )
    except LearningProfileNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning profile not found.",
        ) from exc
