"""Add SM-2 spaced repetition columns to flashcard_reviews.

Revision ID: 0009_add_sm2_flashcard_scheduling
Revises: 0008_create_learning_sessions_and_messages
Create Date: 2026-12-04 15:25:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0009_add_sm2_flashcard_scheduling"
down_revision: Union[str, None] = "0008_create_learning_sessions_and_messages"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "flashcard_reviews",
        sa.Column("ease_factor", sa.Float(), server_default=sa.text("2.5"), nullable=False),
    )
    op.add_column(
        "flashcard_reviews",
        sa.Column("interval_days", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "flashcard_reviews",
        sa.Column("repetitions", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.add_column(
        "flashcard_reviews",
        sa.Column("next_review_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_flashcard_reviews_ease_factor_min",
        "flashcard_reviews",
        "ease_factor >= 1.3",
    )
    op.create_check_constraint(
        "ck_flashcard_reviews_interval_non_negative",
        "flashcard_reviews",
        "interval_days >= 0",
    )
    op.create_check_constraint(
        "ck_flashcard_reviews_repetitions_non_negative",
        "flashcard_reviews",
        "repetitions >= 0",
    )
    op.create_index(
        op.f("ix_flashcard_reviews_next_review_at"),
        "flashcard_reviews",
        ["next_review_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_flashcard_reviews_next_review_at"), table_name="flashcard_reviews")
    op.drop_constraint(
        "ck_flashcard_reviews_repetitions_non_negative",
        "flashcard_reviews",
        type_="check",
    )
    op.drop_constraint(
        "ck_flashcard_reviews_interval_non_negative",
        "flashcard_reviews",
        type_="check",
    )
    op.drop_constraint(
        "ck_flashcard_reviews_ease_factor_min",
        "flashcard_reviews",
        type_="check",
    )
    op.drop_column("flashcard_reviews", "next_review_at")
    op.drop_column("flashcard_reviews", "repetitions")
    op.drop_column("flashcard_reviews", "interval_days")
    op.drop_column("flashcard_reviews", "ease_factor")
