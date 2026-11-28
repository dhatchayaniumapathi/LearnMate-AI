"""Create document_index_states table for resilient versioned vector indexing.

Revision ID: 0003_create_document_index_states
Revises: 0002_create_documents_table
Create Date: 2026-11-26 20:30:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0003_create_document_index_states"
down_revision: Union[str, None] = "0002_create_documents_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create document_index_states table
    op.create_table(
        "document_index_states",
        sa.Column("document_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("active_version", sa.Integer(), server_default="0", nullable=False),
        sa.Column("target_version", sa.Integer(), nullable=True),
        sa.Column("stale_cleanup_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=50), server_default="idle", nullable=False),
        sa.Column("total_chunks", sa.Integer(), server_default="0", nullable=False),
        sa.Column("batches_total", sa.Integer(), server_default="0", nullable=False),
        sa.Column("batches_completed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("document_id"),
    )
    op.create_index(
        op.f("ix_document_index_states_status"),
        "document_index_states",
        ["status"],
        unique=False,
    )

    # 2. Backfill existing historical documents with active_version = 0 and status = 'idle'
    # Process 5 'completed' means text chunking is complete, not vector indexing
    op.execute(
        """
        INSERT INTO document_index_states (document_id, active_version, status, created_at, updated_at)
        SELECT id,
               0,
               'idle',
               CURRENT_TIMESTAMP,
               CURRENT_TIMESTAMP
        FROM documents;
        """
    )


def downgrade() -> None:
    # Drop index and table
    op.drop_index(op.f("ix_document_index_states_status"), table_name="document_index_states")
    op.drop_table("document_index_states")
