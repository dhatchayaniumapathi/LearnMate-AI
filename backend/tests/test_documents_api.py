"""Unit tests for the Document Management API endpoints.

Tests:
1. Route registration and OpenAPI schema paths.
2. Unauthenticated access rejection (401 Unauthorized).
3. POST /documents/upload - successful PDF upload, metadata persistence, path exclusion.
4. POST /documents/upload - successful DOCX upload.
5. POST /documents/upload - rejection of unsupported file extensions (415).
6. POST /documents/upload - rejection of invalid signatures / corrupt content (400).
7. POST /documents/upload - rejection of empty files (400).
8. POST /documents/upload - database failure triggers compensating physical file deletion (500).
9. GET /documents/ - retrieves only the authenticated user's documents (strict ownership).
10. GET /documents/{id} - retrieves document details without exposing filesystem path.
11. GET /documents/{id} - returns 404 for non-existent document or another user's document.
12. DELETE /documents/{id} - deletes database record and removes physical file.
13. DELETE /documents/{id} - returns 404 when document belongs to another user.
14. DELETE /documents/{id} - safely succeeds even if physical file was already missing.
"""
import io
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import AsyncGenerator, List, Optional
from unittest.mock import AsyncMock, MagicMock

import pytest
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_current_active_user
from app.core.config import settings
from app.core.database import get_db
from app.db.models.document import Document
from app.db.models.user import User
from app.main import app

pytestmark = pytest.mark.anyio


# ==============================================================================
# Test Fixtures & In-Memory Mocks
# ==============================================================================

