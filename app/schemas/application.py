import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

MIN_JD_CHARS = 200
MAX_JD_CHARS = 15_000


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    job_title: str = Field(min_length=1, max_length=200)
    company_name: str = Field(min_length=1, max_length=200)
    job_description: str = Field(min_length=MIN_JD_CHARS, max_length=MAX_JD_CHARS)


class ApplicationUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    job_title: str | None = Field(default=None, min_length=1, max_length=200)
    company_name: str | None = Field(default=None, min_length=1, max_length=200)
    job_description: str | None = Field(
        default=None, min_length=MIN_JD_CHARS, max_length=MAX_JD_CHARS)


class ApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_title: str
    company_name: str
    job_description: str
    created_at: datetime
    updated_at: datetime


class ApplicationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    job_title: str
    company_name: str
    created_at: datetime
    updated_at: datetime


class ApplicationList(BaseModel):
    items: list[ApplicationSummary]
    total: int
    limit: int
    offset: int