"""Pydantic schemas for AI Quiz Generator, submissions, and attempt history.

Phase 4.2: AI Quiz Generator.
"""
import uuid
from datetime import datetime
from enum import Enum
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


class QuizQuestionType(str, Enum):
    """Supported quiz question formats."""
    MCQ = "mcq"
    TRUE_FALSE = "true_false"
    SHORT_ANSWER = "short_answer"


class QuizDifficulty(str, Enum):
    """Supported quiz difficulty tiers."""
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class QuizGenerateRequest(BaseModel):
    """Request payload for generating a new grounded quiz."""
    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID = Field(
        ...,
        description="Identifier of the source document owned by the user",
    )
    question_type: QuizQuestionType = Field(
        ...,
        description="Question format (mcq, true_false, short_answer)",
    )
    difficulty: QuizDifficulty = Field(
        ...,
        description="Quiz difficulty level (easy, medium, hard)",
    )
    num_questions: int = Field(
        ...,
        ge=1,
        le=30,
        description="Number of questions to generate (1 to 30)",
    )
    topic: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional topic focus for targeted quiz generation",
    )
    title: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Optional custom title; auto-generated when omitted",
    )
    top_k: Optional[int] = Field(
        default=15,
        ge=1,
        le=30,
        description="Maximum number of document chunks to retrieve for context (1 to 30)",
    )

    @field_validator("topic", "title", mode="before")
    @classmethod
    def normalize_optional_text(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = str(v).strip()
        return cleaned if cleaned else None


class QuizQuestionPublicResponse(BaseModel):
    """Public quiz question schema returned BEFORE submission.

    Security invariant: strictly omits correct_answer, key_concepts, and explanation
    to prevent answer-key exposure prior to submission.
    """
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique question identifier")
    question_text: str = Field(..., description="Question prompt text")
    options: Optional[List[str]] = Field(
        default=None,
        description="Answer options (4 strings for MCQ, null for True/False and Short Answer)",
    )
    question_order: int = Field(..., description="1-indexed sequence position in quiz")


class QuizSummaryResponse(BaseModel):
    """Summary metadata for a generated quiz in list responses."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique quiz identifier")
    user_id: uuid.UUID = Field(..., description="Owner user identifier")
    document_id: uuid.UUID = Field(..., description="Source document identifier")
    source_filename: Optional[str] = Field(default=None, description="Original source document filename")
    title: str = Field(..., description="Quiz title")
    topic: Optional[str] = Field(default=None, description="Optional topic focus")
    difficulty: QuizDifficulty = Field(..., description="Difficulty level")
    question_type: QuizQuestionType = Field(..., description="Question format")
    question_count: int = Field(..., description="Total number of questions in quiz")
    created_at: datetime = Field(..., description="Creation timestamp")


class QuizResponse(QuizSummaryResponse):
    """Full quiz payload including ordered questions without answer keys."""
    questions: List[QuizQuestionPublicResponse] = Field(
        default_factory=list,
        description="Ordered quiz questions (without answer keys)",
    )


class QuizListResponse(BaseModel):
    """Paginated list of quizzes owned by the authenticated user."""
    model_config = ConfigDict(from_attributes=True)

    quizzes: List[QuizSummaryResponse] = Field(default_factory=list, description="List of quizzes")
    total: int = Field(..., description="Total matching quizzes")
    limit: int = Field(..., description="Page size applied")
    offset: int = Field(..., description="Pagination offset applied")


class QuizAnswerSubmitItem(BaseModel):
    """Single student answer submitted for a question."""
    model_config = ConfigDict(from_attributes=True)

    question_id: uuid.UUID = Field(..., description="Target quiz question ID")
    student_answer: str = Field(
        default="",
        max_length=4000,
        description="Student's submitted answer",
    )

    @field_validator("student_answer", mode="before")
    @classmethod
    def normalize_student_answer(cls, v: Optional[str]) -> str:
        if v is None:
            return ""
        return str(v).strip()


class QuizSubmitRequest(BaseModel):
    """Payload containing student answers for a quiz attempt."""
    model_config = ConfigDict(from_attributes=True)

    answers: List[QuizAnswerSubmitItem] = Field(
        default_factory=list,
        description="List of student answers keyed by question_id",
    )

    @field_validator("answers")
    @classmethod
    def validate_unique_question_ids(
        cls, items: List[QuizAnswerSubmitItem]
    ) -> List[QuizAnswerSubmitItem]:
        seen: set[uuid.UUID] = set()
        for item in items:
            if item.question_id in seen:
                raise ValueError(f"Duplicate answer provided for question_id '{item.question_id}'.")
            seen.add(item.question_id)
        return items


class QuizAnswerResultResponse(BaseModel):
    """Graded answer detail returned AFTER submission."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique stored answer identifier")
    question_id: uuid.UUID = Field(..., description="Associated question identifier")
    question_order: int = Field(..., description="1-indexed question sequence number")
    question_text: str = Field(..., description="Question prompt text")
    options: Optional[List[str]] = Field(default=None, description="Question options if MCQ")
    student_answer: str = Field(..., description="Answer submitted by the student")
    correct_answer: str = Field(..., description="Canonical expected answer")
    key_concepts: Optional[List[str]] = Field(
        default=None,
        description="Key grading concepts for short-answer questions",
    )
    explanation: str = Field(..., description="Grounded explanation for the correct answer")
    is_correct: bool = Field(..., description="Whether the submitted answer was evaluated as correct")
    feedback: Optional[str] = Field(default=None, description="Evaluation feedback for the student")


class QuizAttemptSummaryResponse(BaseModel):
    """Summary of a submitted quiz attempt."""
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="Unique attempt identifier")
    quiz_id: uuid.UUID = Field(..., description="Quiz identifier")
    user_id: uuid.UUID = Field(..., description="Student user identifier")
    score: int = Field(..., description="Number of correctly answered questions")
    total_questions: int = Field(..., description="Total number of questions in the quiz")
    percentage: float = Field(..., description="Percentage score (0.0 to 100.0)")
    submitted_at: datetime = Field(..., description="Submission timestamp")


class QuizAttemptListResponse(BaseModel):
    """Paginated list of attempts for a quiz."""
    model_config = ConfigDict(from_attributes=True)

    attempts: List[QuizAttemptSummaryResponse] = Field(
        default_factory=list,
        description="Quiz attempt summaries",
    )
    total: int = Field(..., description="Total number of attempts for this quiz")
    limit: int = Field(..., description="Page size applied")
    offset: int = Field(..., description="Pagination offset applied")


class QuizAttemptDetailResponse(QuizAttemptSummaryResponse):
    """Full attempt result including graded answers, correct answers, and explanations."""
    quiz_title: Optional[str] = Field(default=None, description="Title of the attempted quiz")
    question_type: Optional[QuizQuestionType] = Field(default=None, description="Quiz question format")
    difficulty: Optional[QuizDifficulty] = Field(default=None, description="Quiz difficulty level")
    answers: List[QuizAnswerResultResponse] = Field(
        default_factory=list,
        description="Per-question graded results ordered by question_order",
    )


class QuizDeleteResponse(BaseModel):
    """Confirmation response upon quiz deletion."""
    model_config = ConfigDict(from_attributes=True)

    message: str = Field(default="Quiz deleted successfully.", description="Status message")
    id: uuid.UUID = Field(..., description="Deleted quiz identifier")
