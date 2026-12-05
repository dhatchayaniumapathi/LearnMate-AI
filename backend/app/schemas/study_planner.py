"""Pydantic schemas for Dynamic Multi-Day Study Planner (Phase 5.7)."""
from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.learning_profile import _clean_string_list
from app.schemas.recommendations import RecommendationPriority

VALID_WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
MAX_SCHEDULE_SPAN_DAYS = 90


class StudyScheduleStatus(str, Enum):
    """Lifecycle status of a persisted multi-day study schedule."""
    ACTIVE = "active"
    ARCHIVED = "archived"
    COMPLETED = "completed"


class StudyScheduleItemStatus(str, Enum):
    """Execution status of an individual scheduled study task."""
    PENDING = "pending"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    RESCHEDULED = "rescheduled"


class StudyScheduleItemTransition(str, Enum):
    """Allowed student status transitions for a scheduled study item."""
    COMPLETED = "completed"
    SKIPPED = "skipped"


class StudyPlannerActionType(str, Enum):
    """Actionable study task types scheduled onto calendar days."""
    SM2_DUE_REVIEW = "sm2_due_review"
    SM2_UPCOMING_REVIEW = "sm2_upcoming_review"
    COMPLETE_EXISTING_QUIZ = "complete_existing_quiz"
    REVIEW_EXISTING_FLASHCARDS = "review_existing_flashcards"
    PRACTICE_QUIZ = "practice_quiz"
    GENERATE_NOTES = "generate_notes"
    TUTOR_SESSION = "tutor_session"
    RESUME_TUTOR_SESSION = "resume_tutor_session"
    UPLOAD_DOCUMENT = "upload_document"


def _validate_weekday_overrides(
    raw: Optional[Dict[str, int]],
) -> Optional[Dict[str, int]]:
    if raw is None:
        return None
    cleaned: Dict[str, int] = {}
    for k, v in raw.items():
        key = str(k).strip().lower()
        if key not in VALID_WEEKDAYS:
            raise ValueError(
                f"Invalid weekday override key '{k}'. Allowed keys: {list(VALID_WEEKDAYS)}."
            )
        if isinstance(v, bool) or not isinstance(v, int):
            raise ValueError(f"Minutes for '{key}' must be an integer.")
        if v != 0 and (v < 5 or v > 720):
            raise ValueError(
                f"Minutes for '{key}' must be 0 (rest day) or between 5 and 720."
            )
        cleaned[key] = v
    return cleaned


def _validate_timezone_name(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValueError("timezone_name cannot be empty.")
    try:
        ZoneInfo(cleaned)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Unknown IANA timezone: '{cleaned}'.") from exc
    return cleaned


def _dedupe_uuids(values: Optional[List[uuid.UUID]], max_items: int = 20) -> Optional[List[uuid.UUID]]:
    if values is None:
        return None
    if len(values) > max_items:
        raise ValueError(f"Cannot specify more than {max_items} IDs.")
    seen: set[uuid.UUID] = set()
    out: List[uuid.UUID] = []
    for item in values:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


# ==============================================================================
# StudyExam Schemas
# ==============================================================================

class StudyExamCreateRequest(BaseModel):
    """Create a study exam / deadline target with subject priority."""
    model_config = ConfigDict(from_attributes=True)

    title: str = Field(..., min_length=1, max_length=255)
    subject: str = Field(..., min_length=1, max_length=255)
    exam_date: date = Field(..., description="Calendar date of the exam")
    priority_weight: int = Field(default=3, ge=1, le=5, description="Importance weight (1 to 5)")
    document_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional owned document IDs associated with this exam",
    )
    topics: List[str] = Field(
        default_factory=list,
        description="Optional syllabus topics for this exam",
    )

    @field_validator("title", "subject", mode="before")
    @classmethod
    def clean_required_text(cls, v: str) -> str:
        cleaned = " ".join(str(v).strip().split())
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("priority_weight", mode="before")
    @classmethod
    def reject_bool_weight(cls, v):
        if isinstance(v, bool):
            raise ValueError("priority_weight must be an integer between 1 and 5.")
        return v

    @field_validator("document_ids")
    @classmethod
    def validate_doc_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _dedupe_uuids(v)

    @field_validator("topics")
    @classmethod
    def validate_topics(cls, v: List[str]) -> List[str]:
        return _clean_string_list(v, "topics", max_items=20, max_item_length=200) or []


