"""Pydantic schemas for Student Learning Profile requests and responses.

Phase 5.1: Student Learning Profile.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ExplanationStyle(str, Enum):
    """Supported explanation delivery styles."""
    SIMPLE = "simple"
    DETAILED = "detailed"
    EXAMPLE_FIRST = "example_first"
    STEP_BY_STEP = "step_by_step"


class LearningDifficulty(str, Enum):
    """Supported student proficiency / difficulty levels."""
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


def _clean_string_list(
    values: Optional[List[str]],
    field_label: str,
    max_items: int = 20,
    max_item_length: int = 200,
) -> Optional[List[str]]:
    """Trim, validate item bounds, and deduplicate string lists preserving order."""
    if values is None:
        return None
    if len(values) > max_items:
        raise ValueError(f"{field_label} cannot contain more than {max_items} items.")

    cleaned: List[str] = []
    seen: set[str] = set()
    for raw in values:
        item = str(raw).strip()
        if not item:
            raise ValueError(f"{field_label} entries cannot be blank.")
        if len(item) > max_item_length:
            raise ValueError(
                f"Each entry in {field_label} must be at most {max_item_length} characters."
            )
        key = item.casefold()
        if key not in seen:
            seen.add(key)
            cleaned.append(item)
    return cleaned


def _clean_language(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    if len(cleaned) < 2 or len(cleaned) > 50:
        raise ValueError("preferred_language must be between 2 and 50 characters.")
    return cleaned


class LearningProfileCreateRequest(BaseModel):
    """Request payload to create a student's learning profile."""
    model_config = ConfigDict(from_attributes=True)

    preferred_explanation_style: ExplanationStyle = Field(
        default=ExplanationStyle.SIMPLE,
        description="Preferred explanation style (simple, detailed, example_first, step_by_step)",
    )
    preferred_difficulty: LearningDifficulty = Field(
        default=LearningDifficulty.INTERMEDIATE,
        description="Preferred content difficulty level (beginner, intermediate, advanced)",
    )
    daily_study_goal_minutes: int = Field(
        default=30,
        ge=5,
        le=720,
        description="Daily study goal in minutes (5 to 720)",
    )
    learning_goals: List[str] = Field(
        default_factory=list,
        max_length=20,
        description="List of student learning goals (max 20 entries, each <= 200 chars)",
    )
    subjects_of_interest: List[str] = Field(
        default_factory=list,
        max_length=20,
        description="List of subjects of interest (max 20 entries, each <= 100 chars)",
    )
    preferred_language: str = Field(
        default="English",
        min_length=2,
        max_length=50,
        description="Preferred study language (2 to 50 chars)",
    )

    @field_validator("learning_goals")
    @classmethod
    def validate_learning_goals(cls, v: List[str]) -> List[str]:
        return _clean_string_list(v, "learning_goals", max_items=20, max_item_length=200) or []

    @field_validator("subjects_of_interest")
    @classmethod
    def validate_subjects(cls, v: List[str]) -> List[str]:
        return _clean_string_list(v, "subjects_of_interest", max_items=20, max_item_length=100) or []

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        cleaned = _clean_language(v)
        if cleaned is None:
            raise ValueError("preferred_language cannot be empty.")
        return cleaned


class LearningProfileUpdateRequest(BaseModel):
    """Request payload to update any fields of the student's learning profile."""
    model_config = ConfigDict(from_attributes=True)

    preferred_explanation_style: Optional[ExplanationStyle] = Field(
        default=None,
        description="Updated explanation style",
    )
    preferred_difficulty: Optional[LearningDifficulty] = Field(
        default=None,
        description="Updated difficulty level",
    )
    daily_study_goal_minutes: Optional[int] = Field(
        default=None,
        ge=5,
        le=720,
        description="Updated daily study goal in minutes (5 to 720)",
    )
    learning_goals: Optional[List[str]] = Field(
        default=None,
        max_length=20,
        description="Updated list of learning goals",
    )
    subjects_of_interest: Optional[List[str]] = Field(
        default=None,
        max_length=20,
        description="Updated list of subjects of interest",
    )
    preferred_language: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=50,
        description="Updated preferred study language",
    )

    @field_validator("learning_goals")
    @classmethod
    def validate_learning_goals(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_string_list(v, "learning_goals", max_items=20, max_item_length=200)

    @field_validator("subjects_of_interest")
    @classmethod
    def validate_subjects(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_string_list(v, "subjects_of_interest", max_items=20, max_item_length=100)

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, v: Optional[str]) -> Optional[str]:
        return _clean_language(v)

    @model_validator(mode="after")
    def reject_explicit_nulls_and_empty_updates(self) -> "LearningProfileUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one profile field must be provided for update.")
        for field_name in self.model_fields_set:
            if getattr(self, field_name) is None:
                raise ValueError(f"Field '{field_name}' cannot be null.")
        return self


class LearningProfileResponse(BaseModel):
    """Serialized student learning profile."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique profile identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    preferred_explanation_style: ExplanationStyle = Field(..., description="Explanation style preference")
    preferred_difficulty: LearningDifficulty = Field(..., description="Difficulty level preference")
    daily_study_goal_minutes: int = Field(..., description="Daily study goal in minutes")
    learning_goals: List[str] = Field(default_factory=list, description="Student learning goals")
    subjects_of_interest: List[str] = Field(default_factory=list, description="Subjects of interest")
    preferred_language: str = Field(..., description="Preferred language")
    created_at: datetime = Field(..., description="Creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")


class LearningProfileDeleteResponse(BaseModel):
    """Confirmation response upon profile deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = Field(
        default="Learning profile deleted successfully.",
        description="Status message",
    )
    id: uuid.UUID = Field(..., description="Deleted profile identifier")
