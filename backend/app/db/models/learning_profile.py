"""SQLAlchemy model for Student Learning Profile.

Phase 5.1: Student Learning Profile.
"""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    JSON,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.core.database import Base

if TYPE_CHECKING:
    from app.db.models.user import User


class StudentLearningProfile(Base):
    """Persistent student learning preferences, goals, and study settings (1:1 with User)."""
    __tablename__ = "student_learning_profiles"
    __table_args__ = (
        CheckConstraint(
            "daily_study_goal_minutes >= 5 AND daily_study_goal_minutes <= 720",
            name="ck_learning_profiles_daily_goal_range",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    preferred_explanation_style: Mapped[str] = mapped_column(
        String(30),
        default="simple",
        nullable=False,
    )
    preferred_difficulty: Mapped[str] = mapped_column(
        String(20),
        default="intermediate",
        nullable=False,
    )
    daily_study_goal_minutes: Mapped[int] = mapped_column(
        Integer,
        default=30,
        nullable=False,
    )
    learning_goals: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    subjects_of_interest: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    preferred_language: Mapped[str] = mapped_column(
        String(50),
        default="English",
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
    user: Mapped["User"] = relationship(
        "User",
        back_populates="learning_profile",
    )

    def __repr__(self) -> str:
        return (
            f"<StudentLearningProfile id={self.id} user_id={self.user_id} "
            f"style={self.preferred_explanation_style} difficulty={self.preferred_difficulty}>"
        )
