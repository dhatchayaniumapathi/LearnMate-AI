"""Create study_exams, study_schedules, study_schedule_days, and study_schedule_items tables.

Revision ID: 0010_create_study_planner_tables
Revises: 0009_add_sm2_flashcard_scheduling
Create Date: 2026-12-04 18:20:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0010_create_study_planner_tables"
down_revision: Union[str, None] = "0009_add_sm2_flashcard_scheduling"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. study_exams
    op.create_table(
        "study_exams",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("exam_date", sa.Date(), nullable=False),
        sa.Column("priority_weight", sa.Integer(), server_default="3", nullable=False),
        sa.Column("document_ids", sa.JSON(), nullable=True),
        sa.Column("topics", sa.JSON(), nullable=False),
        sa.Column("is_archived", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "priority_weight >= 1 AND priority_weight <= 5",
            name="ck_study_exams_priority_weight_range",
        ),
    )
    op.create_index(op.f("ix_study_exams_user_id"), "study_exams", ["user_id"], unique=False)
    op.create_index(op.f("ix_study_exams_exam_date"), "study_exams", ["exam_date"], unique=False)

    # 2. study_schedules
    op.create_table(
        "study_schedules",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("daily_minutes_default", sa.Integer(), server_default="30", nullable=False),
        sa.Column("weekday_minutes_overrides", sa.JSON(), nullable=True),
        sa.Column("timezone_name", sa.String(length=64), server_default="UTC", nullable=False),
        sa.Column("exam_ids", sa.JSON(), nullable=True),
        sa.Column("last_generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("end_date >= start_date", name="ck_study_schedules_valid_date_range"),
        sa.CheckConstraint(
            "daily_minutes_default >= 5 AND daily_minutes_default <= 720",
            name="ck_study_schedules_daily_minutes_range",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'archived', 'completed')",
            name="ck_study_schedules_valid_status",
        ),
    )
    op.create_index(op.f("ix_study_schedules_user_id"), "study_schedules", ["user_id"], unique=False)
    op.create_index("ix_study_schedules_user_status", "study_schedules", ["user_id", "status"], unique=False)

    # 3. study_schedule_days
    op.create_table(
        "study_schedule_days",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("schedule_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("plan_date", sa.Date(), nullable=False),
        sa.Column("available_minutes", sa.Integer(), nullable=False),
        sa.Column("planned_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completed_minutes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["schedule_id"], ["study_schedules.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("schedule_id", "plan_date", name="uq_study_schedule_days_schedule_date"),
        sa.CheckConstraint(
            "available_minutes >= 0 AND available_minutes <= 720",
            name="ck_study_schedule_days_available_range",
        ),
        sa.CheckConstraint("planned_minutes >= 0", name="ck_study_schedule_days_planned_non_negative"),
        sa.CheckConstraint(
            "completed_minutes >= 0",
            name="ck_study_schedule_days_completed_non_negative",
        ),
    )
    op.create_index(op.f("ix_study_schedule_days_schedule_id"), "study_schedule_days", ["schedule_id"], unique=False)
    op.create_index(op.f("ix_study_schedule_days_plan_date"), "study_schedule_days", ["plan_date"], unique=False)

    # 4. study_schedule_items
    op.create_table(
        "study_schedule_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("schedule_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("day_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("item_order", sa.Integer(), nullable=False),
        sa.Column("action_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=True),
        sa.Column("priority", sa.String(length=20), nullable=False),
        sa.Column("priority_score", sa.Float(), nullable=False),
        sa.Column("estimated_minutes", sa.Integer(), nullable=False),
        sa.Column("exam_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("quiz_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("flashcard_set_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("learning_session_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("target_endpoint", sa.String(length=255), nullable=False),
        sa.Column("suggested_payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("original_date", sa.Date(), nullable=True),
        sa.Column("reschedule_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("skipped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["schedule_id"], ["study_schedules.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["day_id"], ["study_schedule_days.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["exam_id"], ["study_exams.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["quiz_id"], ["quizzes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["flashcard_set_id"], ["flashcard_sets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["learning_session_id"], ["learning_sessions.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("day_id", "item_order", name="uq_study_schedule_items_day_order"),
        sa.CheckConstraint("item_order >= 1", name="ck_study_schedule_items_order_positive"),
        sa.CheckConstraint("estimated_minutes >= 1", name="ck_study_schedule_items_est_positive"),
        sa.CheckConstraint(
            "priority_score >= 0.0 AND priority_score <= 100.0",
            name="ck_study_schedule_items_score_range",
        ),
        sa.CheckConstraint("reschedule_count >= 0", name="ck_study_schedule_items_resched_non_neg"),
        sa.CheckConstraint(
            "status IN ('pending', 'completed', 'skipped', 'rescheduled')",
            name="ck_study_schedule_items_valid_status",
        ),
        sa.CheckConstraint(
            "priority IN ('high', 'medium', 'low')",
            name="ck_study_schedule_items_valid_priority",
        ),
    )
    op.create_index(op.f("ix_study_schedule_items_schedule_id"), "study_schedule_items", ["schedule_id"], unique=False)
    op.create_index(op.f("ix_study_schedule_items_day_id"), "study_schedule_items", ["day_id"], unique=False)
    op.create_index(op.f("ix_study_schedule_items_user_id"), "study_schedule_items", ["user_id"], unique=False)
    op.create_index(op.f("ix_study_schedule_items_status"), "study_schedule_items", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_study_schedule_items_status"), table_name="study_schedule_items")
    op.drop_index(op.f("ix_study_schedule_items_user_id"), table_name="study_schedule_items")
    op.drop_index(op.f("ix_study_schedule_items_day_id"), table_name="study_schedule_items")
    op.drop_index(op.f("ix_study_schedule_items_schedule_id"), table_name="study_schedule_items")
    op.drop_table("study_schedule_items")

    op.drop_index(op.f("ix_study_schedule_days_plan_date"), table_name="study_schedule_days")
    op.drop_index(op.f("ix_study_schedule_days_schedule_id"), table_name="study_schedule_days")
    op.drop_table("study_schedule_days")

    op.drop_index("ix_study_schedules_user_status", table_name="study_schedules")
    op.drop_index(op.f("ix_study_schedules_user_id"), table_name="study_schedules")
    op.drop_table("study_schedules")

    op.drop_index(op.f("ix_study_exams_exam_date"), table_name="study_exams")
    op.drop_index(op.f("ix_study_exams_user_id"), table_name="study_exams")
    op.drop_table("study_exams")
