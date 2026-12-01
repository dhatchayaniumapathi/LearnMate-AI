"""Create student_learning_profiles table for Phase 5.1.

Revision ID: 0007_create_student_learning_profiles
Revises: 0006_create_flashcard_tables
Create Date: 2026-12-01 11:45:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0007_create_student_learning_profiles"
down_revision: Union[str, None] = "0006_create_flashcard_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "student_learning_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("preferred_explanation_style", sa.String(length=30), server_default="simple", nullable=False),
        sa.Column("preferred_difficulty", sa.String(length=20), server_default="intermediate", nullable=False),
        sa.Column("daily_study_goal_minutes", sa.Integer(), server_default="30", nullable=False),
        sa.Column("learning_goals", sa.JSON(), nullable=False),
        sa.Column("subjects_of_interest", sa.JSON(), nullable=False),
        sa.Column("preferred_language", sa.String(length=50), server_default="English", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint(
            "daily_study_goal_minutes >= 5 AND daily_study_goal_minutes <= 720",
            name="ck_learning_profiles_daily_goal_range",
        ),
    )
    op.create_index(
        op.f("ix_student_learning_profiles_user_id"),
        "student_learning_profiles",
        ["user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_student_learning_profiles_user_id"), table_name="student_learning_profiles")
    op.drop_table("student_learning_profiles")
