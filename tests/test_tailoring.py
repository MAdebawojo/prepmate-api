import uuid
import copy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy.sql import Select

from app.ai.schemas import Suggestion, SuggestionsOutput, VerifierOutput
from app.ai.schemas import UnsupportedClaim
from app.db.models.analysis_run import AnalysisRun
from app.db.models.resume import Resume
from app.services import tailoring as tailoring_service


RESUME_CONTENT = {
    "contact": {"name": "Candidate"},
    "summary": "Experienced analyst.",
    "experience": [
        {
            "id": "exp_1",
            "title": "Analyst",
            "company": "Example Co",
            "start_date": "2020",
            "end_date": "2024",
            "bullets": [
                {"id": "exp_1_b1", "text": "Built reporting dashboards"}
            ],
        }
    ],
    "education": [
        {
            "id": "edu_1",
            "degree": "BSc",
            "field": "Statistics",
            "institution": "Example University",
            "end_date": "2019",
        }
    ],
    "skills": [{"name": "Python"}, {"name": "SQL"}],
}


def test_build_ledger_uses_existing_resume_ids_and_candidate_answer_labels():
    ledger = tailoring_service.build_ledger(
        RESUME_CONTENT,
        [("C1", "I used Python to automate monthly reports.")],
    )

    assert ledger == {
        "summary": "Experienced analyst.",
        "exp_1": "Analyst, Example Co, 2020 to 2024",
        "exp_1_b1": "Built reporting dashboards",
        "edu_1": "BSc Statistics, Example University",
        "skills": "Python, SQL",
        "C1": "I used Python to automate monthly reports.",
    }


def test_original_text_lookup_supports_text_fields_only():
    assert tailoring_service.node_text(RESUME_CONTENT, "summary") == (
        "Experienced analyst."
    )
    assert tailoring_service.node_text(RESUME_CONTENT, "exp_1_b1") == (
        "Built reporting dashboards"
    )
    assert tailoring_service.node_text(RESUME_CONTENT, "exp_1") is None
    assert tailoring_service.node_text(RESUME_CONTENT, "edu_1") is None
    assert tailoring_service.node_text(RESUME_CONTENT, "skills") is None
    assert tailoring_service.node_text(RESUME_CONTENT, "unknown") is None


def suggestion_output(suggested_text, supported_by=("exp_1_b1",)):
    return SuggestionsOutput(
        suggestions=[
            Suggestion(
                section_key="exp_1_b1",
                finding_ref="F1",
                original_text="Built reporting dashboards",
                suggested_text=suggested_text,
                change_type="reword",
                supported_by=list(supported_by),
                reason="Clarifies the existing work.",
            )
        ]
    )


def test_tailoring_checks_reject_unknown_facts_numbers_and_seniority():
    ledger = {"exp_1_b1": "Supported reporting dashboards"}
    content = RESUME_CONTENT
    unknown_fact = suggestion_output(
        "Built reporting dashboards", supported_by=("missing_fact",)
    )
    invented_number = suggestion_output("Supported reporting dashboards for 12 teams")
    raised_seniority = suggestion_output("Led reporting dashboards")

    assert tailoring_service.supported_by_exist(ledger)(unknown_fact)
    assert tailoring_service.numbers_supported(ledger)(invented_number)
    assert tailoring_service.seniority_not_raised(ledger)(raised_seniority)
    assert not tailoring_service.original_matches(content)(
        suggestion_output("Supported reporting dashboards")
    )
    mismatched_original = SuggestionsOutput(
        suggestions=[
            suggestion_output("Supported reporting dashboards").suggestions[0]
            .model_copy(update={"original_text": "Different original text"})
        ]
    )
    assert tailoring_service.original_matches(content)(mismatched_original)


class FakeTailoringSession:
    def __init__(self, run, resume, findings, clarification_rows=()):
        self.run = run
        self.resume = resume
        self.findings = findings
        self.clarification_rows = list(clarification_rows)
        self.saved_suggestions = []
        self.report_updates = []
        self.commits = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_args):
        return False

    async def get(self, model, _identifier):
        if model is AnalysisRun:
            return self.run
        if model is Resume:
            return self.resume
        return None

    async def scalars(self, _statement):
        return SimpleNamespace(all=lambda: self.findings)

    async def execute(self, statement):
        if isinstance(statement, Select):
            return SimpleNamespace(all=lambda: self.clarification_rows)
        self.report_updates.append(statement)
        return SimpleNamespace(rowcount=1)

    def add_all(self, rows):
        self.saved_suggestions.extend(rows)

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None


