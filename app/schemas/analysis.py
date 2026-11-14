import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from app.ai.schemas import Evidence
from app.schemas.resume import ResumeResponse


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


class ClarificationResponseRequest(BaseModel):
    response_text: str = Field(min_length=1, max_length=2000)

    @field_validator("response_text")
    @classmethod
    def response_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("response_text must not be blank")
        return value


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


class ClarificationResponseResult(BaseModel):
    finding: AnalysisFindingResponse
    needs_confirmation: bool
    contradiction_note: str
    usable_facts: list[str]


class TailoringStatusResponse(BaseModel):
    analysis_id: uuid.UUID
    status: Literal["generating", "completed", "failed"]


class SuggestionResponse(BaseModel):
    id: uuid.UUID
    analysis_id: uuid.UUID
    finding_id: uuid.UUID | None
    section_key: str
    original_text: str
    suggested_text: str
    user_edited_text: str | None
    status: str
    change_type: str | None
    supported_by: list[str] = Field(default_factory=list)
    reason: str | None
    warnings: list[str] = Field(default_factory=list)


class SuggestionList(BaseModel):
    items: list[SuggestionResponse] = Field(default_factory=list)
    total: int


class SuggestionUpdateRequest(BaseModel):
    status: Literal["accepted", "rejected"] | None = None
    user_edited_text: str | None = Field(default=None, min_length=1, max_length=5000)

    @field_validator("user_edited_text")
    @classmethod
    def edited_text_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("user_edited_text must not be blank")
        return value

    @model_validator(mode="after")
    def requires_one_update_action(self):
        has_edit = "user_edited_text" in self.model_fields_set
        if self.status is None and not has_edit:
            raise ValueError("Provide a status or user_edited_text")
        if self.status is not None and has_edit:
            raise ValueError("Provide either status or user_edited_text, not both")
        if has_edit and self.user_edited_text is None:
            raise ValueError("user_edited_text must not be null")
        return self


class ApplySuggestionsResult(BaseModel):
    resume: ResumeResponse
    created_new_version: bool
    skipped_section_keys: list[str] = Field(default_factory=list)
    advice_suggestion_ids: list[uuid.UUID] = Field(default_factory=list)


class AnalysisFindingList(BaseModel):
    items: list[AnalysisFindingResponse] = Field(default_factory=list)
    total: int
