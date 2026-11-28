"""Focused test suite for DocumentIndexState SQLAlchemy model and Alembic migration 0003."""
import asyncio
import importlib.util
from pathlib import Path
import sqlite3
import uuid
import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, selectinload

from app.db.models import Base, Document, DocumentIndexState, User

pytestmark = pytest.mark.anyio


def _load_migration(filename: str):
    """Load an Alembic migration module from file path."""
    migration_path = Path(__file__).parent.parent / "alembic" / "versions" / filename
    spec = importlib.util.spec_from_file_location(filename.replace(".py", ""), migration_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# ==============================================================================
# Model Registration & Schema Inspection Tests
# ==============================================================================

async def test_document_index_state_registered_in_metadata():
    """Verify DocumentIndexState is correctly registered in Base.metadata."""
    assert "document_index_states" in Base.metadata.tables
    table = Base.metadata.tables["document_index_states"]

    # Check primary key
    assert len(table.primary_key.columns) == 1
    assert "document_id" in table.primary_key.columns

    # Check foreign key to documents.id with CASCADE
    fk = list(table.foreign_keys)[0]
    assert fk.target_fullname == "documents.id"
    assert fk.ondelete == "CASCADE"

    # Check expected columns
    expected_columns = {
        "document_id",
        "active_version",
        "target_version",
        "stale_cleanup_version",
        "status",
        "total_chunks",
        "batches_total",
        "batches_completed",
        "last_error",
        "created_at",
        "updated_at",
    }
    assert expected_columns.issubset(set(table.columns.keys()))


async def test_document_index_state_field_defaults():
    """Verify DocumentIndexState default values upon instantiation."""
    doc_id = uuid.uuid4()
    state = DocumentIndexState(document_id=doc_id)

    assert state.document_id == doc_id
    assert state.active_version == 0
    assert state.target_version is None
    assert state.stale_cleanup_version is None
    assert state.status == "idle"
    assert state.total_chunks == 0
    assert state.batches_total == 0
    assert state.batches_completed == 0
    assert state.last_error is None
    assert "active_version=0" in repr(state)
    assert "status=idle" in repr(state)


async def test_document_and_index_state_relationship():
    """Verify bidirectional 1-to-1 relationship between Document and DocumentIndexState."""
    def _run_relationship_test():
        sync_engine = create_engine("sqlite:///:memory:", echo=False)
        Base.metadata.create_all(sync_engine)

        saved_doc_id = uuid.uuid4()
        with Session(sync_engine, expire_on_commit=False) as session:
            user = User(
                id=uuid.uuid4(),
                email="test_rel@example.com",
                name="Relation Test User",
                hashed_password="hashed_secret_test",
            )
            session.add(user)
            session.flush()

            doc = Document(
                id=saved_doc_id,
                user_id=user.id,
                filename="lecture.pdf",
                original_filename="Lecture 1.pdf",
                file_path="/tmp/lecture.pdf",
                file_type="pdf",
                file_size=1024,
                processing_status="pending",
            )
            session.add(doc)
            session.flush()

            state = DocumentIndexState(
                document_id=saved_doc_id,
                active_version=0,
                status="idle",
            )
            session.add(state)
            session.commit()

        with Session(sync_engine, expire_on_commit=False) as session:
            queried_doc = session.get(Document, saved_doc_id, options=[selectinload(Document.index_state)])
            assert queried_doc is not None
            assert queried_doc.index_state is not None
            assert queried_doc.index_state.document_id == saved_doc_id
            assert queried_doc.index_state.active_version == 0
            assert queried_doc.index_state.document.id == saved_doc_id

        sync_engine.dispose()

    await asyncio.to_thread(_run_relationship_test)


# ==============================================================================
# Migration Chain & Backfill Logic Tests
# ==============================================================================

async def test_migration_chain_and_down_revision():
    """Verify migration 0003 links cleanly to current head 0002_create_documents_table."""
    migration_0003 = _load_migration("0003_create_document_index_states.py")
    migration_0002 = _load_migration("0002_create_documents_table.py")

    assert migration_0003.revision == "0003_create_document_index_states"
    assert migration_0003.down_revision == "0002_create_documents_table"
    assert migration_0002.revision == "0002_create_documents_table"
    assert hasattr(migration_0003, "upgrade")
    assert hasattr(migration_0003, "downgrade")


async def test_migration_backfill_historical_documents_active_version_zero():
    """Verify historical documents are backfilled with active_version = 0 and status = 'idle'.

    Even if a historical document has processing_status = 'completed' from Process 5,
    it must be backfilled with active_version = 0 because ChromaDB vector indexing
    has not yet been run.
    """
    def _run_backfill_test():
        conn = sqlite3.connect(":memory:")
        cur = conn.cursor()

        # Create users and documents tables
        cur.execute("""
            CREATE TABLE users (
                id VARCHAR(36) PRIMARY KEY,
                email VARCHAR(255) NOT NULL,
                name VARCHAR(100) NOT NULL,
                hashed_password VARCHAR(255) NOT NULL,
                is_active BOOLEAN NOT NULL DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        cur.execute("""
            CREATE TABLE documents (
                id VARCHAR(36) PRIMARY KEY,
                user_id VARCHAR(36) NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                filename VARCHAR(255) NOT NULL,
                original_filename VARCHAR(255) NOT NULL,
                file_path VARCHAR(500) NOT NULL,
                file_type VARCHAR(50) NOT NULL,
                file_size BIGINT NOT NULL,
                processing_status VARCHAR(50) DEFAULT 'pending' NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # Insert historical documents in various Process 5 states
        user_id = str(uuid.uuid4())
        doc1_id = str(uuid.uuid4())  # Process 5 completed
        doc2_id = str(uuid.uuid4())  # Process 4 extracted
        doc3_id = str(uuid.uuid4())  # Process 1 pending

        cur.execute(f"INSERT INTO users (id, email, name, hashed_password) VALUES ('{user_id}', 'hist@example.com', 'User', 'pwd');")
        cur.execute(f"INSERT INTO documents (id, user_id, filename, original_filename, file_path, file_type, file_size, processing_status) VALUES ('{doc1_id}', '{user_id}', 'doc1.pdf', 'doc1.pdf', '/tmp/1', 'pdf', 100, 'completed');")
        cur.execute(f"INSERT INTO documents (id, user_id, filename, original_filename, file_path, file_type, file_size, processing_status) VALUES ('{doc2_id}', '{user_id}', 'doc2.pdf', 'doc2.pdf', '/tmp/2', 'pdf', 200, 'extracted');")
        cur.execute(f"INSERT INTO documents (id, user_id, filename, original_filename, file_path, file_type, file_size, processing_status) VALUES ('{doc3_id}', '{user_id}', 'doc3.pdf', 'doc3.pdf', '/tmp/3', 'pdf', 300, 'pending');")
        conn.commit()

        # Create document_index_states table matching migration 0003
        cur.execute("""
            CREATE TABLE document_index_states (
                document_id VARCHAR(36) PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
                active_version INTEGER NOT NULL DEFAULT 0,
                target_version INTEGER,
                stale_cleanup_version INTEGER,
                status VARCHAR(50) NOT NULL DEFAULT 'idle',
                total_chunks INTEGER NOT NULL DEFAULT 0,
                batches_total INTEGER NOT NULL DEFAULT 0,
                batches_completed INTEGER NOT NULL DEFAULT 0,
                last_error TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # Execute the exact backfill query from migration 0003
        cur.execute("""
            INSERT INTO document_index_states (document_id, active_version, status, created_at, updated_at)
            SELECT id,
                   0,
                   'idle',
                   CURRENT_TIMESTAMP,
                   CURRENT_TIMESTAMP
            FROM documents;
        """)
        conn.commit()

        # Verify backfill results
        cur.execute("SELECT document_id, active_version, status FROM document_index_states ORDER BY active_version;")
        rows = cur.fetchall()
        assert len(rows) == 3
        for row in rows:
            # EVERY historical document must have active_version == 0 and status == 'idle'
            assert row[1] == 0
            assert row[2] == "idle"

        conn.close()

    await asyncio.to_thread(_run_backfill_test)
