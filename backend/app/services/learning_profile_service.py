"""Service layer for Student Learning Profile CRUD and ownership enforcement.

Phase 5.1: Student Learning Profile.
"""
import logging
import uuid
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.learning_profile import StudentLearningProfile
from app.schemas.learning_profile import (
    LearningProfileCreateRequest,
    LearningProfileUpdateRequest,
)

logger = logging.getLogger(__name__)


class LearningProfileServiceError(Exception):
    """Base exception for learning profile operations."""
    pass


class LearningProfileAlreadyExistsError(LearningProfileServiceError):
    """Raised when attempting to create a second learning profile for the same user."""
    pass


class LearningProfileNotFoundError(LearningProfileServiceError):
    """Raised when the authenticated user does not have a learning profile."""
    pass


class LearningProfileService:
    """Manages one-to-one persistent student learning profiles scoped strictly to user_id."""

    async def create_profile(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        data: LearningProfileCreateRequest,
    ) -> StudentLearningProfile:
        """Create a learning profile for the authenticated user (one profile per user)."""
        existing_stmt = select(StudentLearningProfile.id).where(
            StudentLearningProfile.user_id == user_id
        )
        if (await session.execute(existing_stmt)).scalar_one_or_none() is not None:
            raise LearningProfileAlreadyExistsError(
                "A learning profile already exists for this user."
            )

        profile = StudentLearningProfile(
            user_id=user_id,
            preferred_explanation_style=data.preferred_explanation_style.value,
            preferred_difficulty=data.preferred_difficulty.value,
            daily_study_goal_minutes=data.daily_study_goal_minutes,
            learning_goals=list(data.learning_goals),
            subjects_of_interest=list(data.subjects_of_interest),
            preferred_language=data.preferred_language,
        )
        session.add(profile)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            logger.warning(f"Duplicate learning profile insert blocked for user {user_id}: {exc}")
            raise LearningProfileAlreadyExistsError(
                "A learning profile already exists for this user."
            ) from exc

        await session.refresh(profile)
        logger.info(f"Created learning profile id={profile.id} user={user_id}")
        return profile

    async def get_profile(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> StudentLearningProfile:
        """Retrieve the authenticated user's learning profile."""
        stmt = select(StudentLearningProfile).where(
            StudentLearningProfile.user_id == user_id
        )
        profile = (await session.execute(stmt)).scalar_one_or_none()
        if profile is None:
            raise LearningProfileNotFoundError("Learning profile not found.")
        return profile

    async def update_profile(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
        data: LearningProfileUpdateRequest,
    ) -> StudentLearningProfile:
        """Update fields on the authenticated user's learning profile."""
        profile = await self.get_profile(session=session, user_id=user_id)

        fields = data.model_fields_set
        if "preferred_explanation_style" in fields and data.preferred_explanation_style is not None:
            profile.preferred_explanation_style = data.preferred_explanation_style.value
        if "preferred_difficulty" in fields and data.preferred_difficulty is not None:
            profile.preferred_difficulty = data.preferred_difficulty.value
        if "daily_study_goal_minutes" in fields and data.daily_study_goal_minutes is not None:
            profile.daily_study_goal_minutes = data.daily_study_goal_minutes
        if "learning_goals" in fields and data.learning_goals is not None:
            profile.learning_goals = list(data.learning_goals)
        if "subjects_of_interest" in fields and data.subjects_of_interest is not None:
            profile.subjects_of_interest = list(data.subjects_of_interest)
        if "preferred_language" in fields and data.preferred_language is not None:
            profile.preferred_language = data.preferred_language

        await session.commit()
        await session.refresh(profile)
        logger.info(f"Updated learning profile id={profile.id} user={user_id}")
        return profile

    async def delete_profile(
        self,
        session: AsyncSession,
        user_id: uuid.UUID,
    ) -> uuid.UUID:
        """Delete the authenticated user's learning profile."""
        profile = await self.get_profile(session=session, user_id=user_id)
        profile_id = profile.id
        await session.delete(profile)
        await session.commit()
        logger.info(f"Deleted learning profile id={profile_id} user={user_id}")
        return profile_id