class StudyExamUpdateRequest(BaseModel):
    """Update fields on an existing user-owned exam target."""
    model_config = ConfigDict(from_attributes=True)

    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    subject: Optional[str] = Field(default=None, min_length=1, max_length=255)
    exam_date: Optional[date] = Field(default=None)
    priority_weight: Optional[int] = Field(default=None, ge=1, le=5)
    document_ids: Optional[List[uuid.UUID]] = Field(default=None)
    topics: Optional[List[str]] = Field(default=None)
    is_archived: Optional[bool] = Field(default=None)

    @field_validator("title", "subject", mode="before")
    @classmethod
    def clean_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        if not cleaned:
            raise ValueError("Field cannot be blank.")
        return cleaned

    @field_validator("priority_weight", mode="before")
    @classmethod
    def reject_bool_weight(cls, v):
        if v is not None and isinstance(v, bool):
            raise ValueError("priority_weight must be an integer between 1 and 5.")
        return v

    @field_validator("document_ids")
    @classmethod
    def validate_doc_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _dedupe_uuids(v)

    @field_validator("topics")
    @classmethod
    def validate_topics(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        return _clean_string_list(v, "topics", max_items=20, max_item_length=200)

    @model_validator(mode="after")
    def require_at_least_one_field(self) -> "StudyExamUpdateRequest":
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")
        return self


class StudyExamResponse(BaseModel):
    """Persisted exam target details."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    subject: str
    exam_date: date
    priority_weight: int
    document_ids: Optional[List[uuid.UUID]] = None
    topics: List[str] = Field(default_factory=list)
    is_archived: bool
    created_at: datetime
    updated_at: datetime


class StudyExamListResponse(BaseModel):
    """List of student exam targets."""
    model_config = ConfigDict(from_attributes=True)

    exams: List[StudyExamResponse] = Field(default_factory=list)
    total: int


class StudyExamDeleteResponse(BaseModel):
    """Confirmation upon exam deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = "Exam target deleted successfully."
    id: uuid.UUID


# ==============================================================================
# StudySchedule Request & Response Schemas
# ==============================================================================

class StudyScheduleGenerateRequest(BaseModel):
    """Request to generate and persist a multi-day adaptive study schedule."""
    model_config = ConfigDict(from_attributes=True)

    title: Optional[str] = Field(default=None, max_length=255)
    start_date: date = Field(..., description="First calendar date of the schedule")
    end_date: date = Field(..., description="Last calendar date of the schedule (inclusive)")
    daily_minutes_default: Optional[int] = Field(
        default=None,
        ge=5,
        le=720,
        description="Default daily study minutes (defaults to profile daily_study_goal_minutes or 30)",
    )
    weekday_minutes_overrides: Optional[Dict[str, int]] = Field(
        default=None,
        description="Optional per-weekday capacity overrides (mon..sun -> 0 for rest day or 5..720)",
    )
    timezone_name: str = Field(
        default="UTC",
        max_length=64,
        description="IANA timezone used for day boundaries (all stored timestamps remain UTC)",
    )
    exam_ids: Optional[List[uuid.UUID]] = Field(
        default=None,
        description="Optional subset of user-owned exam IDs to prioritize",
    )
    replace_active: bool = Field(
        default=True,
        description="Archive any existing active schedule when generating a new one",
    )
    reference_date: Optional[date] = Field(
        default=None,
        description="Optional effective 'today' date inside timezone_name for deterministic testing",
    )

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(str(v).strip().split())
        return cleaned if cleaned else None

    @field_validator("daily_minutes_default", mode="before")
    @classmethod
    def reject_bool_minutes(cls, v):
        if v is not None and isinstance(v, bool):
            raise ValueError("daily_minutes_default must be an integer.")
        return v

    @field_validator("weekday_minutes_overrides")
    @classmethod
    def validate_overrides(cls, v: Optional[Dict[str, int]]) -> Optional[Dict[str, int]]:
        return _validate_weekday_overrides(v)

    @field_validator("timezone_name")
    @classmethod
    def validate_tz(cls, v: str) -> str:
        return _validate_timezone_name(v)

    @field_validator("exam_ids")
    @classmethod
    def validate_exam_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _dedupe_uuids(v)

    @model_validator(mode="after")
    def validate_date_range(self) -> "StudyScheduleGenerateRequest":
        if self.end_date < self.start_date:
            raise ValueError("end_date must be on or after start_date.")
        span = (self.end_date - self.start_date).days + 1
        if span > MAX_SCHEDULE_SPAN_DAYS:
            raise ValueError(f"Schedule span cannot exceed {MAX_SCHEDULE_SPAN_DAYS} days.")
        return self


class StudyScheduleItemUpdateRequest(BaseModel):
    """Update execution status (completed or skipped) of a scheduled study item."""
    model_config = ConfigDict(from_attributes=True)

    status: StudyScheduleItemTransition
    notes: Optional[str] = Field(default=None, max_length=500)

    @field_validator("notes", mode="before")
    @classmethod
    def clean_notes(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned if cleaned else None


class StudyScheduleRegenerateRequest(BaseModel):
    """Idempotently rebuild pending future schedule slots while preserving completed/skipped history."""
    model_config = ConfigDict(from_attributes=True)

    daily_minutes_default: Optional[int] = Field(default=None, ge=5, le=720)
    weekday_minutes_overrides: Optional[Dict[str, int]] = Field(default=None)
    exam_ids: Optional[List[uuid.UUID]] = Field(default=None)
    reference_date: Optional[date] = Field(
        default=None,
        description="Effective current calendar date from which pending slots are rebuilt",
    )

    @field_validator("daily_minutes_default", mode="before")
    @classmethod
    def reject_bool_minutes(cls, v):
        if v is not None and isinstance(v, bool):
            raise ValueError("daily_minutes_default must be an integer.")
        return v

    @field_validator("weekday_minutes_overrides")
    @classmethod
    def validate_overrides(cls, v: Optional[Dict[str, int]]) -> Optional[Dict[str, int]]:
        return _validate_weekday_overrides(v)

    @field_validator("exam_ids")
    @classmethod
    def validate_exam_ids(cls, v: Optional[List[uuid.UUID]]) -> Optional[List[uuid.UUID]]:
        return _dedupe_uuids(v)


class StudyScheduleRescheduleRequest(BaseModel):
    """Optional parameters for rolling missed pending items forward."""
    model_config = ConfigDict(from_attributes=True)

    reference_date: Optional[date] = Field(
        default=None,
        description="Effective current calendar date; pending items before this date are missed",
    )


class StudyScheduleItemResponse(BaseModel):
    """Individual scheduled study task with live SM-2 executability validation."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    schedule_id: uuid.UUID
    day_id: uuid.UUID
    item_order: int
    action_type: StudyPlannerActionType
    title: str
    reason: str
    topic: Optional[str] = None
    priority: RecommendationPriority
    priority_score: float
    estimated_minutes: int
    exam_id: Optional[uuid.UUID] = None
    document_id: Optional[uuid.UUID] = None
    quiz_id: Optional[uuid.UUID] = None
    flashcard_set_id: Optional[uuid.UUID] = None
    learning_session_id: Optional[uuid.UUID] = None
    target_endpoint: str
    suggested_payload: Dict[str, Any] = Field(default_factory=dict)
    status: StudyScheduleItemStatus
    original_date: Optional[date] = None
    reschedule_count: int = 0
    completed_at: Optional[datetime] = None
    skipped_at: Optional[datetime] = None
    notes: Optional[str] = None
    executable: bool = Field(
        default=True,
        description="False when a scheduled SM-2 review no longer has live due cards or linked resource was deleted",
    )
    live_due_cards: Optional[int] = Field(
        default=None,
        description="Live count of due SM-2 cards in flashcard_set_id when applicable",
    )


class StudyScheduleDayResponse(BaseModel):
    """Single calendar day within a study schedule."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    plan_date: date
    available_minutes: int
    planned_minutes: int
    completed_minutes: int
    items: List[StudyScheduleItemResponse] = Field(default_factory=list)


class StudyScheduleSummaryResponse(BaseModel):
    """Schedule header metadata and aggregate progress statistics."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    title: str
    status: StudyScheduleStatus
    start_date: date
    end_date: date
    daily_minutes_default: int
    weekday_minutes_overrides: Optional[Dict[str, int]] = None
    timezone_name: str
    exam_ids: Optional[List[uuid.UUID]] = None
    total_days: int
    total_planned_minutes: int
    total_completed_minutes: int
    completion_percentage: float
    missed_items_count: int
    last_generated_at: datetime
    created_at: datetime
    updated_at: datetime


class StudyScheduleResponse(StudyScheduleSummaryResponse):
    """Full calendar study schedule with ordered days and tasks."""
    days: List[StudyScheduleDayResponse] = Field(default_factory=list)


class StudyScheduleListResponse(BaseModel):
    """Paginated list of user-owned study schedules."""
    model_config = ConfigDict(from_attributes=True)

    schedules: List[StudyScheduleSummaryResponse] = Field(default_factory=list)
    total: int


class StudyScheduleDeleteResponse(BaseModel):
    """Confirmation upon schedule deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = "Study schedule deleted successfully."
    id: uuid.UUID


class MissedRescheduleResponse(BaseModel):
    """Result of rolling missed pending items into upcoming calendar days."""
    model_config = ConfigDict(from_attributes=True)

    rescheduled_count: int
    expired_skipped_count: int
    unscheduled_overflow_count: int
    schedule: StudyScheduleResponse
