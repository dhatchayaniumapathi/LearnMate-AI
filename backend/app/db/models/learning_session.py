"""SQLAlchemy models for persistent AI Tutor Learning Sessions & Conversation History.

Phase 5.4: Learning Sessions & Conversation History.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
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
    from app.db.models.user import User


class LearningSession(Base):
    """Persistent conversational tutoring session owned by a student."""
    __tablename__ = "learning_sessions"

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
    title: Mapped[str] = mapped_column(
        String(255),
        default="New Learning Session",
        nullable=False,
    )
    topic: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    document_ids: Mapped[Optional[List[str]]] = mapped_column(
        JSON,
        nullable=True,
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
        index=True,
    )

    # Relationships
    user: Mapped["User"] = relationship(
        "User",
        back_populates="learning_sessions",
    )
    messages: Mapped[List["LearningMessage"]] = relationship(
        "LearningMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="LearningMessage.sequence_number",
    )

    def __repr__(self) -> str:
        return f"<LearningSession id={self.id} user_id={self.user_id} title={self.title!r}>"


class LearningMessage(Base):
    """Ordered student or AI tutor message persisted inside a LearningSession."""
    __tablename__ = "learning_messages"
    __table_args__ = (
        UniqueConstraint("session_id", "sequence_number", name="uq_learning_messages_session_seq"),
        CheckConstraint("sequence_number >= 1", name="ck_learning_messages_seq_positive"),
        CheckConstraint("role IN ('student', 'tutor')", name="ck_learning_messages_valid_role"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    citations: Mapped[Optional[List[Dict[str, Any]]]] = mapped_column(
        JSON,
        nullable=True,
    )
    context_found: Mapped[Optional[bool]] = mapped_column(
        Boolean,
        nullable=True,
    )
    sequence_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    # Relationships
    session: Mapped["LearningSession"] = relationship(
        "LearningSession",
        back_populates="messages",
    )

    def __repr__(self) -> str:
        return (
            f"<LearningMessage id={self.id} session_id={self.session_id} "
            f"seq={self.sequence_number} role={self.role}>"
        )
