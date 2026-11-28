"""Document upload validation, security sanitization, and storage service."""
import asyncio
import inspect
import io
import logging
import os
import re
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Union

from app.core.config import settings

logger = logging.getLogger(__name__)

# Streaming chunk size: 64 KB
CHUNK_SIZE = 64 * 1024


# ==============================================================================
# Domain Exceptions for Document Validation
# ==============================================================================

class DocumentValidationError(ValueError):
    """Base exception for all document upload and validation errors."""
    pass


class EmptyFileError(DocumentValidationError):
    """Raised when an uploaded file contains 0 bytes."""
    pass


class FileTooLargeError(DocumentValidationError):
    """Raised when an uploaded file exceeds the configured size limit."""
    pass


class InvalidFileTypeError(DocumentValidationError):
    """Raised when a file extension is not in the allowed list."""
    pass


class InvalidFileSignatureError(DocumentValidationError):
    """Raised when the file content header/magic bytes do not match the declared type."""
    pass


class UnsafeFilenameError(DocumentValidationError):
    """Raised when a filename contains path traversal sequences, null bytes, or forbidden characters."""
    pass


class EncryptedArchiveError(DocumentValidationError):
    """Raised when a ZIP archive contains password-protected or encrypted entries."""
    pass


class ZipBombError(DocumentValidationError):
    """Raised when a ZIP archive exceeds safety limits for entries, uncompressed size, or compression ratio."""
    pass


# ==============================================================================
# File Validation & Security Functions
# ==============================================================================

def get_allowed_extensions() -> Set[str]:
    """Retrieve normalized, lowercased set of permitted file extensions."""
    raw_extensions = settings.ALLOWED_EXTENSIONS
    if isinstance(raw_extensions, str):
        return {ext.strip().lower().lstrip(".") for ext in raw_extensions.split(",") if ext.strip()}
    return {str(ext).strip().lower().lstrip(".") for ext in raw_extensions if str(ext).strip()}


def validate_filename_security(filename: str) -> None:
    """Enforce strict filename security checks to prevent path traversal and injection attacks.

    Rejects:
    - Empty, whitespace-only, or non-string filenames
    - Null bytes (`\\0`)
    - Directory traversal sequences (`..`)
    - Path separators (`/` or `\\\\`)
    - Hidden / dot-only files (`.`, `..`, `.hidden`)
    """
    if not filename or not isinstance(filename, str) or not filename.strip():
        raise UnsafeFilenameError("Filename cannot be empty or whitespace.")

    clean_name = filename.strip()

    if "\x00" in clean_name:
        raise UnsafeFilenameError("Null byte detected in filename.")

    # Reject explicit directory traversal and directory separators
    if ".." in clean_name or "/" in clean_name or "\\" in clean_name:
        raise UnsafeFilenameError(f"Directory traversal or path separator detected in filename: '{clean_name}'")

    # Reject hidden files or files without a base name
    path_obj = Path(clean_name)
    if clean_name.startswith(".") or not path_obj.stem:
        raise UnsafeFilenameError(f"Filename '{clean_name}' lacks a valid base name.")


def validate_file_extension(filename: str) -> str:
    """Extract, normalize, and validate that the file extension is allowed.

    Returns:
        The normalized extension string in lowercase without leading dot (e.g. 'pdf', 'docx', 'pptx').
    """
    path_obj = Path(filename.strip())
    suffix = path_obj.suffix.lower().lstrip(".")

    if not suffix:
        raise InvalidFileTypeError(f"File '{filename}' has no extension. Allowed types: {', '.join(sorted(get_allowed_extensions()))}")

    allowed = get_allowed_extensions()
    if suffix not in allowed:
        raise InvalidFileTypeError(
            f"Unsupported file extension '.{suffix}'. Allowed extensions are: {', '.join(sorted(allowed))}"
        )

    return suffix


def sanitize_filename(filename: str) -> str:
    """Sanitize original client filename for safe database storage and display.

    - Performs security validation against traversal and forbidden characters.
    - Strips non-alphanumeric characters while preserving hyphens, underscores, and dots.
    - Limits stem length to 200 characters to prevent database overflow.
    """
    validate_filename_security(filename)
    clean_name = filename.strip()
    ext = validate_file_extension(clean_name)
    raw_stem = Path(clean_name).stem

    # Replace special characters with underscores, collapse multiple underscores
    clean_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", raw_stem).strip("._")
    clean_stem = re.sub(r"_+", "_", clean_stem)
    if not clean_stem:
        clean_stem = "document"

    clean_stem = clean_stem[:200]
    return f"{clean_stem}.{ext}"


