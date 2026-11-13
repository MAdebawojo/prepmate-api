from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


InterviewCategory = Literal[
    "introduction_background", "career_motivation", "behavioural",
    "leadership_teamwork", "problem_solving", "strengths_weaknesses",
    "technical_role_specific", "adaptability_learning",
    "work_ethic_professionalism", "situational", "closing",
]


# S0. Error reply, allowed from any prompt
class TaskError(Strict):
    error: Literal["insufficient_input", "unsupported_language", "cannot_complete"]
    message: str = Field(max_length=300)


class Evidence(Strict):
    resume_path: str = Field(max_length=120)
    quote: str = Field(min_length=3, max_length=300)


# S1. Resume structure (P1)
class Contact(Strict):
    name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    links: list[str] = Field(default_factory=list)


class Bullet(Strict):
    id: str
    text: str


class Experience(Strict):
    id: str
    title: str = ""
    company: str = ""
    location: str = ""
    start_date: str = ""
    end_date: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


class Education(Strict):
    id: str
    institution: str = ""
    degree: str = ""
    field: str = ""
    end_date: str = ""


class Skill(Strict):
    name: str
    category: str = ""


class Project(Strict):
    id: str
    name: str = ""
    bullets: list[Bullet] = Field(default_factory=list)


class Certification(Strict):
    id: str
    name: str = ""
    issuer: str = ""
    date: str = ""


class OtherSection(Strict):
    heading: str = ""
    text: str = ""


class ResumeContent(Strict):
    contact: Contact = Field(default_factory=Contact)
    summary: str = ""
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    other_sections: list[OtherSection] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)


# S2. Job requirements (P2)
class Requirement(Strict):
    id: str
    original_text: str = Field(min_length=1)
    category: Literal["skill", "experience", "education", "responsibility", "other"]
    importance: Literal["required", "preferred", "unclear"]


class RequirementList(Strict):
    requirements: list[Requirement]
    warnings: list[str] = Field(default_factory=list)


# S3. Matches (P3)
class Match(Strict):
    requirement_id: str
    match_level: Literal["strong", "partial", "weak", "none"]
    evidence: list[Evidence] = Field(default_factory=list, max_length=4)
    explanation: str = Field(max_length=400)


class MatchList(Strict):
    matches: list[Match]


# S4. Findings (P4)
class Finding(Strict):
    finding_type: Literal["strength", "gap", "weak_evidence", "missing_keyword"]
    title: str = Field(max_length=120)
    description: str = Field(max_length=600)
    related_requirement_id: str
    evidence: list[Evidence] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def evidence_rule(self):
        if self.finding_type != "gap" and not self.evidence:
            raise ValueError("evidence is required unless the finding is a gap")
        return self


class FindingsOutput(Strict):
    summary: str = Field(max_length=800)
    findings: list[Finding] = Field(max_length=12)


# S5. Clarification questions for one finding (P5)
class ClarificationQuestion(Strict):
    sequence_number: int = Field(ge=1)
    question_text: str = Field(min_length=5, max_length=500)


class QuestionList(Strict):
    finding_ref: str
    questions: list[ClarificationQuestion] = Field(default_factory=list, max_length=2)


# S6. Finding update after the candidate answers (P6)
class FindingUpdate(Strict):
    finding_ref: str
    new_status: Literal["open", "clarified", "resolved", "confirmed_gap"]
    description: str = Field(max_length=600)
    needs_confirmation: bool = False
    contradiction_note: str = Field(default="", max_length=400)
    usable_facts: list[str] = Field(default_factory=list, max_length=10)


# S7. Resume edit suggestions (P7)
class Suggestion(Strict):
    section_key: str = Field(max_length=100)
    finding_ref: str | None = None
    original_text: str
    suggested_text: str = Field(min_length=1)
    change_type: Literal["reword", "reorder", "clarify", "trim", "add_from_clarification"]
    supported_by: list[str] = Field(min_length=1)
    reason: str = Field(max_length=400)


class SuggestionsOutput(Strict):
    suggestions: list[Suggestion] = Field(default_factory=list)
    unsupported_requirements: list[str] = Field(default_factory=list)


# S8. Fact check of one suggestion (P8)
class UnsupportedClaim(Strict):
    words: str
    reason: str = Field(max_length=300)


class VerifierOutput(Strict):
    verdict: Literal["pass", "fail"]
    unsupported_claims: list[UnsupportedClaim] = Field(default_factory=list)

    @model_validator(mode="after")
    def verdict_matches_claims(self):
        if (self.verdict == "pass") != (len(self.unsupported_claims) == 0):
            raise ValueError("verdict is pass only when unsupported_claims is empty")
        return self


# S9. Interview questions (P9)
class SelectedCategory(Strict):
    category: InterviewCategory
    reason: str = Field(max_length=300)


class InterviewQuestion(Strict):
    sequence_number: int = Field(ge=1)
    category: InterviewCategory
    question_text: str = Field(min_length=10, max_length=600)
    resume_path: str | None = None
    why_asked: str = Field(default="", max_length=300)


class QuestionSet(Strict):
    selected_categories: list[SelectedCategory] = Field(default_factory=list)
    questions: list[InterviewQuestion] = Field(min_length=2, max_length=8)


# S10. Follow-up decision (P10)
class FollowUpDecision(Strict):
    needs_follow_up: bool
    reason: str = Field(max_length=400)
    follow_up_question: str = Field(default="", max_length=600)
    category: InterviewCategory

    @model_validator(mode="after")
    def question_when_needed(self):
        if self.needs_follow_up and not self.follow_up_question.strip():
            raise ValueError("follow_up_question is required when needs_follow_up is true")
        return self


# S11. Answer evaluation (P11)
class Evaluation(Strict):
    relevance_score: int = Field(ge=1, le=5)
    specificity_score: int = Field(ge=1, le=5)
    structure_score: int = Field(ge=1, le=5)
    communication_score: int = Field(ge=1, le=5)
    overall_feedback: str = Field(min_length=20, max_length=800)
    strengths: list[str] = Field(min_length=1, max_length=3)
    improvement_areas: list[str] = Field(min_length=1, max_length=3)
    recommendations: list[str] = Field(min_length=1, max_length=3)


# S12. Coach Mode help (P12)
class CoachHelp(Strict):
    request_type: Literal["hint", "outline", "sample_answer"]
    content: str = Field(min_length=1, max_length=2500)
    supported_by: list[str] = Field(default_factory=list)


# S13. Session summary (P13)
class AverageScores(Strict):
    relevance: float
    specificity: float
    structure: float
    communication: float


class SessionSummary(Strict):
    average_scores: AverageScores
    strongest_category: str = Field(max_length=60)
    weakest_category: str = Field(max_length=60)
    priorities: list[str] = Field(min_length=1, max_length=3)
    closing_note: str = Field(max_length=500)