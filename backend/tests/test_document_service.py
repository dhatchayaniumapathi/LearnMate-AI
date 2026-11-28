"""Unit tests for the hardened document validation and storage service.

Tests ZIP archive safety, streaming chunking, size limits, format signatures,
filename sanitization, cleanup guarantees, concurrency, and event loop responsiveness.
Operates completely in-memory or on local temporary directories without connecting to Neon.
"""
import asyncio
import io
import os
import struct
import zipfile
from pathlib import Path
from typing import AsyncGenerator, Callable, List, Optional

import pytest

from app.core.config import settings
from app.services.document_service import (
    CHUNK_SIZE,
    DocumentValidationError,
    EmptyFileError,
    EncryptedArchiveError,
    FileTooLargeError,
    InvalidFileSignatureError,
    InvalidFileTypeError,
    UnsafeFilenameError,
    ZipBombError,
    validate_and_save_upload_stream,
    validate_document_upload,
    validate_file_extension,
    validate_filename_security,
    validate_file_size,
    validate_zip_archive_security,
)

pytestmark = pytest.mark.anyio


# ==============================================================================
# Stream Test Helpers & Fixtures
# ==============================================================================

class AsyncMockUploadFile:
    """Simulates FastAPI UploadFile with async read() method."""

    def __init__(self, data: bytes, filename: str = "document.pdf"):
        self._bio = io.BytesIO(data)
        self.filename = filename

    async def read(self, size: int = -1) -> bytes:
        return self._bio.read(size)


class InterruptedAsyncStream:
    """Simulates an unexpected stream disconnect or network failure during upload."""

    def __init__(self, fail_after_chunks: int = 2, chunk_data: bytes = b"%PDF-" + b"X" * (64 * 1024)):
        self.fail_after_chunks = fail_after_chunks
        self.chunk_data = chunk_data
        self.chunks_read = 0
        self.filename = "interrupted.pdf"

    async def read(self, size: int = -1) -> bytes:
        if self.chunks_read >= self.fail_after_chunks:
            raise ConnectionResetError("Simulated client connection drop")
        self.chunks_read += 1
        return self.chunk_data


def make_valid_docx_bytes() -> bytes:
    """Create minimal valid in-memory DOCX archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types></Types>')
        zf.writestr("word/document.xml", '<?xml version="1.0"?><w:document></w:document>')
    return buf.getvalue()


def make_valid_pptx_bytes() -> bytes:
    """Create minimal valid in-memory PPTX archive."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types></Types>')
        zf.writestr("ppt/presentation.xml", '<?xml version="1.0"?><p:presentation></p:presentation>')
    return buf.getvalue()


# ==============================================================================
# Test Cases
# ==============================================================================

async def test_01_valid_pdf_upload(tmp_path: Path):
    """1. Verify valid PDF upload streams successfully, stores file, and returns correct metadata."""
    pdf_bytes = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    upload = AsyncMockUploadFile(pdf_bytes, filename="Calculus_Syllabus.pdf")

    result = await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert result["file_type"] == "pdf"
    assert result["original_filename"] == "Calculus_Syllabus.pdf"
    assert result["filename"].endswith(".pdf")
    assert result["file_size"] == len(pdf_bytes)
    assert Path(result["file_path"]).exists()
    assert Path(result["file_path"]).read_bytes() == pdf_bytes


async def test_02_valid_docx_upload(tmp_path: Path):
    """2. Verify valid DOCX upload passes ZIP structural inspection and saves file."""
    docx_bytes = make_valid_docx_bytes()
    upload = AsyncMockUploadFile(docx_bytes, filename="Study_Notes.docx")

    result = await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert result["file_type"] == "docx"
    assert result["original_filename"] == "Study_Notes.docx"
    assert result["filename"].endswith(".docx")
    assert result["file_size"] == len(docx_bytes)
    assert Path(result["file_path"]).exists()


async def test_03_valid_pptx_upload(tmp_path: Path):
    """3. Verify valid PPTX upload passes ZIP structural inspection and saves file."""
    pptx_bytes = make_valid_pptx_bytes()
    upload = AsyncMockUploadFile(pptx_bytes, filename="Week_03_Slides.pptx")

    result = await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert result["file_type"] == "pptx"
    assert result["original_filename"] == "Week_03_Slides.pptx"
    assert result["filename"].endswith(".pptx")
    assert result["file_size"] == len(pptx_bytes)
    assert Path(result["file_path"]).exists()


