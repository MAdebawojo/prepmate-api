import uuid

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.db.models.user import User
from app.core.deps import get_current_user
from app.core.response import ApiResponse, success
from app.schemas.resume import ResumeResponse
from app.services.resume import upload_resume

router = APIRouter(tags=["Resumes"])


@router.post("/applications/{application_id}/resumes", status_code=status.HTTP_201_CREATED, response_model=ApiResponse[ResumeResponse])
async def upload_application_resume(
    application_id: uuid.UUID,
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

    return success(message="Resume uploaded successfully", data=ResumeResponse.model_validate(resume))