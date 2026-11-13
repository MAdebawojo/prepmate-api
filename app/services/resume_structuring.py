import logging
import uuid
from typing import Any

from datetime import datetime, timedelta, timezone

from app.core.enums import StructuringStatus
from app.core.errors import AppError
from app.db.models.user import User
from app.services.resume import get_owned_resume


from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.models.resume import Resume

from app.ai.checks import (
    bullets_copied_exactly,
    coverage_warning,
    dates_valid,
    ids_unique,
)
from app.ai.sanitize import clean_text
from app.ai.runner import run_task  # Adjust to your actual module.
from app.ai.errors import AIProviderError, AIOutputError
from app.ai.schemas import ResumeContent, TaskError
from app.db.session import SessionLocal


log = logging.getLogger(__name__)

STALE_AFTER = timedelta(minutes=10)

def update_ai_meta(
    existing: dict[str, Any] | None,
    **updates: Any,
) -> dict[str, Any]:
    """Preserve existing metadata when updating processing information."""

    metadata = dict(existing or {})
    metadata.update(updates)

    return metadata

async def mark_structuring_failed(
    resume_id: uuid.UUID,
    session_factory: async_sessionmaker[AsyncSession],
    code: str,
    message: str,
    task_meta: dict | None = None,
) -> None:

    async with session_factory() as session:
        resume = await session.get(Resume, resume_id)

        if resume is None:
            log.warning(
                "resume not found while saving failure resume_id=%s",
                resume_id,
            )
            return

        resume.ai_meta = update_ai_meta(
            resume.ai_meta,
            structuring_status=StructuringStatus.FAILED.value,
            structuring_error={
                "code": code,
                "message": message,
            },
            structuring_meta=task_meta,
        )

        await session.commit()

    log.error(
        "resume structuring failed resume_id=%s code=%s",
        resume_id,
        code,
    )

async def structure_resume(
    resume_id: uuid.UUID,
) -> None:

    # 1. Load resume and extracted text.
    async with SessionLocal() as session:
        resume = await session.get(Resume, resume_id)

        if resume is None:
            log.warning(
                "resume not found; skipping structuring resume_id=%s",
                resume_id,
            )
            return

        if resume.document_type != "original":
            log.warning(
                "skipping non-original resume structuring resume_id=%s",
                resume_id,
            )
            return

        ai_meta = dict(resume.ai_meta or {})
        extracted_text = ai_meta.get("extracted_text")

    # Session closed before external AI call.

    if not isinstance(extracted_text, str) or not extracted_text.strip():
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            "missing_extracted_text",
            "No readable text was extracted from this resume.",
        )
        return

    # CHANGE 1: clean once, and use this copy everywhere below.
    source_text = clean_text(extracted_text)

    # 2. Run P1.
    try:
        result, task_meta = await run_task(
            "P1",
            {
                "resume_text": source_text,          # CHANGE 2
            },
            checks=(
                bullets_copied_exactly(source_text),  # CHANGE 2
                dates_valid,
                ids_unique,
            ),
        )

    except AIProviderError:
        log.exception("AI provider error resume_id=%s", resume_id)
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            "ai_provider_error",
            "Resume processing is temporarily unavailable. Please try again later.",
        )
        return

    except AIOutputError:
        log.exception("AI output validation error resume_id=%s", resume_id)
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            "invalid_ai_output",
            "We could not reliably structure this resume. Please try again.",
        )
        return

    except Exception:
        log.exception("Unexpected resume structuring error resume_id=%s", resume_id)
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            "unexpected_error",
            "An unexpected error occurred while processing your resume.",
        )
        return

    # 3. Handle model-generated errors.
    if isinstance(result, TaskError):
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            result.error,
            result.message,
            task_meta,
        )
        return

    # 4. Confirm expected schema.
    if not isinstance(result, ResumeContent):
        await mark_structuring_failed(
            resume_id,
            SessionLocal,
            "unexpected_result_type",
            "The resume processor returned an unexpected result.",
            task_meta,
        )
        return

    # 5. Add soft coverage warning.
    warning = coverage_warning(source_text, result)   # CHANGE 3

    if warning:
        result.parse_warnings.append(warning)

    # 6. Save structured content.
    async with SessionLocal() as session:
        resume = await session.get(Resume, resume_id)

        if resume is None:
            log.warning(
                "resume deleted before structuring completed resume_id=%s",
                resume_id,
            )
            return

        resume.content = result.model_dump(mode="json")

        resume.ai_meta = update_ai_meta(
            resume.ai_meta,
            structuring_status=StructuringStatus.COMPLETED.value,
            structuring_error=None,
            structuring_meta=task_meta,
        )

        await session.commit()

    log.info("resume structuring completed resume_id=%s", resume_id)

def _started_recently(ai_meta: dict) -> bool:
    started = ai_meta.get("structuring_started_at")
    if not isinstance(started, str):
        return False
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(started) < STALE_AFTER
    except ValueError:
        return False
    
