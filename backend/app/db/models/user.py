"""SQLAlchemy model for application users."""
import uuid
from datetime import datetime
from typing import List, Optional, TYPE_CHECKING
from sqlalchemy import String, Boolean, DateTime, func, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.db.models.document import Document
    from app.db.models.flashcard import FlashcardReview, FlashcardSet
    from app.db.models.learning_profile import StudentLearningProfile
    from app.db.models.learning_session import LearningSession
    from app.db.models.note import Note
    from app.db.models.quiz import Quiz, QuizAttempt
    from app.db.models.refresh_token import RefreshToken
    from app.db.models.study_planner import StudyExam, StudySchedule


class User(Base):
    """User account entity."""
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        index=True,
        nullable=False,
    )
    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    refresh_tokens: Mapped[List["RefreshToken"]] = relationship(
        "RefreshToken",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    documents: Mapped[List["Document"]] = relationship(
        "Document",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    notes: Mapped[List["Note"]] = relationship(
        "Note",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    quizzes: Mapped[List["Quiz"]] = relationship(
        "Quiz",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    quiz_attempts: Mapped[List["QuizAttempt"]] = relationship(
        "QuizAttempt",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    flashcard_sets: Mapped[List["FlashcardSet"]] = relationship(
        "FlashcardSet",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    flashcard_reviews: Mapped[List["FlashcardReview"]] = relationship(
        "FlashcardReview",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_profile: Mapped[Optional["StudentLearningProfile"]] = relationship(
        "StudentLearningProfile",
        back_populates="user",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    learning_sessions: Mapped[List["LearningSession"]] = relationship(
        "LearningSession",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LearningSession.updated_at.desc()",
    )
    study_exams: Mapped[List["StudyExam"]] = relationship(
        "StudyExam",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudyExam.exam_date.asc()",
    )
    study_schedules: Mapped[List["StudySchedule"]] = relationship(
        "StudySchedule",
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudySchedule.created_at.desc()",
    )

    def __repr__(self) -> str:
        return f"<User id={self.id} email={self.email} is_active={self.is_active}>"
