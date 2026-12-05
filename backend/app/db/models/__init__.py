"""SQLAlchemy domain models registry."""
from app.core.database import Base
from app.db.models.user import User
from app.db.models.refresh_token import RefreshToken
from app.db.models.document import Document
from app.db.models.document_index_state import DocumentIndexState
from app.db.models.flashcard import Flashcard, FlashcardReview, FlashcardSet
from app.db.models.learning_profile import StudentLearningProfile
from app.db.models.learning_session import LearningMessage, LearningSession
from app.db.models.note import Note
from app.db.models.quiz import Quiz, QuizAnswer, QuizAttempt, QuizQuestion
from app.db.models.study_planner import (
    StudyExam,
    StudySchedule,
    StudyScheduleDay,
    StudyScheduleItem,
)

__all__ = [
    "Base",
    "User",
    "RefreshToken",
    "Document",
    "DocumentIndexState",
    "Note",
    "Quiz",
    "QuizQuestion",
    "QuizAttempt",
    "QuizAnswer",
    "FlashcardSet",
    "Flashcard",
    "FlashcardReview",
    "StudentLearningProfile",
    "LearningSession",
    "LearningMessage",
    "StudyExam",
    "StudySchedule",
    "StudyScheduleDay",
    "StudyScheduleItem",
]