async def test_04_empty_file_rejection(tmp_path: Path):
    """4. Verify empty files (0 bytes) are rejected with EmptyFileError."""
    upload = AsyncMockUploadFile(b"", filename="empty.pdf")

    with pytest.raises(EmptyFileError, match="Uploaded file is empty"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    # Assert no files were created in destination
    assert len(list(tmp_path.iterdir())) == 0


async def test_05_oversized_stream_rejection(tmp_path: Path, monkeypatch):
    """5. Verify stream exceeding MAX_UPLOAD_SIZE_MB aborts immediately during read without saving."""
    # Temporarily set max upload size to 1 MB for fast test execution
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_MB", 1)

    class OversizedStream:
        def __init__(self):
            self.filename = "oversized.pdf"
            # 25 chunks * 64 KB = 1.6 MB (exceeds 1 MB)
            self.remaining = 25

        async def read(self, size: int = CHUNK_SIZE) -> bytes:
            if self.remaining <= 0:
                return b""
            self.remaining -= 1
            return b"%PDF-" + b"A" * (CHUNK_SIZE - 5)

    stream = OversizedStream()
    with pytest.raises(FileTooLargeError, match="exceeds maximum allowed limit"):
        await validate_and_save_upload_stream(stream, upload_dir=str(tmp_path))

    # Assert temporary file was cleaned up and no final file exists
    assert len(list(tmp_path.iterdir())) == 0


async def test_06_unsupported_extension_rejection(tmp_path: Path):
    """6. Verify unsupported file extensions (.exe, .txt, .png) are rejected with InvalidFileTypeError."""
    bad_files = [
        ("malicious.exe", b"MZ\x90\x00"),
        ("notes.txt", b"plain text content"),
        ("diagram.png", b"\x89PNG\r\n\x1a\n"),
        ("script.py", b"print('hello')"),
    ]
    for name, data in bad_files:
        upload = AsyncMockUploadFile(data, filename=name)
        with pytest.raises(InvalidFileTypeError, match="Unsupported file extension"):
            await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_07_invalid_file_signature_rejection(tmp_path: Path):
    """7. Verify files with spoofed extensions but invalid magic bytes are rejected."""
    # File named .pdf but containing plain text
    fake_pdf = AsyncMockUploadFile(b"Hello this is not a PDF file at all", filename="fake.pdf")
    with pytest.raises(InvalidFileSignatureError, match="PDF header signature"):
        await validate_and_save_upload_stream(fake_pdf, upload_dir=str(tmp_path))

    # File named .docx but containing non-zip text
    fake_docx = AsyncMockUploadFile(b"Not a zip file", filename="fake.docx")
    with pytest.raises(InvalidFileSignatureError, match="Microsoft Word"):
        await validate_and_save_upload_stream(fake_docx, upload_dir=str(tmp_path))

    # File named .docx with valid ZIP header, but lacking Word structure
    bad_zip_buf = io.BytesIO()
    with zipfile.ZipFile(bad_zip_buf, "w") as zf:
        zf.writestr("random.txt", "hello")
    spoofed_docx = AsyncMockUploadFile(bad_zip_buf.getvalue(), filename="spoofed.docx")
    with pytest.raises(InvalidFileSignatureError, match="lacks valid Microsoft Word"):
        await validate_and_save_upload_stream(spoofed_docx, upload_dir=str(tmp_path))


async def test_08_zip_entry_count_limit(tmp_path: Path, monkeypatch):
    """8. Verify ZIP archives exceeding MAX_ZIP_ENTRIES are rejected with ZipBombError."""
    # Set limit to 10 entries for fast, safe test execution
    monkeypatch.setattr(settings, "MAX_ZIP_ENTRIES", 10)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<document></document>")
        for i in range(15):
            zf.writestr(f"word/extra_{i}.xml", "x")

    upload = AsyncMockUploadFile(buf.getvalue(), filename="too_many_entries.docx")
    with pytest.raises(ZipBombError, match="exceeding maximum safe limit"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_09_zip_total_uncompressed_size_limit(tmp_path: Path, monkeypatch):
    """9. Verify ZIP archives exceeding MAX_ZIP_UNCOMPRESSED_BYTES are rejected with ZipBombError."""
    # Set uncompressed limit to 50 KB
    monkeypatch.setattr(settings, "MAX_ZIP_UNCOMPRESSED_BYTES", 50 * 1024)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<document></document>")
        # Write 80 KB uncompressed
        zf.writestr("word/huge.xml", b"A" * (80 * 1024))

    upload = AsyncMockUploadFile(buf.getvalue(), filename="huge_uncompressed.docx")
    with pytest.raises(ZipBombError, match="Total uncompressed archive size"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_10_zip_compression_ratio_limit(tmp_path: Path, monkeypatch):
    """10. Verify ZIP archives exceeding MAX_ZIP_COMPRESSION_RATIO are rejected with ZipBombError."""
    # Set compression ratio limit to 10.0
    monkeypatch.setattr(settings, "MAX_ZIP_COMPRESSION_RATIO", 10.0)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<document></document>")
        # Repeating zeros compress at > 100:1 ratio
        zf.writestr("word/bomb.xml", b"0" * (100 * 1024))

    upload = AsyncMockUploadFile(buf.getvalue(), filename="zip_bomb_ratio.docx")
    with pytest.raises(ZipBombError, match="compression ratio"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_11_encrypted_zip_rejection(tmp_path: Path):
    """11. Verify password-protected / encrypted ZIP archives are rejected with EncryptedArchiveError."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<document></document>")
        zf.writestr("word/confidential.xml", b"encrypted content")

    # Mark word/confidential.xml entry as encrypted using bit 0 of flag_bits in the central directory
    data = bytearray(buf.getvalue())
    cd_sig = b"PK\x01\x02"
    pos = 0
    while True:
        pos = data.find(cd_sig, pos)
        if pos == -1:
            break
        fn_len = struct.unpack("<H", data[pos + 28 : pos + 30])[0]
        fn = bytes(data[pos + 46 : pos + 46 + fn_len])
        if fn == b"word/confidential.xml":
            flags = struct.unpack("<H", data[pos + 8 : pos + 10])[0]
            flags |= 0x1
            data[pos + 8 : pos + 10] = struct.pack("<H", flags)
        pos += 4

    upload = AsyncMockUploadFile(bytes(data), filename="encrypted_notes.docx")
    with pytest.raises(EncryptedArchiveError, match="Encrypted or password-protected"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_12_malformed_zip_rejection(tmp_path: Path):
    """12. Verify truncated or corrupted ZIP archives are rejected with InvalidFileSignatureError."""
    # Truncated PK header
    corrupt_bytes = b"PK\x03\x04" + b"\x00" * 50
    upload = AsyncMockUploadFile(corrupt_bytes, filename="corrupt.docx")

    with pytest.raises(InvalidFileSignatureError, match="Corrupted or malformed archive"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_13_zip_path_traversal_rejection(tmp_path: Path):
    """13. Verify ZIP archives containing path traversal entries (Zip Slip) are rejected."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types></Types>")
        zf.writestr("word/document.xml", "<document></document>")
        # Dangerous Zip Slip member name
        zf.writestr("../../etc/passwd", "evil content")

    upload = AsyncMockUploadFile(buf.getvalue(), filename="zip_slip.docx")
    with pytest.raises(UnsafeFilenameError, match="Suspicious path traversal entry in archive"):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_14_filename_traversal_rejection(tmp_path: Path):
    """14. Verify path traversal in client filenames is rejected with UnsafeFilenameError."""
    bad_names = [
        "../../etc/passwd.pdf",
        "subdir/lecture.pdf",
        "subdir\\lecture.pdf",
        "lecture\x00hidden.pdf",
        "....//....//file.pdf",
    ]
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>%%EOF"
    for name in bad_names:
        upload = AsyncMockUploadFile(pdf_bytes, filename=name)
        with pytest.raises(UnsafeFilenameError):
            await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    assert len(list(tmp_path.iterdir())) == 0


async def test_15_cleanup_after_failed_validation(tmp_path: Path):
    """15. Verify all temporary files (.tmp*) are cleanly deleted when validation fails."""
    # Trigger failure via invalid signature after streaming begins
    garbage_bytes = b"This is not a PDF at all" + b"X" * (128 * 1024)
    upload = AsyncMockUploadFile(garbage_bytes, filename="bad_signature.pdf")

    with pytest.raises(InvalidFileSignatureError):
        await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    # Assert no temporary files or destination files leaked
    remaining_files = list(tmp_path.iterdir())
    assert len(remaining_files) == 0, f"Temporary file leak detected: {remaining_files}"


async def test_16_cleanup_after_simulated_stream_interruption(tmp_path: Path):
    """16. Verify partial staging files are unlinked when a stream abruptly disconnects."""
    broken_stream = InterruptedAsyncStream(fail_after_chunks=3)

    with pytest.raises(ConnectionResetError, match="Simulated client connection drop"):
        await validate_and_save_upload_stream(broken_stream, upload_dir=str(tmp_path))

    # Assert no partial files leaked on disk
    remaining_files = list(tmp_path.iterdir())
    assert len(remaining_files) == 0, f"Leaked partial files on interrupted stream: {remaining_files}"


async def test_17_existing_files_not_deleted_on_failure(tmp_path: Path):
    """17. Verify pre-existing valid files in the upload directory are preserved when an upload fails."""
    # Pre-create a legitimate existing file
    existing_file = tmp_path / "important_existing_lecture.pdf"
    existing_file.write_bytes(b"%PDF-1.4 existing file content")

    # Run a failing upload
    bad_upload = AsyncMockUploadFile(b"not a pdf", filename="failed_upload.pdf")
    with pytest.raises(InvalidFileSignatureError):
        await validate_and_save_upload_stream(bad_upload, upload_dir=str(tmp_path))

    # Assert existing file is preserved and completely untouched
    assert existing_file.exists()
    assert existing_file.read_bytes() == b"%PDF-1.4 existing file content"
    assert len(list(tmp_path.iterdir())) == 1


async def test_18_concurrent_uploads_unique_storage_filenames(tmp_path: Path):
    """18. Verify simultaneous uploads of identical filenames generate unique, collision-free storage paths."""
    pdf_bytes = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>%%EOF"
    concurrency_count = 10

    async def _upload_worker():
        upload = AsyncMockUploadFile(pdf_bytes, filename="identical_exam_review.pdf")
        return await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))

    results = await asyncio.gather(*[_upload_worker() for _ in range(concurrency_count)])

    storage_filenames = [res["filename"] for res in results]
    storage_paths = [res["file_path"] for res in results]

    # All storage filenames and paths must be unique
    assert len(set(storage_filenames)) == concurrency_count
    assert len(set(storage_paths)) == concurrency_count

    # Every file must exist on disk with matching content
    for path_str in storage_paths:
        p = Path(path_str)
        assert p.exists()
        assert p.read_bytes() == pdf_bytes


async def test_19_event_loop_responsiveness_during_upload(tmp_path: Path):
    """19. Verify async upload does not block the event loop with synchronous disk operations."""
    # Stream a 5 MB file in 64 KB chunks while a background counter ticks on the event loop
    pdf_5mb = b"%PDF-1.4\n" + b"X" * (5 * 1024 * 1024 - 15) + b"\n%%EOF"
    upload = AsyncMockUploadFile(pdf_5mb, filename="large_textbook.pdf")

    counter = 0
    stop_event = asyncio.Event()

    async def _heartbeat():
        nonlocal counter
        while not stop_event.is_set():
            counter += 1
            await asyncio.sleep(0.002)

    heartbeat_task = asyncio.create_task(_heartbeat())

    try:
        result = await validate_and_save_upload_stream(upload, upload_dir=str(tmp_path))
        assert result["file_type"] == "pdf"
    finally:
        stop_event.set()
        await heartbeat_task

    # The background task must have ticked multiple times, proving event loop was not starved
    assert counter > 5, f"Event loop was blocked! Heartbeat counter reached only {counter} ticks."
