"""SQLAlchemy model for document vector index versioning and durable state tracking."""
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.db.models.document import Document


class DocumentIndexState(Base):
    """Tracks durable versioning, batch progress, and crash-recovery state for vector indexing."""
    __tablename__ = "document_index_states"

    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        primary_key=True,
    )
    active_version: Mapped[int] = mapped_column(
        Integer,
        server_default="0",
        default=0,
        nullable=False,
    )
    target_version: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    stale_cleanup_version: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(50),
        server_default="idle",
        default="idle",
        nullable=False,
        index=True,
    )
    total_chunks: Mapped[int] = mapped_column(
        Integer,
        server_default="0",
        default=0,
        nullable=False,
    )
    batches_total: Mapped[int] = mapped_column(
        Integer,
        server_default="0",
        default=0,
        nullable=False,
    )
    batches_completed: Mapped[int] = mapped_column(
        Integer,
        server_default="0",
        default=0,
        nullable=False,
    )
    last_error: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        default=None,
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
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="index_state",
    )

    def __init__(self, **kwargs):
        kwargs.setdefault("active_version", 0)
        kwargs.setdefault("status", "idle")
        kwargs.setdefault("total_chunks", 0)
        kwargs.setdefault("batches_total", 0)
        kwargs.setdefault("batches_completed", 0)
        super().__init__(**kwargs)

    def __repr__(self) -> str:
        return (
            f"<DocumentIndexState document_id={self.document_id} "
            f"active_version={self.active_version} target_version={self.target_version} "
            f"status={self.status}>"
        )
