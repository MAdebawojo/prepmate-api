import logging
import re
import uuid
from io import BytesIO
from pathlib import PurePath
from zipfile import BadZipFile, ZipFile

from fastapi import UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.config import settings
from app.db.models.application import Application
from app.db.models.resume import Resume
from app.db.models.user import User
from app.document_processing.pdf_extractor import extract_pdf
from app.document_processing.docx_extractor import extract_docx
from app.services.application import get_owned_application
from app.storage.supabase_storage import upload_file, delete_files

log = logging.getLogger(__name__)

RESUME_BUCKET = "resumes"
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5 MB

ALLOWED_EXTENSIONS = {".pdf", ".docx"}

async def get_owned_resume(
    session: AsyncSession, user: User, resume_id: uuid.UUID, for_update: bool = False
) -> Resume:
    statement = (
        select(Resume)
        .join(Application, Application.id == Resume.application_id)
        .where(Resume.id == resume_id, Application.user_id == user.id)
    )
    if for_update:
        statement = statement.with_for_update(of=Resume)
    resume = await session.scalar(statement)
    if resume is None:
        log.warning("resume not found or not owned user_id=%s resume_id=%s", user.id, resume_id)
        raise AppError(404, "Resume not found")
    return resume

def validate_file(filename: str, data: bytes) -> str:
    """
    Validate the uploaded file's extension, size and file signature.
    Returns the canonical content type.
    """

    if not data:
        raise AppError(400, "The uploaded file is empty")

    if len(data) > MAX_FILE_SIZE:
        raise AppError(413, "File size must not exceed 5 MB")

    extension = PurePath(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise AppError(400, "Only PDF and DOCX files are supported")

    if extension == ".pdf":
        if not data.startswith(b"%PDF-"):
            raise AppError(400, "The uploaded file is not a valid PDF")

        return "application/pdf"

    # DOCX files are ZIP archives.
    if not data.startswith(b"PK"):
        raise AppError(400, "The uploaded file is not a valid DOCX document")

    try:
        with ZipFile(BytesIO(data)) as archive:
            names = set(archive.namelist())

            if (
                "[Content_Types].xml" not in names
                or "word/document.xml" not in names
            ):
                raise AppError(400, "The uploaded file is not a valid DOCX document")

    except BadZipFile:
        raise AppError(400, "The uploaded file is not a valid DOCX document")

    return (
        "application/vnd.openxmlformats-officedocument."
        "wordprocessingml.document"
    )


def extract_resume_text(data: bytes, extension: str) -> str:
    """Extract and clean text from the uploaded document."""

    try:
        if extension == ".pdf":
            extracted_text = extract_pdf(data)
        else:
            extracted_text = extract_docx(data)

    except Exception:
        log.exception("resume text extraction failed")
        raise AppError(422, "Unable to extract text from this document")

    # Remove null bytes and normalise whitespace.
    extracted_text = extracted_text.replace("\x00", "")
    extracted_text = re.sub(r"[ \t]+", " ", extracted_text)
    extracted_text = re.sub(r"\n{3,}", "\n\n", extracted_text)
    extracted_text = extracted_text.strip()

    if not extracted_text:
        raise AppError(
            422,
            "No readable text was found in this document. "
            "Scanned documents are not supported yet.",
        )

    return extracted_text


async def cleanup_uploaded_file(storage_path: str) -> None:
    """Attempt to remove a file if its database operation fails."""

    try:
        await delete_files(RESUME_BUCKET, [storage_path])
    except Exception:
        log.exception(
            "failed to clean up uploaded resume storage_path=%s",
            storage_path,
        )


async def upload_resume(
    session: AsyncSession,
    user: User,
    application_id: uuid.UUID,
    file: UploadFile,
) -> Resume:
    """
    Upload an original resume for an application.

    Checks ownership, validates the file, extracts its text,
    uploads the original to Supabase and creates a Resume record.
    """
    user_id = user.id

    # 1. Check application ownership before processing the file.
    await get_owned_application(
        session=session,
        user=user,
        application_id=application_id,
    )

    # End the read-only transaction before the external storage operation.
    # This assumes the request-scoped session has no unrelated pending writes.
    await session.commit()

    # 2. Validate the filename extension.
    filename = file.filename or ""
    extension = PurePath(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise AppError(400, "Only PDF and DOCX files are supported")

    # 3. Read at most 5 MB + 1 byte to enforce the size limit.
    data = await file.read(MAX_FILE_SIZE + 1)

    content_type = validate_file(filename, data)

    # 4. Extract the document's text.
    extracted_text = extract_resume_text(data, extension)

    # 5. Generate a storage path.
    # Never use the original filename as the storage filename.
    file_id = uuid.uuid4()
    storage_path = (
        f"{user_id}/{application_id}/original/{file_id}{extension}"
    )

    # 6. Upload the original file to Supabase.
    try:
        await upload_file(
            bucket=RESUME_BUCKET,
            path=storage_path,
            data=data,
            content_type=content_type,
        )
    except Exception:
        log.exception(
            "resume upload to storage failed user_id=%s application_id=%s",
            user_id,
            application_id,
        )
        raise AppError(500, "Unable to upload your resume. Please try again.")

    # 7. Create the database record.
    try:
        # Recheck ownership and lock the application row.
        # This also handles an application being deleted during the upload.
        await get_owned_application(
            session=session,
            user=user,
            application_id=application_id,
            for_update=True,
        )

        # Determine the next version while holding the application lock.
        current_version = await session.scalar(
            select(func.max(Resume.version_number)).where(
                Resume.application_id == application_id
            )
        )

        next_version = (current_version or 0) + 1

        resume = Resume(
            id=file_id,
            application_id=application_id,
            document_type="original",
            version_number=next_version,
            content=None,
            storage_path=storage_path,
            ai_meta={
                "extracted_text": extracted_text,
                "structuring_status": "pending",
                "structuring_error": None,
                "structuring_meta": None,
            },
        )

        session.add(resume)
        await session.commit()

    except Exception:
        await session.rollback()

        # The file is already in Supabase, so clean it up if
        # the database operation fails.
        await cleanup_uploaded_file(storage_path)

        log.exception(
            "resume database record creation failed "
            "user_id=%s application_id=%s",
            user_id,
            application_id,
        )

        raise

    await session.refresh(resume)

    log.info(
        "resume uploaded successfully user_id=%s application_id=%s "
        "resume_id=%s version=%s",
        user_id,
        application_id,
        resume.id,
        resume.version_number,
    )

    return resume