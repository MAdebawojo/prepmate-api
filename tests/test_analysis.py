import uuid
from types import SimpleNamespace

import pytest

from app.ai.checks import (
    covers_all,
    finding_ref_is,
    requirement_ids_ok,
    req_refs_ok,
)
from app.ai.schemas import (
    ClarificationQuestion,
    Finding,
    FindingUpdate,
    FindingsOutput,
    Match,
    MatchList,
    QuestionList,
    Requirement,
    RequirementList,
)
from app.services import analysis as analysis_service
from app.services.analysis import compute_score
from app.schemas.analysis import ClarificationResponseRequest


def requirement(requirement_id: str, importance: str = "required") -> Requirement:
    return Requirement(
        id=requirement_id,
        original_text=f"Requirement {requirement_id}",
        category="skill",
        importance=importance,
    )


def match(requirement_id: str, level: str) -> Match:
    return Match(
        requirement_id=requirement_id,
        match_level=level,
        explanation="Evidence-based assessment.",
    )


def test_all_strong_matches_score_100():
    requirements = [requirement("req_1"), requirement("req_2", "preferred")]
    matches = [match("req_1", "strong"), match("req_2", "strong")]

    assert compute_score(requirements, matches) == 100.0


def test_all_none_matches_score_zero():
    requirements = [requirement("req_1"), requirement("req_2", "preferred")]
    matches = [match("req_1", "none"), match("req_2", "none")]

    assert compute_score(requirements, matches) == 0.0


def test_required_importance_has_three_times_preferred_weight():
    requirements = [requirement("req_1"), requirement("req_2", "preferred")]
    matches = [match("req_1", "strong"), match("req_2", "none")]

    assert compute_score(requirements, matches) == 75.0


def test_same_input_always_produces_the_same_score():
    requirements = [requirement("req_1"), requirement("req_2", "unclear")]
    matches = [match("req_1", "partial"), match("req_2", "weak")]

    score = compute_score(requirements, matches)
    assert score == 51.25
    assert score == compute_score(requirements, matches)


def test_empty_requirements_score_zero():
    assert compute_score([], []) == 0.0


def test_requirement_ids_must_be_unique_and_well_formed():
    result = RequirementList(
        requirements=[
            requirement("req_1"),
            requirement("not_a_requirement_id"),
        ]
    )
    assert requirement_ids_ok(result)

    duplicated = RequirementList(
        requirements=[requirement("req_1"), requirement("req_1")]
    )
    assert requirement_ids_ok(duplicated)


def test_every_requirement_must_have_exactly_one_match():
    requirements = RequirementList(
        requirements=[requirement("req_1"), requirement("req_2")]
    )
    check = covers_all(requirements)

    assert check(MatchList(matches=[match("req_1", "strong")]))
    assert check(
        MatchList(
            matches=[
                match("req_1", "strong"),
                match("req_1", "partial"),
                match("req_2", "none"),
            ]
        )
    )
    assert check(
        MatchList(
            matches=[
                match("req_1", "strong"),
                match("req_2", "none"),
                match("req_3", "weak"),
            ]
        )
    )


def test_findings_must_reference_a_known_requirement():
    requirements = RequirementList(requirements=[requirement("req_1")])
    check = req_refs_ok(requirements)
    findings = FindingsOutput(
        summary="The resume shows one clear strength and one area to improve.",
        findings=[
            Finding(
                finding_type="gap",
                title="A requirement is not shown",
                description="You did not include this qualification.",
                related_requirement_id="req_2",
            )
        ],
    )

    assert check(findings)


def test_finding_ref_check_requires_the_same_label():
    check = finding_ref_is("F1")
    matching = QuestionList(
        finding_ref="F1",
        questions=[
            ClarificationQuestion(
                sequence_number=1,
                question_text="What experience have you had with this skill?",
            )
        ],
    )
    mismatching = QuestionList(finding_ref="F2")

    assert check(matching) == []
    assert check(mismatching)


class FakeQuestionSession:
    def __init__(self, findings):
        self.findings = findings
        self.saved = []
        self.commits = 0

    async def scalars(self, _statement):
        eligible = [
            finding
            for finding in self.findings
            if finding.finding_type in ("gap", "weak_evidence")
        ]
        return SimpleNamespace(
            all=lambda: sorted(eligible, key=lambda finding: finding.position)
        )

    def add_all(self, rows):
        self.saved.extend(rows)

    async def commit(self):
        self.commits += 1


def make_finding(finding_type, position):
    return SimpleNamespace(
        id=uuid.uuid4(),
        finding_type=finding_type,
        position=position,
        description=f"{finding_type} description",
        related_requirement=f"{finding_type} requirement",
    )


