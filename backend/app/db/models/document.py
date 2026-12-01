"""SQLAlchemy model for uploaded document tracking and processing."""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.db.models.user import User
    from app.db.models.document_index_state import DocumentIndexState
    from app.db.models.flashcard import FlashcardSet
    from app.db.models.note import Note
    from app.db.models.quiz import Quiz


class Document(Base):
    """Uploaded user study document (e.g., PDF, slides, syllabus)."""
    __tablename__ = "documents"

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
    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    file_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    file_size: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    processing_status: Mapped[str] = mapped_column(
        String(50),
        default="pending",
        nullable=False,
        index=True,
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
    user: Mapped["User"] = relationship(
        "User",
        back_populates="documents",
    )
    index_state: Mapped[Optional["DocumentIndexState"]] = relationship(
        "DocumentIndexState",
        back_populates="document",
        uselist=False,
        cascade="all, delete-orphan",
    )
    notes: Mapped[List["Note"]] = relationship(
        "Note",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    quizzes: Mapped[List["Quiz"]] = relationship(
        "Quiz",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )
    flashcard_sets: Mapped[List["FlashcardSet"]] = relationship(
        "FlashcardSet",
        back_populates="document",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return f"<Document id={self.id} user_id={self.user_id} filename={self.filename} status={self.processing_status}>"
