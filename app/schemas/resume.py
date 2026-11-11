import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ResumeResponse(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    document_type: str
    version_number: int
    storage_path: str | None
    content: dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ResumeUploadResponse(ResumeResponse):
    message: str


class ResumeOriginalURLResponse(BaseModel):
    resume_id: uuid.UUID
    signed_url: str
    expires_in: int