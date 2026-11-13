import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai.schemas import Evidence


class AnalysisStartRequest(BaseModel):
    resume_id: uuid.UUID


class AnalysisRunResponse(BaseModel):
    id: uuid.UUID
    application_id: uuid.UUID
    resume_id: uuid.UUID
    status: str
    progress_stage: str | None
    overall_score: float | None
    summary: str | None
    report: dict[str, Any] | None = None
    created_at: datetime
    completed_at: datetime | None


class AnalysisRunList(BaseModel):
    items: list[AnalysisRunResponse] = Field(default_factory=list)
    total: int


class ClarificationQuestionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_text: str
    sequence_number: int
    status: str
    created_at: datetime


class AnalysisFindingResponse(BaseModel):
    id: uuid.UUID
    finding_type: str
    position: int
    title: str
    description: str
    evidence: list[Evidence]
    related_requirement: str | None
    status: str
    clarification_questions: list[ClarificationQuestionResponse] = Field(
        default_factory=list
    )


class AnalysisFindingList(BaseModel):
    items: list[AnalysisFindingResponse] = Field(default_factory=list)
    total: int