def validate_file_size(size_bytes: int) -> None:
    """Verify that file size is strictly positive and within configured limits."""
    if size_bytes <= 0:
        raise EmptyFileError("Uploaded file is empty (0 bytes).")

    max_bytes = settings.max_upload_size_bytes
    if size_bytes > max_bytes:
        max_mb = settings.MAX_UPLOAD_SIZE_MB
        actual_mb = size_bytes / (1024 * 1024)
        raise FileTooLargeError(
            f"File size ({actual_mb:.2f} MB) exceeds maximum allowed limit of {max_mb} MB."
        )


def validate_zip_archive_security(zf: zipfile.ZipFile, extension: str) -> None:
    """Inspect ZIP archive metadata to prevent zip bombs, encrypted entries, and path traversal.

    Enforces:
    1. Maximum archive entry count (settings.MAX_ZIP_ENTRIES).
    2. Rejection of encrypted / password-protected entries (flag_bits & 0x1).
    3. Rejection of entry path traversal (Zip Slip vulnerability).
    4. Maximum total uncompressed bytes (settings.MAX_ZIP_UNCOMPRESSED_BYTES).
    5. Maximum compression ratio (settings.MAX_ZIP_COMPRESSION_RATIO).
    6. Required internal structure for DOCX ('[Content_Types].xml' and 'word/' directory)
       and PPTX ('[Content_Types].xml' and 'ppt/' directory).

    Contents are NOT extracted to disk during validation.
    """
    info_list = zf.infolist()
    entry_count = len(info_list)

    if entry_count > settings.MAX_ZIP_ENTRIES:
        raise ZipBombError(
            f"Archive contains {entry_count} entries, exceeding maximum safe limit of {settings.MAX_ZIP_ENTRIES}."
        )

    total_uncompressed_bytes = 0
    total_compressed_bytes = 0

    for info in info_list:
        # Check encrypted entry: bit 0 of flag_bits indicates encryption
        if info.flag_bits & 0x1:
            raise EncryptedArchiveError(
                f"Encrypted or password-protected archive entry detected: '{info.filename}'."
            )

        # Check path traversal in entry filenames (Zip Slip vulnerability)
        if ".." in info.filename or info.filename.startswith(("/", "\\")):
            raise UnsafeFilenameError(
                f"Suspicious path traversal entry in archive: '{info.filename}'."
            )

        total_uncompressed_bytes += info.file_size
        total_compressed_bytes += info.compress_size

        # Check cumulative uncompressed bytes
        if total_uncompressed_bytes > settings.MAX_ZIP_UNCOMPRESSED_BYTES:
            max_mb = settings.MAX_ZIP_UNCOMPRESSED_BYTES / (1024 * 1024)
            raise ZipBombError(
                f"Total uncompressed archive size ({total_uncompressed_bytes / (1024 * 1024):.1f} MB) exceeds maximum safe limit of {max_mb:.0f} MB."
            )

    # Check compression ratio
    if total_compressed_bytes > 0:
        ratio = total_uncompressed_bytes / total_compressed_bytes
        if ratio > settings.MAX_ZIP_COMPRESSION_RATIO:
            raise ZipBombError(
                f"Suspicious archive compression ratio ({ratio:.1f}:1) exceeds maximum safe limit of {settings.MAX_ZIP_COMPRESSION_RATIO:.1f}:1."
            )

    # Validate required internal structure based on extension
    names = set(zf.namelist())
    has_content_types = "[Content_Types].xml" in names

    if extension == "docx":
        has_word_dir = any(name.startswith("word/") for name in names)
        if not (has_content_types and has_word_dir):
            raise InvalidFileSignatureError(
                "File is a zip archive but lacks valid Microsoft Word (.docx) internal structure."
            )
    elif extension == "pptx":
        has_ppt_dir = any(name.startswith("ppt/") for name in names)
        if not (has_content_types and has_ppt_dir):
            raise InvalidFileSignatureError(
                "File is a zip archive but lacks valid Microsoft PowerPoint (.pptx) internal structure."
            )


