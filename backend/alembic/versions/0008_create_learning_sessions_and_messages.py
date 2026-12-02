"""Create learning_sessions and learning_messages tables for Phase 5.4.

Revision ID: 0008_create_learning_sessions_and_messages
Revises: 0007_create_student_learning_profiles
Create Date: 2026-12-02 17:40:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0008_create_learning_sessions_and_messages"
down_revision: Union[str, None] = "0007_create_student_learning_profiles"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create learning_sessions table
    op.create_table(
        "learning_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(length=255), server_default="New Learning Session", nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=True),
        sa.Column("document_ids", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_learning_sessions_user_id"), "learning_sessions", ["user_id"], unique=False)
    op.create_index(op.f("ix_learning_sessions_updated_at"), "learning_sessions", ["updated_at"], unique=False)

    # 2. Create learning_messages table
    op.create_table(
        "learning_messages",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("session_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", sa.JSON(), nullable=True),
        sa.Column("context_found", sa.Boolean(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["learning_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "sequence_number", name="uq_learning_messages_session_seq"),
        sa.CheckConstraint("sequence_number >= 1", name="ck_learning_messages_seq_positive"),
        sa.CheckConstraint("role IN ('student', 'tutor')", name="ck_learning_messages_valid_role"),
    )
    op.create_index(op.f("ix_learning_messages_session_id"), "learning_messages", ["session_id"], unique=False)
    op.create_index(op.f("ix_learning_messages_created_at"), "learning_messages", ["created_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_learning_messages_created_at"), table_name="learning_messages")
    op.drop_index(op.f("ix_learning_messages_session_id"), table_name="learning_messages")
    op.drop_table("learning_messages")

    op.drop_index(op.f("ix_learning_sessions_updated_at"), table_name="learning_sessions")
    op.drop_index(op.f("ix_learning_sessions_user_id"), table_name="learning_sessions")
    op.drop_table("learning_sessions")
