"""SQLAlchemy models for AI Flashcard Generator and spaced review tracking.

Phase 4.3: AI Flashcard Generator.
"""
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, List, Optional
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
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


class FlashcardSet(Base):
    """Collection of generated study flashcards owned by a user."""
    __tablename__ = "flashcard_sets"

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
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=True,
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
    card_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        index=True,
    )
    difficulty: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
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
        back_populates="flashcard_sets",
    )
    document: Mapped[Optional["Document"]] = relationship(
        "Document",
        back_populates="flashcard_sets",
    )
    cards: Mapped[List["Flashcard"]] = relationship(
        "Flashcard",
        back_populates="flashcard_set",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Flashcard.card_order",
    )

    @property
    def source_filename(self) -> Optional[str]:
        """Return original filename of linked source document when eagerly loaded."""
        doc = self.__dict__.get("document")
        if doc is not None:
            return doc.original_filename
        return None

    @property
    def card_count(self) -> int:
        """Return number of loaded cards without triggering lazy queries."""
        loaded_cards = self.__dict__.get("cards")
        if loaded_cards is not None:
            return len(loaded_cards)
        return 0

    def __repr__(self) -> str:
        return (
            f"<FlashcardSet id={self.id} user_id={self.user_id} "
            f"type={self.card_type} difficulty={self.difficulty}>"
        )


class Flashcard(Base):
    """Individual study flashcard belonging to a FlashcardSet."""
    __tablename__ = "flashcards"
    __table_args__ = (
        UniqueConstraint("set_id", "card_order", name="uq_flashcards_set_order"),
        CheckConstraint("card_order >= 1", name="ck_flashcards_order_positive"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    set_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("flashcard_sets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    front_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    back_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    hint: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    source_reference: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    card_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    flashcard_set: Mapped["FlashcardSet"] = relationship(
        "FlashcardSet",
        back_populates="cards",
    )
    review: Mapped[Optional["FlashcardReview"]] = relationship(
        "FlashcardReview",
        back_populates="card",
        uselist=False,
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    @property
    def status(self) -> str:
        """Return review status when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.status
        return "new"

    @property
    def review_count(self) -> int:
        """Return review count when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.review_count
        return 0

    @property
    def last_reviewed_at(self) -> Optional[datetime]:
        """Return last reviewed timestamp when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.last_reviewed_at
        return None

    @property
    def ease_factor(self) -> float:
        """Return SM-2 easiness factor when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.ease_factor
        return 2.5

    @property
    def interval_days(self) -> int:
        """Return scheduled SM-2 interval in days when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.interval_days
        return 0

    @property
    def repetitions(self) -> int:
        """Return consecutive successful SM-2 repetitions when review relationship is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.repetitions
        return 0

    @property
    def next_review_at(self) -> Optional[datetime]:
        """Return UTC timestamp when the card is next due when review is eagerly loaded."""
        rev = self.__dict__.get("review")
        if rev is not None:
            return rev.next_review_at
        return None

    @property
    def is_due(self) -> bool:
        """Return True if the card is currently due for SM-2 review."""
        rev = self.__dict__.get("review")
        if rev is None:
            return True
        if rev.next_review_at is not None:
            due_dt = (
                rev.next_review_at.replace(tzinfo=timezone.utc)
                if rev.next_review_at.tzinfo is None
                else rev.next_review_at
            )
            return due_dt <= datetime.now(timezone.utc)
        return rev.status != "known"

    def __repr__(self) -> str:
        return f"<Flashcard id={self.id} set_id={self.set_id} order={self.card_order}>"


class FlashcardReview(Base):
    """Per-card SM-2 spaced repetition state and compatibility review status."""
    __tablename__ = "flashcard_reviews"
    __table_args__ = (
        CheckConstraint("review_count >= 0", name="ck_flashcard_reviews_count_non_negative"),
        CheckConstraint("ease_factor >= 1.3", name="ck_flashcard_reviews_ease_factor_min"),
        CheckConstraint("interval_days >= 0", name="ck_flashcard_reviews_interval_non_negative"),
        CheckConstraint("repetitions >= 0", name="ck_flashcard_reviews_repetitions_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    card_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("flashcards.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="new",
        nullable=False,
        index=True,
    )
    review_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    last_reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    ease_factor: Mapped[float] = mapped_column(
        Float,
        default=2.5,
        server_default="2.5",
        nullable=False,
    )
    interval_days: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    repetitions: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    next_review_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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
    card: Mapped["Flashcard"] = relationship(
        "Flashcard",
        back_populates="review",
    )
    user: Mapped["User"] = relationship(
        "User",
        back_populates="flashcard_reviews",
    )

    def __repr__(self) -> str:
        return (
            f"<FlashcardReview id={self.id} card_id={self.card_id} "
            f"status={self.status} count={self.review_count}>"
        )
