"""Create flashcard_sets, flashcards, and flashcard_reviews tables.

Revision ID: 0006_create_flashcard_tables
Revises: 0005_create_quiz_tables
Create Date: 2026-12-01 11:20:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0006_create_flashcard_tables"
down_revision: Union[str, None] = "0005_create_quiz_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create flashcard_sets table
    op.create_table(
        "flashcard_sets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=True),
        sa.Column("card_type", sa.String(length=30), nullable=False),
        sa.Column("difficulty", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_flashcard_sets_user_id"), "flashcard_sets", ["user_id"], unique=False)
    op.create_index(op.f("ix_flashcard_sets_document_id"), "flashcard_sets", ["document_id"], unique=False)
    op.create_index(op.f("ix_flashcard_sets_card_type"), "flashcard_sets", ["card_type"], unique=False)
    op.create_index(op.f("ix_flashcard_sets_difficulty"), "flashcard_sets", ["difficulty"], unique=False)
    op.create_index(op.f("ix_flashcard_sets_created_at"), "flashcard_sets", ["created_at"], unique=False)

    # 2. Create flashcards table
    op.create_table(
        "flashcards",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("set_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("front_text", sa.Text(), nullable=False),
        sa.Column("back_text", sa.Text(), nullable=False),
        sa.Column("hint", sa.Text(), nullable=True),
        sa.Column("source_reference", sa.String(length=255), nullable=True),
        sa.Column("card_order", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["set_id"], ["flashcard_sets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("set_id", "card_order", name="uq_flashcards_set_order"),
        sa.CheckConstraint("card_order >= 1", name="ck_flashcards_order_positive"),
    )
    op.create_index(op.f("ix_flashcards_set_id"), "flashcards", ["set_id"], unique=False)

    # 3. Create flashcard_reviews table
    op.create_table(
        "flashcard_reviews",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("card_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="new", nullable=False),
        sa.Column("review_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["card_id"], ["flashcards.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("review_count >= 0", name="ck_flashcard_reviews_count_non_negative"),
    )
    op.create_index(op.f("ix_flashcard_reviews_card_id"), "flashcard_reviews", ["card_id"], unique=True)
    op.create_index(op.f("ix_flashcard_reviews_user_id"), "flashcard_reviews", ["user_id"], unique=False)
    op.create_index(op.f("ix_flashcard_reviews_status"), "flashcard_reviews", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_flashcard_reviews_status"), table_name="flashcard_reviews")
    op.drop_index(op.f("ix_flashcard_reviews_user_id"), table_name="flashcard_reviews")
    op.drop_index(op.f("ix_flashcard_reviews_card_id"), table_name="flashcard_reviews")
    op.drop_table("flashcard_reviews")

    op.drop_index(op.f("ix_flashcards_set_id"), table_name="flashcards")
    op.drop_table("flashcards")

    op.drop_index(op.f("ix_flashcard_sets_created_at"), table_name="flashcard_sets")
    op.drop_index(op.f("ix_flashcard_sets_difficulty"), table_name="flashcard_sets")
    op.drop_index(op.f("ix_flashcard_sets_card_type"), table_name="flashcard_sets")
    op.drop_index(op.f("ix_flashcard_sets_document_id"), table_name="flashcard_sets")
    op.drop_index(op.f("ix_flashcard_sets_user_id"), table_name="flashcard_sets")
    op.drop_table("flashcard_sets")