@pytest.mark.asyncio
async def test_tailoring_verifies_with_only_supported_ledger_entries(monkeypatch):
    analysis_id = uuid.uuid4()
    finding_id = uuid.uuid4()
    resume_id = uuid.uuid4()
    run = SimpleNamespace(
        id=analysis_id,
        resume_id=resume_id,
        status="completed",
        report={"requirements": {"requirements": [{"id": "req_1"}]}},
    )
    resume = SimpleNamespace(id=resume_id, content=RESUME_CONTENT)
    finding = SimpleNamespace(
        id=finding_id,
        finding_type="gap",
        status="open",
        description="A requirement needs more evidence.",
        related_requirement="Build reporting dashboards",
        position=0,
    )
    session = FakeTailoringSession(run, resume, [finding])
    unsupported_suggestion = Suggestion(
        section_key="exp_1_b1",
        finding_ref="F1",
        original_text="Built reporting dashboards",
        suggested_text="Built reporting dashboards using Tableau",
        change_type="reword",
        supported_by=["exp_1_b1"],
        reason="Names a tool that needs verification.",
    )
    supported_suggestion = Suggestion(
        section_key="exp_1_b1",
        finding_ref="F1",
        original_text="Built reporting dashboards",
        suggested_text="Built reporting dashboards",
        change_type="reword",
        supported_by=["exp_1_b1"],
        reason="Keeps the existing evidence clear.",
    )
    p7_output = SuggestionsOutput(
        suggestions=[unsupported_suggestion, supported_suggestion],
        unsupported_requirements=["req_2"],
    )
    verifier_inputs = []

    class FakeSessionFactory:
        def __call__(self):
            return session

    async def fake_run_task(prompt_id, data, *, checks=()):
        if prompt_id == "P7":
            assert all(not check(p7_output) for check in checks)
            return p7_output, {"prompt_id": "P7", "prompt_version": "v1"}
        verifier_inputs.append(data)
        if "Tableau" in data["suggested_text"]:
            return VerifierOutput(
                verdict="fail",
                unsupported_claims=[
                    UnsupportedClaim(
                        words="Tableau",
                        reason="The supporting facts do not name Tableau.",
                    )
                ],
            ), {"prompt_id": "P8", "prompt_version": "v1"}
        return VerifierOutput(verdict="pass"), {
            "prompt_id": "P8",
            "prompt_version": "v1",
        }

    monkeypatch.setattr(tailoring_service, "SessionLocal", FakeSessionFactory())
    monkeypatch.setattr(tailoring_service, "run_task", fake_run_task)

    await tailoring_service.run_tailoring(analysis_id)

    assert verifier_inputs == [
        {
            "ledger": "exp_1_b1 | Built reporting dashboards",
            "suggested_text": "Built reporting dashboards using Tableau",
        },
        {
            "ledger": "exp_1_b1 | Built reporting dashboards",
            "suggested_text": "Built reporting dashboards",
        }
    ]
    assert len(session.saved_suggestions) == 1
    saved = session.saved_suggestions[0]
    assert saved.status == "pending"
    assert saved.finding_id == finding_id
    assert saved.ai_meta["P7"]["prompt_id"] == "P7"
    assert saved.ai_meta["P8"]["prompt_id"] == "P8"
    assert saved.ai_meta["change_type"] == "reword"
    assert len(session.report_updates) == 2
    assert session.commits == 2


@pytest.mark.asyncio
async def test_latest_clarification_answers_skip_no_fact_confirmed_gaps():
    question_with_multiple_answers = uuid.uuid4()
    fact_answer_question = uuid.uuid4()
    no_fact_question = uuid.uuid4()
    older = SimpleNamespace(
        id=uuid.uuid4(),
        created_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
        response_text="Older answer",
        usable_facts=["Older fact"],
    )
    latest = SimpleNamespace(
        id=uuid.uuid4(),
        created_at=datetime(2026, 1, 2, tzinfo=timezone.utc),
        response_text="Latest answer",
        usable_facts=["Latest fact"],
    )
    confirmed_gap_fact = SimpleNamespace(
        id=uuid.uuid4(),
        created_at=datetime(2026, 1, 3, tzinfo=timezone.utc),
        response_text="I do not have the main skill, but used Python once.",
        usable_facts=["used Python once"],
    )
    confirmed_gap_no_fact = SimpleNamespace(
        id=uuid.uuid4(),
        created_at=datetime(2026, 1, 4, tzinfo=timezone.utc),
        response_text="No, I do not have this.",
        usable_facts=[],
    )
    session = FakeTailoringSession(
        None,
        None,
        [],
        [
            (latest, question_with_multiple_answers, "clarified"),
            (older, question_with_multiple_answers, "clarified"),
            (confirmed_gap_fact, fact_answer_question, "confirmed_gap"),
            (confirmed_gap_no_fact, no_fact_question, "confirmed_gap"),
        ],
    )

    answers = await tailoring_service._latest_clarification_answers(
        session, uuid.uuid4()
    )

    assert [text for _, text in answers] == [
        "Latest answer",
        "I do not have the main skill, but used Python once.",
    ]


