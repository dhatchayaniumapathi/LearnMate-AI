"""Document management API endpoints."""
import logging
import uuid
from typing import Annotated, List

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_active_user
from app.core.database import get_db
from app.db.models.document import Document
from app.db.models.user import User
from app.schemas.document import DocumentDeleteResponse, DocumentResponse
from app.services.document_service import (
    DocumentValidationError,
    EmptyFileError,
    EncryptedArchiveError,
    FileTooLargeError,
    InvalidFileSignatureError,
    InvalidFileTypeError,
    UnsafeFilenameError,
    ZipBombError,
    delete_physical_file,
    validate_and_save_upload_stream,
)

logger = logging.getLogger(__name__)

router = APIRouter()


async def run_document_pipeline_background(
    document_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    """Execute end-to-end extraction, chunking, and vector indexing pipeline in background."""
    from app.core.database import async_session_maker
    from app.services.pipeline_service import DocumentPipelineService

    if async_session_maker is None:
        logger.warning(
            f"async_session_maker unavailable; skipping background processing for doc {document_id}."
        )
        return

    try:
        async with async_session_maker() as session:
            pipeline_svc = DocumentPipelineService()
            await pipeline_svc.process_document(
                session=session,
                document_id=document_id,
                user_id=user_id,
            )
    except Exception as exc:
        logger.error(f"Background pipeline failed for document {document_id}: {exc}")


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload Study Document",
    description="Securely upload and validate a study document (.pdf, .docx, .pptx).",
)
async def upload_document(
    file: Annotated[UploadFile, File(..., description="Document file to upload")],
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> Document:
    """Validate, stream, and register a new study document for the current user.

    Security & Integrity Guarantees:
    1. Validates file extension, magic byte signatures, and ZIP archive structures.
    2. Enforces maximum upload limits during chunked streaming without loading whole files into memory.
    3. Prevents path traversal and stores files under unique server-generated filenames.
    4. Enforces strict ownership: document is linked directly to current_user.id.
    5. Compensating rollback: removes stored physical file if database persistence fails.
    """
    if not file or not file.filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No file uploaded or filename is missing.",
        )

    # 1. Execute streaming validation and storage
    try:
        upload_result = await validate_and_save_upload_stream(file=file)
    except EmptyFileError as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except FileTooLargeError as err:
        raise HTTPException(status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail=str(err)) from err
    except InvalidFileTypeError as err:
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(err)) from err
    except (
        InvalidFileSignatureError,
        UnsafeFilenameError,
        EncryptedArchiveError,
        ZipBombError,
        DocumentValidationError,
    ) as err:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(err)) from err
    except Exception as exc:
        logger.exception(f"Unexpected error during document upload streaming for user {current_user.id}: {exc}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred while processing the uploaded file.",
        ) from exc

    # 2. Persist document metadata to database with cleanup compensation
    stored_path = upload_result["file_path"]
    try:
        document = Document(
            user_id=current_user.id,
            filename=upload_result["filename"],
            original_filename=upload_result["original_filename"],
            file_path=stored_path,
            file_type=upload_result["file_type"],
            file_size=upload_result["file_size"],
            processing_status="pending",
        )
        db.add(document)
        await db.commit()
        await db.refresh(document)
        logger.info(f"Document registered successfully: id={document.id} user={current_user.id} file={document.filename}")

        # Dispatch background processing pipeline
        background_tasks.add_task(
            run_document_pipeline_background,
            document.id,
            current_user.id,
        )

        return document
    except Exception as exc:
        await db.rollback()
        logger.error(f"Failed to persist document metadata for user {current_user.id}: {exc}")
        # Clean up newly written physical file to prevent orphaned storage leaks
        await delete_physical_file(stored_path)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to persist document metadata.",
        ) from exc


@router.get(
    "/",
    response_model=List[DocumentResponse],
    status_code=status.HTTP_200_OK,
    summary="List User Documents",
    description="Retrieve all study documents belonging to the authenticated user.",
)
async def list_documents(
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> List[Document]:
    """List documents strictly filtered by current_user.id in descending creation order."""
    query = (
        select(Document)
        .where(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc())
    )
    result = await db.execute(query)
    documents = list(result.scalars().all())
    return documents


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get Document Details",
    description="Retrieve details for a specific document owned by the authenticated user.",
)
async def get_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Document:
    """Retrieve document metadata by identifier.

    Returns 404 if the document does not exist OR does not belong to the authenticated user,
    preventing ID enumeration and information disclosure.
    """
    query = select(Document).where(
        Document.id == document_id,
        Document.user_id == current_user.id,
    )
    result = await db.execute(query)
    document = result.scalar_one_or_none()

    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    return document


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete Document",
    description="Delete a document record and safely remove its physical file and vector embeddings.",
)
async def delete_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> DocumentDeleteResponse:
    """Delete document owned by current user, vector embeddings, and physical file."""
    from app.services.pipeline_service import (
        DocumentDeletionPipelineError,
        DocumentNotFoundError,
        DocumentPipelineService,
    )

    pipeline_svc = DocumentPipelineService()
    try:
        await pipeline_svc.delete_document(
            session=db,
            document_id=document_id,
            user_id=current_user.id,
        )
    except DocumentNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )
    except DocumentDeletionPipelineError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to delete document vector index.",
        ) from exc

    logger.info(f"Document deleted successfully: id={document_id} user={current_user.id}")
    return DocumentDeleteResponse(
        message="Document deleted successfully.",
        id=document_id,
    )


@router.post(
    "/{document_id}/retry",
    response_model=DocumentResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Retry Document Processing",
    description="Retry document extraction, chunking, and vector indexing for a failed document.",
)
async def retry_document(
    document_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_active_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
    background_tasks: BackgroundTasks,
) -> Document:
    """Reset and trigger document processing pipeline for a failed document."""
    query = select(Document).where(
        Document.id == document_id,
        Document.user_id == current_user.id,
    )
    result = await db.execute(query)
    document = result.scalar_one_or_none()

    if not document:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    if document.processing_status not in ("failed", "pending"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Document is in status '{document.processing_status}' and cannot be retried.",
        )

    # Dispatch retry pipeline execution in background
    background_tasks.add_task(
        run_document_pipeline_background,
        document.id,
        current_user.id,
    )

    return document
