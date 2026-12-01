"""SQLAlchemy models for AI Quiz Generator, questions, attempts, and answers.

Phase 4.2: AI Quiz Generator.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.db.models.document import Document
    from app.db.models.user import User


class Quiz(Base):
    """Generated study quiz anchored to a user-owned source document."""
    __tablename__ = "quizzes"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    topic: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    difficulty: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    question_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    user: Mapped["User"] = relationship(
        "User",
        back_populates="quizzes",
    )
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="quizzes",
    )
    questions: Mapped[List["QuizQuestion"]] = relationship(
        "QuizQuestion",
        back_populates="quiz",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="QuizQuestion.question_order",
    )
    attempts: Mapped[List["QuizAttempt"]] = relationship(
        "QuizAttempt",
        back_populates="quiz",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="QuizAttempt.submitted_at.desc()",
    )

    @property
    def source_filename(self) -> Optional[str]:
        """Return original filename of source document when relationship is eagerly loaded."""
        doc = self.__dict__.get("document")
        if doc is not None:
            return doc.original_filename
        return None

    @property
    def question_count(self) -> int:
        """Return count of loaded questions without triggering lazy queries."""
        qs = self.__dict__.get("questions")
        if qs is not None:
            return len(qs)
        return 0

    def __repr__(self) -> str:
        return (
            f"<Quiz id={self.id} user_id={self.user_id} "
            f"type={self.question_type} difficulty={self.difficulty}>"
        )


class QuizQuestion(Base):
    """Individual question belonging to a generated quiz."""
    __tablename__ = "quiz_questions"
    __table_args__ = (
        UniqueConstraint("quiz_id", "question_order", name="uq_quiz_questions_quiz_order"),
        CheckConstraint("question_order >= 1", name="ck_quiz_questions_order_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("quizzes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    options: Mapped[Optional[List[str]]] = mapped_column(
        JSON,
        nullable=True,
    )
    correct_answer: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    key_concepts: Mapped[Optional[List[str]]] = mapped_column(
        JSON,
        nullable=True,
    )
    explanation: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    question_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    # Relationships
    quiz: Mapped["Quiz"] = relationship(
        "Quiz",
        back_populates="questions",
    )
    answers: Mapped[List["QuizAnswer"]] = relationship(
        "QuizAnswer",
        back_populates="question",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<QuizQuestion id={self.id} quiz_id={self.quiz_id} order={self.question_order}>"


class QuizAttempt(Base):
    """Recorded submission attempt and final score for a quiz."""
    __tablename__ = "quiz_attempts"
    __table_args__ = (
        CheckConstraint("score >= 0", name="ck_quiz_attempts_score_non_negative"),
        CheckConstraint("total_questions >= 1", name="ck_quiz_attempts_total_positive"),
        CheckConstraint(
            "percentage >= 0.0 AND percentage <= 100.0",
            name="ck_quiz_attempts_percentage_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    quiz_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("quizzes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    total_questions: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    percentage: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    quiz: Mapped["Quiz"] = relationship(
        "Quiz",
        back_populates="attempts",
    )
    user: Mapped["User"] = relationship(
        "User",
        back_populates="quiz_attempts",
    )
    answers: Mapped[List["QuizAnswer"]] = relationship(
        "QuizAnswer",
        back_populates="attempt",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return (
            f"<QuizAttempt id={self.id} quiz_id={self.quiz_id} "
            f"user_id={self.user_id} score={self.score}/{self.total_questions}>"
        )


class QuizAnswer(Base):
    """Submitted student answer and evaluation outcome for one question in an attempt."""
    __tablename__ = "quiz_answers"
    __table_args__ = (
        UniqueConstraint("attempt_id", "question_id", name="uq_quiz_answers_attempt_question"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    attempt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("quiz_attempts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("quiz_questions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    student_answer: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    is_correct: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    feedback: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )

    # Relationships
    attempt: Mapped["QuizAttempt"] = relationship(
        "QuizAttempt",
        back_populates="answers",
    )
    question: Mapped["QuizQuestion"] = relationship(
        "QuizQuestion",
        back_populates="answers",
    )

    def __repr__(self) -> str:
        return (
            f"<QuizAnswer id={self.id} attempt_id={self.attempt_id} "
            f"question_id={self.question_id} is_correct={self.is_correct}>"
        )