def test_edited_text_warnings_are_advisory_for_new_terms_and_numbers():
    warnings = tailoring_service.edit_warnings(
        "Built reporting dashboards using Tableau for 12 teams",
        RESUME_CONTENT,
        [],
    )

    assert len(warnings) == 2
    assert "12" in warnings[0]
    assert "Tableau" in warnings[1]


def test_apply_suggestions_changes_only_matching_text_and_preserves_source():
    original = copy.deepcopy(RESUME_CONTENT)
    suggestions = [
        SimpleNamespace(
            section_key="exp_1_b1",
            original_text="Built reporting dashboards",
            suggested_text="Created reporting dashboards",
            user_edited_text="Designed reporting dashboards",
        ),
        SimpleNamespace(
            section_key="summary",
            original_text="Stale summary",
            suggested_text="A new summary",
            user_edited_text=None,
        ),
    ]

    updated, skipped = tailoring_service.apply_suggestions(original, suggestions)

    assert updated["experience"][0]["bullets"][0]["text"] == (
        "Designed reporting dashboards"
    )
    assert updated["summary"] == original["summary"]
    assert skipped == ["summary"]
    assert original == RESUME_CONTENT


def test_suggestion_update_requires_exactly_one_action():
    from pydantic import ValidationError

    from app.schemas.analysis import SuggestionUpdateRequest

    assert SuggestionUpdateRequest(status="accepted").status == "accepted"
    assert SuggestionUpdateRequest(
        user_edited_text="A rewritten bullet"
    ).user_edited_text == "A rewritten bullet"
    with pytest.raises(ValidationError):
        SuggestionUpdateRequest()
    with pytest.raises(ValidationError):
        SuggestionUpdateRequest(status="accepted", user_edited_text="Edited")


class FakeApplySession:
    def __init__(self, run, suggestions):
        self.run = run
        self.suggestions = suggestions

    async def scalar(self, _statement):
        return self.run

    async def scalars(self, _statement):
        return SimpleNamespace(all=lambda: self.suggestions)


@pytest.mark.asyncio
async def test_apply_creates_next_tailored_version_without_mutating_source(
    monkeypatch,
):
    source_content = copy.deepcopy(RESUME_CONTENT)
    source = SimpleNamespace(
        id=uuid.uuid4(),
        application_id=uuid.uuid4(),
        document_type="edited",
        version_number=4,
        content=source_content,
        created_at=datetime.now(timezone.utc),
    )
    run = SimpleNamespace(id=uuid.uuid4(), resume_id=source.id)
    text_suggestion = SimpleNamespace(
        id=uuid.uuid4(),
        status="edited",
        section_key="exp_1_b1",
        original_text="Built reporting dashboards",
        suggested_text="Built reporting dashboards",
        user_edited_text="Designed reporting dashboards",
        ai_meta={"change_type": "reword"},
    )
    reorder_suggestion = SimpleNamespace(
        id=uuid.uuid4(),
        status="accepted",
        section_key="summary",
        original_text="Experienced analyst.",
        suggested_text="A reordered summary",
        user_edited_text=None,
        ai_meta={"change_type": "reorder"},
    )
    session = FakeApplySession(run, [text_suggestion, reorder_suggestion])
    user = SimpleNamespace(id=uuid.uuid4())
    version_calls = []

    async def fake_get_owned_resume(_session, _user, resume_id):
        assert resume_id == source.id
        return source

    async def fake_create_version(
        _session, _user, source_id, content, doc_type, origin
    ):
        version_calls.append((source_id, content, doc_type, origin))
        return SimpleNamespace(
            id=uuid.uuid4(),
            application_id=source.application_id,
            document_type="tailored",
            version_number=source.version_number + 1,
            content=content,
            created_at=datetime.now(timezone.utc),
        )

    monkeypatch.setattr(
        tailoring_service, "get_owned_resume", fake_get_owned_resume
    )
    monkeypatch.setattr(
        tailoring_service, "create_version", fake_create_version
    )

    result = await tailoring_service.apply_tailoring_suggestions(
        session, user, run.id
    )

    assert result.created_new_version is True
    assert result.resume.version_number == 5
    assert result.resume.document_type == "tailored"
    assert result.advice_suggestion_ids == [reorder_suggestion.id]
    assert version_calls[0][1]["experience"][0]["bullets"][0]["text"] == (
        "Designed reporting dashboards"
    )
    assert source.content == source_content
