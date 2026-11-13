import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models.application import Application
from app.db.models.resume import Resume
from app.db.session import get_session
from app.db.models.user import User
from app.core.deps import get_current_user
from app.core.response import ApiResponse, success
from app.schemas.resume import ResumeResponse, build_resume_response
from app.services.resume import upload_resume
from app.services.resume_structuring import structure_resume, retry_resume_structuring_service

router = APIRouter(tags=["Resumes"])


@router.post(
    "/applications/{application_id}/resumes",
    status_code=status.HTTP_201_CREATED,
    response_model=ApiResponse[ResumeResponse],
)
async def upload_application_resume(
    application_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    resume = await upload_resume(
        session=session,
        user=user,
        application_id=application_id,
        file=file,
    )

    background_tasks.add_task(
        structure_resume,
        resume.id
    )

    return success(
        message="Resume uploaded successfully. Structuring has started.",
        data=ResumeResponse.model_validate(resume),
    )

@router.post(
    "/resumes/{resume_id}/retry-structuring",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ApiResponse[ResumeResponse],
)
async def retry_resume_structuring(
    resume_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
    user: User = Depends(get_current_user),
):
    resume = await retry_resume_structuring_service(
        session, resume_id, user
    )

    background_tasks.add_task(structure_resume, resume.id)

    return success(
        message="Resume structuring has been queued again.",
        data=ResumeResponse.model_validate(resume),
    )