@pytest.fixture
def test_user() -> User:
    """Create a mock authenticated user."""
    user = User(
        id=uuid.uuid4(),
        email="student@university.edu",
        name="Test Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    return user


@pytest.fixture
def other_user() -> User:
    """Create a second distinct user for cross-user isolation tests."""
    user = User(
        id=uuid.uuid4(),
        email="other@university.edu",
        name="Other Student",
        hashed_password="hashed_test_password",
        is_active=True,
    )
    return user


def make_test_document(user_id: uuid.UUID, filename: str = "test.pdf", file_type: str = "pdf", file_size: int = 1024, storage_path: str = "/var/secret/test.pdf") -> Document:
    """Helper to instantiate Document model instances."""
    doc = Document(
        id=uuid.uuid4(),
        user_id=user_id,
        filename=f"{uuid.uuid4().hex}_{filename}",
        original_filename=filename,
        file_path=storage_path,
        file_type=file_type,
        file_size=file_size,
        processing_status="pending",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    return doc


def make_valid_docx_bytes() -> bytes:
    """Generate minimal valid DOCX archive in memory."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types></Types>')
        zf.writestr("word/document.xml", '<?xml version="1.0"?><w:document></w:document>')
    return buf.getvalue()


# ==============================================================================
# Unit Test Cases
# ==============================================================================

async def test_01_routes_registered_in_openapi():
    """Verify all four document endpoints are mounted under /api/v1/documents."""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/api/v1/openapi.json")
        assert resp.status_code == 200
        schema = resp.json()
        paths = schema.get("paths", {})

        assert "/api/v1/documents/upload" in paths
        assert "post" in paths["/api/v1/documents/upload"]

        assert "/api/v1/documents/" in paths
        assert "get" in paths["/api/v1/documents/"]

        assert "/api/v1/documents/{document_id}" in paths
        assert "get" in paths["/api/v1/documents/{document_id}"]
        assert "delete" in paths["/api/v1/documents/{document_id}"]


async def test_02_unauthenticated_requests_return_401():
    """Verify every document endpoint rejects requests lacking authentication with 401."""
    # Ensure no dependency overrides active for auth
    app.dependency_overrides.pop(get_current_active_user, None)
    app.dependency_overrides.pop(get_db, None)

    fake_id = uuid.uuid4()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        # POST /documents/upload
        resp = await client.post("/api/v1/documents/upload")
        assert resp.status_code == 401

        # GET /documents/
        resp = await client.get("/api/v1/documents/")
        assert resp.status_code == 401

        # GET /documents/{id}
        resp = await client.get(f"/api/v1/documents/{fake_id}")
        assert resp.status_code == 401

        # DELETE /documents/{id}
        resp = await client.delete(f"/api/v1/documents/{fake_id}")
        assert resp.status_code == 401


async def test_03_upload_valid_pdf_success(test_user: User, tmp_path: Path):
    """Verify successful PDF upload: creates DB record, writes file, never exposes file_path."""
    async def _mock_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = datetime.now(timezone.utc)
        obj.updated_at = datetime.now(timezone.utc)

    mock_db = MagicMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock(side_effect=_mock_refresh)

    async def _override_user():
        return test_user

    async def _override_db():
        yield mock_db

    # Point upload dir to isolated test tmp_path
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    try:
        app.dependency_overrides[get_current_active_user] = _override_user
        app.dependency_overrides[get_db] = _override_db

        pdf_bytes = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        files = {"file": ("Calculus_Syllabus.pdf", io.BytesIO(pdf_bytes), "application/pdf")}

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 201
        data = resp.json()

        # Verify response structure
        assert "id" in data
        assert data["user_id"] == str(test_user.id)
        assert data["original_filename"] == "Calculus_Syllabus.pdf"
        assert data["file_type"] == "pdf"
        assert data["processing_status"] == "pending"
        assert data["file_size"] == len(pdf_bytes)

        # STRICT SECURITY REQUIREMENT: Never expose absolute filesystem paths
        assert "file_path" not in data

        # Verify DB interaction
        mock_db.add.assert_called_once()
        saved_doc = mock_db.add.call_args[0][0]
        assert saved_doc.user_id == test_user.id
        assert saved_doc.file_type == "pdf"
        assert Path(saved_doc.file_path).exists()
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_04_upload_valid_docx_success(test_user: User, tmp_path: Path):
    """Verify successful DOCX upload."""
    async def _mock_refresh(obj):
        obj.id = uuid.uuid4()
        obj.created_at = datetime.now(timezone.utc)
        obj.updated_at = datetime.now(timezone.utc)

    mock_db = MagicMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock()
    mock_db.refresh = AsyncMock(side_effect=_mock_refresh)

    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        docx_bytes = make_valid_docx_bytes()
        files = {"file": ("Lecture_Notes.docx", io.BytesIO(docx_bytes), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 201
        data = resp.json()
        assert data["file_type"] == "docx"
        assert data["original_filename"] == "Lecture_Notes.docx"
        assert "file_path" not in data
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_05_upload_unsupported_extension_rejected(test_user: User):
    """Verify unsupported file extensions (.exe) are rejected with 415 Unsupported Media Type."""
    app.dependency_overrides[get_current_active_user] = lambda: test_user
    app.dependency_overrides[get_db] = lambda: MagicMock()

    try:
        files = {"file": ("malicious.exe", io.BytesIO(b"MZ\x90\x00"), "application/octet-stream")}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 415
        assert "Unsupported file extension" in resp.json()["detail"]
    finally:
        app.dependency_overrides.clear()


async def test_06_upload_invalid_signature_rejected(test_user: User, tmp_path: Path):
    """Verify spoofed extension with invalid magic bytes is rejected with 400 Bad Request."""
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: MagicMock()

        # Text pretending to be a PDF
        files = {"file": ("fake.pdf", io.BytesIO(b"This is not a real PDF file!"), "application/pdf")}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 400
        assert "PDF header signature" in resp.json()["detail"]
        # Confirm no file leaked in storage
        assert len(list(tmp_path.iterdir())) == 0
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_07_upload_empty_file_rejected(test_user: User, tmp_path: Path):
    """Verify empty 0-byte file is rejected with 400 Bad Request."""
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: MagicMock()

        files = {"file": ("empty.pdf", io.BytesIO(b""), "application/pdf")}
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 400
        assert "empty" in resp.json()["detail"].lower()
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_08_upload_db_failure_cleans_up_file(test_user: User, tmp_path: Path):
    """Verify newly stored physical file is deleted if DB commit fails."""
    mock_db = MagicMock()
    mock_db.add = MagicMock()
    mock_db.commit = AsyncMock(side_effect=RuntimeError("Simulated database outage"))
    mock_db.rollback = AsyncMock()

    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        pdf_bytes = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
        files = {"file": ("FailedCommit.pdf", io.BytesIO(pdf_bytes), "application/pdf")}

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post("/api/v1/documents/upload", files=files)

        assert resp.status_code == 500
        mock_db.rollback.assert_called_once()

        # The newly stored file MUST have been cleaned up
        remaining_files = list(tmp_path.iterdir())
        assert len(remaining_files) == 0, f"Leaked file in upload dir: {remaining_files}"
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_09_list_documents_strict_ownership(test_user: User, other_user: User):
    """Verify GET /documents/ returns only documents belonging to current_user.id."""
    doc1 = make_test_document(user_id=test_user.id, filename="user1_doc1.pdf")
    doc2 = make_test_document(user_id=test_user.id, filename="user1_doc2.docx", file_type="docx")

    mock_db = MagicMock()
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [doc1, doc2]
    mock_db.execute = AsyncMock(return_value=mock_result)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get("/api/v1/documents/")

        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 2
        assert data[0]["original_filename"] == "user1_doc1.pdf"
        assert data[1]["original_filename"] == "user1_doc2.docx"

        # Verify file_path is NOT exposed in list response
        for item in data:
            assert "file_path" not in item
            assert item["user_id"] == str(test_user.id)
    finally:
        app.dependency_overrides.clear()


async def test_10_get_document_success(test_user: User):
    """Verify GET /documents/{id} returns document details without file_path."""
    doc = make_test_document(user_id=test_user.id, filename="Biology.pdf")

    mock_db = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = doc
    mock_db.execute = AsyncMock(return_value=mock_result)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/v1/documents/{doc.id}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == str(doc.id)
        assert data["original_filename"] == "Biology.pdf"
        assert "file_path" not in data
    finally:
        app.dependency_overrides.clear()


async def test_11_get_document_not_found_returns_404(test_user: User):
    """Verify GET /documents/{id} returns 404 when document doesn't exist or belongs to another user."""
    mock_db = MagicMock()
    mock_result = MagicMock()
    # Simulates query returning None (e.g. document owned by different user)
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        fake_id = uuid.uuid4()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.get(f"/api/v1/documents/{fake_id}")

        assert resp.status_code == 404
        assert resp.json()["detail"] == "Document not found."
    finally:
        app.dependency_overrides.clear()


async def test_12_delete_document_success(test_user: User, tmp_path: Path):
    """Verify DELETE /documents/{id} removes DB record and deletes physical file from disk."""
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    # Create real physical file in tmp_path
    disk_file = tmp_path / "actual_file.pdf"
    disk_file.write_bytes(b"%PDF-1.7\n...")

    doc = make_test_document(user_id=test_user.id, filename="actual_file.pdf", storage_path=str(disk_file))

    mock_db = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = doc
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.delete = AsyncMock()
    mock_db.commit = AsyncMock()

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.delete(f"/api/v1/documents/{doc.id}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["message"] == "Document deleted successfully."
        assert data["id"] == str(doc.id)

        # Verify DB delete was called
        mock_db.delete.assert_called_once_with(doc)
        mock_db.commit.assert_called_once()

        # Verify physical file was deleted from disk
        assert not disk_file.exists()
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()


async def test_13_delete_document_not_found_returns_404(test_user: User):
    """Verify DELETE /documents/{id} returns 404 when document is not owned by user."""
    mock_db = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = None
    mock_db.execute = AsyncMock(return_value=mock_result)

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        fake_id = uuid.uuid4()
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.delete(f"/api/v1/documents/{fake_id}")

        assert resp.status_code == 404
        assert resp.json()["detail"] == "Document not found."
    finally:
        app.dependency_overrides.clear()


async def test_14_delete_document_safe_when_physical_file_missing(test_user: User, tmp_path: Path):
    """Verify DELETE /documents/{id} cleanly deletes DB record even if file on disk was missing."""
    orig_upload_dir = settings.UPLOAD_DIR
    settings.UPLOAD_DIR = str(tmp_path)

    missing_path = tmp_path / "already_missing.pdf"
    doc = make_test_document(user_id=test_user.id, storage_path=str(missing_path))

    mock_db = MagicMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = doc
    mock_db.execute = AsyncMock(return_value=mock_result)
    mock_db.delete = AsyncMock()
    mock_db.commit = AsyncMock()

    try:
        app.dependency_overrides[get_current_active_user] = lambda: test_user
        app.dependency_overrides[get_db] = lambda: mock_db

        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.delete(f"/api/v1/documents/{doc.id}")

        assert resp.status_code == 200
        mock_db.delete.assert_called_once_with(doc)
        mock_db.commit.assert_called_once()
    finally:
        settings.UPLOAD_DIR = orig_upload_dir
        app.dependency_overrides.clear()
