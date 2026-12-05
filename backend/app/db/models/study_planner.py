"""SQLAlchemy models for Dynamic Multi-Day Study Planner.

Phase 5.7: Persistent Exam Targets, Multi-Day Schedules, Calendar Days, and Tasks.
"""
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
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


class StudyExam(Base):
    """Student exam / milestone deadline with subject priority and optional document scope."""
    __tablename__ = "study_exams"
    __table_args__ = (
        CheckConstraint(
            "priority_weight >= 1 AND priority_weight <= 5",
            name="ck_study_exams_priority_weight_range",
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
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    subject: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    exam_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    priority_weight: Mapped[int] = mapped_column(
        Integer,
        default=3,
        server_default="3",
        nullable=False,
    )
    document_ids: Mapped[Optional[List[str]]] = mapped_column(
        JSON,
        nullable=True,
    )
    topics: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default="false",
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

    user: Mapped["User"] = relationship(
        "User",
        back_populates="study_exams",
    )

    def __repr__(self) -> str:
        return (
            f"<StudyExam id={self.id} user_id={self.user_id} "
            f"subject={self.subject!r} exam_date={self.exam_date}>"
        )


class StudySchedule(Base):
    """Persistent multi-day study schedule header owned by a student."""
    __tablename__ = "study_schedules"
    __table_args__ = (
        CheckConstraint("end_date >= start_date", name="ck_study_schedules_valid_date_range"),
        CheckConstraint(
            "daily_minutes_default >= 5 AND daily_minutes_default <= 720",
            name="ck_study_schedules_daily_minutes_range",
        ),
        CheckConstraint(
            "status IN ('active', 'archived', 'completed')",
            name="ck_study_schedules_valid_status",
        ),
        Index("ix_study_schedules_user_status", "user_id", "status"),
    )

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
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="active",
        server_default="active",
        nullable=False,
    )
    start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    daily_minutes_default: Mapped[int] = mapped_column(
        Integer,
        default=30,
        server_default="30",
        nullable=False,
    )
    weekday_minutes_overrides: Mapped[Optional[Dict[str, int]]] = mapped_column(
        JSON,
        nullable=True,
    )
    timezone_name: Mapped[str] = mapped_column(
        String(64),
        default="UTC",
        server_default="UTC",
        nullable=False,
    )
    exam_ids: Mapped[Optional[List[str]]] = mapped_column(
        JSON,
        nullable=True,
    )
    last_generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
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

    user: Mapped["User"] = relationship(
        "User",
        back_populates="study_schedules",
    )
    days: Mapped[List["StudyScheduleDay"]] = relationship(
        "StudyScheduleDay",
        back_populates="schedule",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudyScheduleDay.plan_date",
    )
    items: Mapped[List["StudyScheduleItem"]] = relationship(
        "StudyScheduleItem",
        back_populates="schedule",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def __repr__(self) -> str:
        return (
            f"<StudySchedule id={self.id} user_id={self.user_id} "
            f"status={self.status} {self.start_date}..{self.end_date}>"
        )


class StudyScheduleDay(Base):
    """Single calendar day slot inside a StudySchedule with time capacity tracking."""
    __tablename__ = "study_schedule_days"
    __table_args__ = (
        UniqueConstraint("schedule_id", "plan_date", name="uq_study_schedule_days_schedule_date"),
        CheckConstraint(
            "available_minutes >= 0 AND available_minutes <= 720",
            name="ck_study_schedule_days_available_range",
        ),
        CheckConstraint("planned_minutes >= 0", name="ck_study_schedule_days_planned_non_negative"),
        CheckConstraint(
            "completed_minutes >= 0",
            name="ck_study_schedule_days_completed_non_negative",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("study_schedules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    plan_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
        index=True,
    )
    available_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    planned_minutes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    completed_minutes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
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

    schedule: Mapped["StudySchedule"] = relationship(
        "StudySchedule",
        back_populates="days",
    )
    items: Mapped[List["StudyScheduleItem"]] = relationship(
        "StudyScheduleItem",
        back_populates="day",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="StudyScheduleItem.item_order",
    )

    def __repr__(self) -> str:
        return (
            f"<StudyScheduleDay id={self.id} schedule_id={self.schedule_id} "
            f"date={self.plan_date} {self.completed_minutes}/{self.planned_minutes}m>"
        )


class StudyScheduleItem(Base):
    """Scheduled actionable study task linked to a calendar day and user-owned resource."""
    __tablename__ = "study_schedule_items"
    __table_args__ = (
        UniqueConstraint("day_id", "item_order", name="uq_study_schedule_items_day_order"),
        CheckConstraint("item_order >= 1", name="ck_study_schedule_items_order_positive"),
        CheckConstraint("estimated_minutes >= 1", name="ck_study_schedule_items_est_positive"),
        CheckConstraint(
            "priority_score >= 0.0 AND priority_score <= 100.0",
            name="ck_study_schedule_items_score_range",
        ),
        CheckConstraint("reschedule_count >= 0", name="ck_study_schedule_items_resched_non_neg"),
        CheckConstraint(
            "status IN ('pending', 'completed', 'skipped', 'rescheduled')",
            name="ck_study_schedule_items_valid_status",
        ),
        CheckConstraint(
            "priority IN ('high', 'medium', 'low')",
            name="ck_study_schedule_items_valid_priority",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    schedule_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("study_schedules.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    day_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("study_schedule_days.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    item_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    action_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    topic: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    priority: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    priority_score: Mapped[float] = mapped_column(
        Float,
        nullable=False,
    )
    estimated_minutes: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    exam_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("study_exams.id", ondelete="SET NULL"),
        nullable=True,
    )
    document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="SET NULL"),
        nullable=True,
    )
    quiz_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("quizzes.id", ondelete="SET NULL"),
        nullable=True,
    )
    flashcard_set_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("flashcard_sets.id", ondelete="SET NULL"),
        nullable=True,
    )
    learning_session_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("learning_sessions.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_endpoint: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    suggested_payload: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default="pending",
        nullable=False,
        index=True,
    )
    original_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
    )
    reschedule_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default="0",
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    skipped_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    notes: Mapped[Optional[str]] = mapped_column(
        Text,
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
    )

    schedule: Mapped["StudySchedule"] = relationship(
        "StudySchedule",
        back_populates="items",
    )
    day: Mapped["StudyScheduleDay"] = relationship(
        "StudyScheduleDay",
        back_populates="items",
    )

    def __repr__(self) -> str:
        return (
            f"<StudyScheduleItem id={self.id} day_id={self.day_id} "
            f"order={self.item_order} action={self.action_type} status={self.status}>"
        )
