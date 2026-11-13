from app.ai.checks import covers_all, requirement_ids_ok, req_refs_ok
from app.ai.schemas import (
    Finding,
    FindingsOutput,
    Match,
    MatchList,
    Requirement,
    RequirementList,
)
from app.services.analysis import compute_score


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