@pytest.mark.asyncio
async def test_generation_gathers_only_gap_and_weak_evidence_findings(
    monkeypatch,
):
    findings = [
        make_finding("weak_evidence", 2),
        make_finding("strength", 0),
        make_finding("gap", 1),
    ]
    session = FakeQuestionSession(findings)
    run = SimpleNamespace(id=uuid.uuid4())
    inputs = []

    async def fake_run_task(prompt_id, data, *, checks):
        inputs.append((prompt_id, data))
        label = data["finding"].split("|", 1)[0].strip()
        result = QuestionList(
            finding_ref=label,
            questions=[
                ClarificationQuestion(
                    sequence_number=1,
                    question_text="What experience have you had with this skill?",
                )
            ],
        )
        assert all(not check(result) for check in checks)
        return result, {}

    monkeypatch.setattr(analysis_service, "run_task", fake_run_task)

    await analysis_service.generate_clarification_questions(
        session, run, {"summary": "Resume"}
    )

    ordered_findings = sorted(
        (finding for finding in findings if finding.finding_type != "strength"),
        key=lambda finding: finding.position,
    )
    assert [prompt_id for prompt_id, _ in inputs] == ["P5", "P5"]
    assert [data["finding"].split("|", 1)[0].strip() for _, data in inputs] == [
        "F1",
        "F2",
    ]
    assert [question.finding_id for question in session.saved] == [
        finding.id for finding in ordered_findings
    ]
    assert [question.sequence_number for question in session.saved] == [1, 1]
    assert session.commits == 1


@pytest.mark.asyncio
async def test_generation_skips_a_failed_call_and_saves_other_questions(monkeypatch):
    findings = [make_finding("gap", 0), make_finding("weak_evidence", 1)]
    session = FakeQuestionSession(findings)
    run = SimpleNamespace(id=uuid.uuid4())

    async def fake_run_task(_prompt_id, data, *, checks):
        label = data["finding"].split("|", 1)[0].strip()
        if label == "F1":
            raise RuntimeError("model unavailable")
        result = QuestionList(
            finding_ref=label,
            questions=[
                ClarificationQuestion(
                    sequence_number=1,
                    question_text="What experience have you had with this skill?",
                )
            ],
        )
        assert all(not check(result) for check in checks)
        return result, {}

    monkeypatch.setattr(analysis_service, "run_task", fake_run_task)

    await analysis_service.generate_clarification_questions(
        session, run, {"summary": "Resume"}
    )

    assert len(session.saved) == 1
    assert session.saved[0].finding_id == findings[1].id
    assert session.commits == 1


def test_clarification_response_is_limited_and_not_blank():
    assert ClarificationResponseRequest(response_text=" No, I do not have this ").response_text == (
        "No, I do not have this"
    )
    with pytest.raises(ValueError):
        ClarificationResponseRequest(response_text="   ")
    with pytest.raises(ValueError):
        ClarificationResponseRequest(response_text="x" * 2001)


class FakeAnswerSession:
    def __init__(self, question):
        self.question = question
        self.saved = []
        self.commits = 0

    async def scalar(self, _statement):
        return self.question

    def add(self, row):
        self.saved.append(row)

    async def commit(self):
        self.commits += 1


@pytest.mark.asyncio
async def test_clarification_answer_updates_finding_and_keeps_no_answer_valid(
    monkeypatch,
):
    finding_id = uuid.uuid4()
    user_id = uuid.uuid4()
    resume = SimpleNamespace(content={"summary": "Original resume"})
    analysis = SimpleNamespace(resume=resume)
    finding = SimpleNamespace(
        id=finding_id,
        finding_type="gap",
        title="Missing skill",
        description="This skill is not shown.",
        related_requirement="Use of the required tool",
        position=0,
        evidence=[],
        status="open",
        analysis=analysis,
    )
    question = SimpleNamespace(
        id=uuid.uuid4(),
        finding_id=finding_id,
        question_text="What experience have you had with this tool?",
        status="open",
        finding=finding,
    )
    session = FakeAnswerSession(question)
    user = SimpleNamespace(id=user_id)
    p6_update = FindingUpdate(
        finding_ref="F1",
        new_status="confirmed_gap",
        description="Candidate-provided: they do not have this experience.",
        needs_confirmation=False,
        contradiction_note="",
        usable_facts=[],
    )

    async def fake_run_task(prompt_id, data, *, checks):
        assert session.commits == 1
        assert prompt_id == "P6"
        assert data["candidate_answer"] == "No, I do not have this"
        assert data["finding"].startswith("F1 | gap")
        assert all(not check(p6_update) for check in checks)
        return p6_update, {}

    monkeypatch.setattr(analysis_service, "run_task", fake_run_task)

    result = await analysis_service.respond_to_clarification_question(
        session,
        user,
        question.id,
        "No, I do not have this",
    )

    assert question.status == "answered"
    assert finding.status == "confirmed_gap"
    assert finding.description == p6_update.description
    assert result.finding.id == finding_id
    assert result.needs_confirmation is False
    assert session.saved[0].response_text == "No, I do not have this"
    assert session.saved[0].usable_facts == []
    assert session.commits == 2
