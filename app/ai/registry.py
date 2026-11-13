from dataclasses import dataclass

from pydantic import BaseModel

from app.ai import schemas as s

SHARED_SYSTEM_VERSION = "v1"


@dataclass(frozen=True)
class PromptSpec:
    name: str
    version: str
    temperature: float
    model: type[BaseModel]


PROMPTS: dict[str, PromptSpec] = {
    "P1": PromptSpec("resume_structuring", "v1", 0.0, s.ResumeContent),
    "P2": PromptSpec("jd_requirements", "v1", 0.0, s.RequirementList),
    "P3": PromptSpec("evidence_matching", "v1", 0.2, s.MatchList),
    "P4": PromptSpec("findings", "v1", 0.2, s.FindingsOutput),
    "P5": PromptSpec("clarification_questions", "v1", 0.3, s.QuestionList),
    "P6": PromptSpec("clarification_reassessment", "v1", 0.2, s.FindingUpdate),
    "P7": PromptSpec("tailoring", "v1", 0.4, s.SuggestionsOutput),
    "P8": PromptSpec("tailoring_verifier", "v1", 0.0, s.VerifierOutput),
    "P9": PromptSpec("interview_questions", "v1", 0.7, s.QuestionSet),
    "P10": PromptSpec("follow_up", "v1", 0.5, s.FollowUpDecision),
    "P11": PromptSpec("evaluation", "v1", 0.0, s.Evaluation),
    "P12": PromptSpec("coach_help", "v1", 0.5, s.CoachHelp),
    "P13": PromptSpec("session_summary", "v1", 0.3, s.SessionSummary),
}