def validate_file_signature(content: bytes, extension: str) -> None:
    """Validate magic bytes and internal archive structures for in-memory payloads.

    Checks:
    - PDF: Begins with b'%PDF-' within the initial 1024 bytes.
    - DOCX / PPTX: Standard PKzip header (b'PK\\x03\\x04') + validate_zip_archive_security.
    """
    if not content:
        raise EmptyFileError("File content is empty (0 bytes).")

    ext = extension.lower().lstrip(".")

    if ext == "pdf":
        header = content[:1024]
        if not (header.startswith(b"%PDF-") or b"%PDF-" in header):
            raise InvalidFileSignatureError("File does not match a valid PDF header signature (%PDF-).")

    elif ext in ("docx", "pptx"):
        if not content.startswith(b"PK\x03\x04"):
            format_name = "Microsoft Word (.docx)" if ext == "docx" else "Microsoft PowerPoint (.pptx)"
            raise InvalidFileSignatureError(f"File does not match a valid {format_name} archive signature.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                validate_zip_archive_security(zf, ext)
        except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
            raise InvalidFileSignatureError(f"Corrupted or malformed archive for {ext.upper()} file: {exc}") from exc

    else:
        raise InvalidFileTypeError(f"Unsupported file extension: '{ext}'.")


def generate_unique_filename(original_filename: str) -> str:
    """Generate a guaranteed collision-free, safe server-side storage filename.

    Combines a UUID4 hex identifier with a safe, truncated stem and validated extension.
    Client filenames are never trusted directly for on-disk file storage.
    """
    ext = validate_file_extension(original_filename)
    raw_stem = Path(original_filename).stem
    safe_stem = re.sub(r"[^a-zA-Z0-9_\-]", "_", raw_stem).strip("._")[:40]
    if not safe_stem:
        safe_stem = "file"
    unique_token = uuid.uuid4().hex
    return f"{unique_token}_{safe_stem}.{ext}"


def resolve_storage_path(storage_filename: str, upload_dir: Optional[str] = None) -> Path:
    """Resolve absolute storage path on disk and guarantee strict containment within UPLOAD_DIR.

    Raises:
        UnsafeFilenameError: If the resolved path escapes the base upload directory.
    """
    base_dir = Path(upload_dir or settings.UPLOAD_DIR).resolve()
    target_path = (base_dir / storage_filename).resolve()

    try:
        target_path.relative_to(base_dir)
    except ValueError as exc:
        raise UnsafeFilenameError(f"Path traversal detected during storage path resolution: '{storage_filename}'") from exc

    return target_path


def ensure_upload_dir_exists(upload_dir: Optional[str] = None) -> Path:
    """Ensure the target upload directory exists on the filesystem with appropriate permissions."""
    base_dir = Path(upload_dir or settings.UPLOAD_DIR).resolve()
    base_dir.mkdir(parents=True, exist_ok=True)
    return base_dir


async def _read_stream_chunk(stream: Any, chunk_size: int) -> bytes:
    """Read a chunk from an async or sync file stream without blocking."""
    read_fn = getattr(stream, "read", None)
    if not callable(read_fn):
        raise DocumentValidationError("Upload target does not provide a callable read() method.")

    result = read_fn(chunk_size)
    if inspect.isawaitable(result):
        return await result
    return result


# ==============================================================================
# Streaming Validation & Storage Pipeline
# ==============================================================================

async def validate_and_save_upload_stream(
    file: Any,
    filename: Optional[str] = None,
    upload_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate and stream an uploaded file to storage without loading it fully into memory.

    Accepts a FastAPI UploadFile or any async/sync binary stream.
    
    Security & Memory Guarantees:
    1. Reads in 64 KB chunks, keeping memory footprint minimal.
    2. Enforces MAX_UPLOAD_SIZE_MB during streaming; halts and aborts immediately if exceeded.
    3. Validates the file signature on the initial bytes (b'%PDF-' or b'PK\\x03\\x04') before streaming remainder.
    4. Writes to a temporary staging file; performs complete ZIP bomb and integrity checks on DOCX/PPTX.
    5. Cleans up temporary/partial files on any failure or cancellation.
    6. Uses atomic file replacement (os.replace) to move the validated file into its final unique storage path.
    7. Guarantees containment within UPLOAD_DIR.

    Returns:
        Dict containing sanitized metadata and storage destination:
        - original_filename: Sanitized original filename for display.
        - filename: Server-side unique storage filename.
        - file_path: Absolute filesystem path string.
        - file_type: Normalized extension (e.g. 'pdf', 'docx', 'pptx').
        - file_size: Total verified byte count.
    """
    # 1. Resolve and validate filename
    resolved_filename = filename or getattr(file, "filename", None)
    if not resolved_filename:
        raise UnsafeFilenameError("Filename cannot be empty or missing from upload.")

    validate_filename_security(resolved_filename)
    sanitized_original = sanitize_filename(resolved_filename)
    extension = validate_file_extension(sanitized_original)

    # 2. Setup storage destinations
    target_dir = ensure_upload_dir_exists(upload_dir)
    storage_name = generate_unique_filename(sanitized_original)
    target_path = resolve_storage_path(storage_name, upload_dir=str(target_dir))

    # Temporary staging path in the same directory (guarantees atomic os.replace)
    temp_filename = f".tmp_{uuid.uuid4().hex}_{storage_name}"
    temp_path = target_dir / temp_filename

    total_bytes = 0
    initial_buffer = bytearray()
    max_bytes = settings.max_upload_size_bytes

    try:
        out_f = await asyncio.to_thread(open, temp_path, "wb")
        try:
            while True:
                chunk = await _read_stream_chunk(file, CHUNK_SIZE)
                if not chunk:
                    break

                # Early signature check on first chunk(s)
                if len(initial_buffer) < 1024:
                    needed = 1024 - len(initial_buffer)
                    initial_buffer.extend(chunk[:needed])

                    if total_bytes == 0:
                        if extension == "pdf":
                            header_sample = bytes(initial_buffer)
                            if not (header_sample.startswith(b"%PDF-") or b"%PDF-" in header_sample):
                                raise InvalidFileSignatureError("File does not match a valid PDF header signature (%PDF-).")
                        elif extension in ("docx", "pptx"):
                            if not bytes(initial_buffer).startswith(b"PK\x03\x04"):
                                format_name = "Microsoft Word (.docx)" if extension == "docx" else "Microsoft PowerPoint (.pptx)"
                                raise InvalidFileSignatureError(f"File does not match a valid {format_name} archive signature.")

                total_bytes += len(chunk)

                # Enforce size limit while streaming - abort immediately
                if total_bytes > max_bytes:
                    max_mb = settings.MAX_UPLOAD_SIZE_MB
                    actual_mb = total_bytes / (1024 * 1024)
                    raise FileTooLargeError(
                        f"File size exceeds maximum allowed limit of {max_mb} MB (aborted at {actual_mb:.2f} MB)."
                    )

                await asyncio.to_thread(out_f.write, chunk)
        finally:
            await asyncio.to_thread(out_f.close)

        # Check for empty file
        if total_bytes == 0:
            raise EmptyFileError("Uploaded file is empty (0 bytes).")

        # 3. For DOCX and PPTX: Inspect ZIP archive on disk without loading to memory or extracting
        if extension in ("docx", "pptx"):
            def _inspect_zip() -> None:
                try:
                    with zipfile.ZipFile(temp_path, "r") as zf:
                        validate_zip_archive_security(zf, extension)
                except (zipfile.BadZipFile, zipfile.LargeZipFile) as exc:
                    raise InvalidFileSignatureError(f"Corrupted or malformed archive for {extension.upper()} file: {exc}") from exc

            await asyncio.to_thread(_inspect_zip)

        # 4. Atomic move to target path upon successful validation
        await asyncio.to_thread(os.replace, temp_path, target_path)

        return {
            "original_filename": sanitized_original,
            "filename": storage_name,
            "file_path": str(target_path),
            "file_type": extension,
            "file_size": total_bytes,
        }

    except Exception:
        # Guarantee cleanup of temporary or partial files on any failure
        def _cleanup() -> None:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError as err:
                    logger.warning(f"Failed to clean up temporary file '{temp_path}': {err}")
            if target_path.exists():
                try:
                    target_path.unlink()
                except OSError as err:
                    logger.warning(f"Failed to clean up target file '{target_path}': {err}")

        await asyncio.to_thread(_cleanup)
        raise


def validate_document_upload(
    filename: str,
    content: bytes,
    declared_size: Optional[int] = None,
    upload_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """Execute in-memory validation pipeline (preserved for testing and direct byte processing)."""
    sanitized_original = sanitize_filename(filename)
    extension = validate_file_extension(sanitized_original)

    actual_size = len(content)
    if declared_size is not None and declared_size != actual_size:
        logger.warning(f"Declared file size ({declared_size}) differs from actual bytes ({actual_size}).")
    validate_file_size(actual_size)

    validate_file_signature(content, extension)

    storage_name = generate_unique_filename(sanitized_original)
    target_path = resolve_storage_path(storage_name, upload_dir=upload_dir)

    return {
        "original_filename": sanitized_original,
        "filename": storage_name,
        "file_path": str(target_path),
        "file_type": extension,
        "file_size": actual_size,
    }


async def delete_physical_file(file_path: Union[str, Path], upload_dir: Optional[str] = None) -> bool:
    """Safely delete a physical file from the storage directory.

    Guarantees:
    1. Verifies that the resolved path is strictly contained within UPLOAD_DIR.
    2. Uses asyncio.to_thread for non-blocking disk operations.
    3. Handles missing files gracefully (returns False without raising errors).
    4. Catches and logs any OS errors during deletion.

    Returns:
        True if the file was found and removed, False otherwise.
    """
    if not file_path:
        return False

    base_dir = Path(upload_dir or settings.UPLOAD_DIR).resolve()
    target_path = Path(file_path).resolve()

    try:
        target_path.relative_to(base_dir)
    except ValueError:
        logger.warning(f"Refused deletion of file outside UPLOAD_DIR: '{target_path}'")
        return False

    def _sync_remove() -> bool:
        try:
            if target_path.exists() and target_path.is_file():
                target_path.unlink()
                logger.info(f"Successfully deleted physical file: '{target_path}'")
                return True
            return False
        except OSError as exc:
            logger.warning(f"Failed to delete physical file '{target_path}': {exc}")
            return False

    return await asyncio.to_thread(_sync_remove)

