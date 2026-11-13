import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.db.models.resume import Resume


class ResumeResponse(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    document_type: str
    version_number: int
    content: dict[str, Any] | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ResumeUploadResponse(ResumeResponse):
    message: str


class ResumeOriginalURLResponse(BaseModel):
    resume_id: uuid.UUID
    signed_url: str
    expires_in: int


def build_resume_response(resume: Resume) -> ResumeResponse:
    ai_meta = resume.ai_meta or {}

    return ResumeResponse(
        id=resume.id,
        application_id=resume.application_id,
        document_type=resume.document_type,
        version_number=resume.version_number,
        content=resume.content,
        created_at=resume.created_at,
        structuring_status=ai_meta.get("structuring_status", "pending"),
        structuring_error=ai_meta.get("structuring_error"),
    )