async def retry_resume_structuring_service(
    session: AsyncSession, resume_id: uuid.UUID, user: User
) -> Resume:
    resume = await get_owned_resume(session, user, resume_id, for_update=True)
    ai_meta = dict(resume.ai_meta or {})
    status = ai_meta.get("structuring_status")

    if resume.document_type != "original":
        raise AppError(400, "Only original resumes can be structured")
    if status == StructuringStatus.COMPLETED:
        raise AppError(409, "This resume has already been structured")
    if status == StructuringStatus.PENDING and _started_recently(ai_meta):
        raise AppError(409, "This resume is still being processed")
    if not str(ai_meta.get("extracted_text") or "").strip():
        raise AppError(422, "This resume has no readable text to structure")

    resume.ai_meta = update_ai_meta(
        ai_meta,
        structuring_status=StructuringStatus.PENDING.value,
        structuring_started_at=datetime.now(timezone.utc).isoformat(),
        structuring_error=None,
        structuring_meta=None,
    )
    await session.commit()
    await session.refresh(resume)
    log.info("resume structuring retry queued user_id=%s resume_id=%s", user.id, resume_id)
    return resume


# async def structure_resume(
#     resume_id: uuid.UUID,
# ) -> None:

#     # 1. Load resume and extracted text.
#     async with SessionLocal() as session:
#         resume = await session.get(Resume, resume_id)

#         if resume is None:
#             log.warning(
#                 "resume not found; skipping structuring resume_id=%s",
#                 resume_id,
#             )
#             return

#         if resume.document_type != "original":
#             log.warning(
#                 "skipping non-original resume structuring resume_id=%s",
#                 resume_id,
#             )
#             return

#         ai_meta = dict(resume.ai_meta or {})
#         extracted_text = ai_meta.get("extracted_text")

#     # Session closed before external AI call.

#     if not isinstance(extracted_text, str) or not extracted_text.strip():
#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             "missing_extracted_text",
#             "No readable text was extracted from this resume.",
#         )
#         return

#     # 2. Run P1.
#     try:
#         result, task_meta = await run_task(
#             "P1",
#             {
#                 "resume_text": extracted_text,
#             },
#             checks=(
#                 bullets_copied_exactly(extracted_text),
#                 dates_valid,
#                 ids_unique,
#             ),
#         )

#     except AIProviderError:
#         log.exception(
#             "AI provider error resume_id=%s",
#             resume_id,
#         )

#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             "ai_provider_error",
#             "Resume processing is temporarily unavailable. Please try again later.",
#         )
#         return

#     except AIOutputError:
#         log.exception(
#             "AI output validation error resume_id=%s",
#             resume_id,
#         )

#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             "invalid_ai_output",
#             "We could not reliably structure this resume. Please try again.",
#         )
#         return

#     except Exception:
#         log.exception(
#             "Unexpected resume structuring error resume_id=%s",
#             resume_id,
#         )

#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             "unexpected_error",
#             "An unexpected error occurred while processing your resume.",
#         )
#         return

#     # 3. Handle model-generated errors.
#     if isinstance(result, TaskError):
#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             result.error,
#             result.message,
#             task_meta,
#         )
#         return

#     # 4. Confirm expected schema.
#     if not isinstance(result, ResumeContent):
#         await mark_structuring_failed(
#             resume_id,
#             SessionLocal,
#             "unexpected_result_type",
#             "The resume processor returned an unexpected result.",
#             task_meta,
#         )
#         return

#     # 5. Add soft coverage warning.
#     warning = coverage_warning(extracted_text, result)

#     if warning:
#         result.parse_warnings.append(warning)

#     # 6. Save structured content.
#     async with SessionLocal() as session:
#         resume = await session.get(Resume, resume_id)

#         if resume is None:
#             log.warning(
#                 "resume deleted before structuring completed resume_id=%s",
#                 resume_id,
#             )
#             return

#         resume.content = result.model_dump(mode="json")

#         resume.ai_meta = update_ai_meta(
#             resume.ai_meta,
#             structuring_status="completed",
#             structuring_error=None,
#             structuring_meta=task_meta,
#         )

#         await session.commit()

#     log.info(
#         "resume structuring completed resume_id=%s",
#         resume_id,
#     )

# async def retry_resume_structuring_service(
#     session: AsyncSession,
#     resume_id: uuid.UUID,
#     user: User,
# ) -> Resume:
#     result = await session.execute(
#         select(Resume)
#         .join(Application)
#         .where(
#             Resume.id == resume_id,
#             Application.user_id == user.id,
#         )
#     )

#     resume = result.scalar_one_or_none()

#     if not resume:
#         raise AppError(404, "Resume not found")

#     ai_meta = dict(resume.ai_meta or {})

#     if resume.document_type != "original":
#         raise AppError(400, "Only original resumes can be structured.")

#     if ai_meta.get("structuring_status") in ("pending", "completed"):
#         raise AppError(409, "Resume cannot be retried.")

#     resume.ai_meta = {
#         **ai_meta,
#         "structuring_status": "pending",
#         "structuring_error": None,
#         "structuring_meta": None,
#     }

#     await session.commit()
#     await session.refresh(resume)

#     return resume
