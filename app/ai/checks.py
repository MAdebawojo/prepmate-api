from collections.abc import Callable, Iterator
from collections import Counter
from typing import Any

from pydantic import BaseModel
import re

from app.ai.schemas import (
    FindingUpdate,
    FindingsOutput,
    MatchList,
    QuestionList,
    RequirementList,
)

Check = Callable[[BaseModel], list[str]]


def norm(text: str) -> str:
    return " ".join(text.lower().split())


def collect_ids(node: Any, ids: set[str] | None = None) -> set[str]:
    ids = set() if ids is None else ids
    if isinstance(node, dict):
        if "id" in node:
            ids.add(node["id"])
        for value in node.values():
            collect_ids(value, ids)
    elif isinstance(node, list):
        for value in node:
            collect_ids(value, ids)
    return ids


def iter_evidence(result: BaseModel) -> Iterator[Any]:
    for item in getattr(result, "matches", []) + getattr(result, "findings", []):
        yield from item.evidence


def quotes_exist(source_text: str) -> Check:
    haystack = norm(source_text)

    def check(result: BaseModel) -> list[str]:
        return [
            f"quote not found in the resume: {e.quote[:60]}"
            for e in iter_evidence(result)
            if norm(e.quote) not in haystack
        ]

    return check


def paths_exist(resume_content: dict) -> Check:
    valid = collect_ids(resume_content)

    def check(result: BaseModel) -> list[str]:
        return [
            f"resume_path does not exist: {e.resume_path}"
            for e in iter_evidence(result)
            if e.resume_path not in valid
        ]

    return check


def collect_id_values(node: Any) -> list[str]:
    """
    Collect all nested IDs, preserving duplicates.
    Unlike collect_ids(), this allows us to detect duplicate IDs.
    """
    ids: list[str] = []

    if isinstance(node, dict):
        if isinstance(node.get("id"), str):
            ids.append(node["id"])

        for value in node.values():
            ids.extend(collect_id_values(value))

    elif isinstance(node, list):
        for value in node:
            ids.extend(collect_id_values(value))

    return ids


def bullets_copied_exactly(source_text: str) -> Check:
    """
    Ensure experience and project bullets are grounded
    in the original extracted resume text.
    """
    haystack = norm(source_text)

    def check(result: BaseModel) -> list[str]:
        problems: list[str] = []

        for section_name in ("experience", "projects"):
            sections = getattr(result, section_name, [])

            for section in sections:
                for bullet in section.bullets:
                    if norm(bullet.text) not in haystack:
                        problems.append(
                            f"{section_name} bullet not found in source: "
                            f"{bullet.text[:80]}"
                        )

        return problems

    return check


def dates_valid(result: BaseModel) -> list[str]:
    """Validate experience date formats."""

    pattern = re.compile(
        r"(?:\d{4}(?:-\d{2})?|present)?",
        re.IGNORECASE,
    )

    problems: list[str] = []

    for experience in getattr(result, "experience", []):
        for field in ("start_date", "end_date"):
            value = getattr(experience, field, "")

            if value and not pattern.fullmatch(value.strip()):
                problems.append(
                    f"Invalid {field}: '{value}' "
                    f"for experience '{experience.title}'"
                )

    return problems


def ids_unique(result: BaseModel) -> list[str]:
    """Ensure generated IDs are unique across the resume."""

    ids = collect_id_values(result.model_dump())

    duplicates = [
        value
        for value, count in Counter(ids).items()
        if count > 1
    ]

    if duplicates:
        return [
            f"Duplicate IDs found: {', '.join(duplicates[:10])}"
        ]

    return []


def collect_text(node: Any) -> list[str]:
    """Collect meaningful textual values, excluding IDs and dates."""

    excluded = {
        "id",
        "start_date",
        "end_date",
        "date",
        "parse_warnings",
    }

    values: list[str] = []

    if isinstance(node, dict):
        for key, value in node.items():
            if key not in excluded:
                values.extend(collect_text(value))

    elif isinstance(node, list):
        for item in node:
            values.extend(collect_text(item))

    elif isinstance(node, str) and node.strip():
        values.append(node)

    return values


def coverage_warning(
    source_text: str,
    result: BaseModel,
    threshold: float = 0.95,
) -> str | None:
    """
    Soft coverage heuristic.

    This is a warning, not a validation failure.
    """

    source_words = re.findall(r"\b\w+\b", source_text.lower())

    if not source_words:
        return "Extracted resume text was empty."

    output_text = " ".join(
        collect_text(
            result.model_dump(exclude={"parse_warnings"})
        )
    )

    output_words = re.findall(r"\b\w+\b", output_text.lower())

    source_counts = Counter(source_words)
    output_counts = Counter(output_words)

    matched = sum(
        min(count, output_counts[word])
        for word, count in source_counts.items()
    )

    coverage = matched / len(source_words)

    if coverage < threshold:
        return (
            f"Resume content coverage is approximately {coverage:.0%}. "
            "Review the structured resume against the original document."
        )

    return None


def requirement_ids_ok(result: BaseModel) -> list[str]:
    if not isinstance(result, RequirementList):
        return ["the result is not a requirement list"]

    ids = [requirement.id for requirement in result.requirements]
    problems = []
    if len(ids) != len(set(ids)):
        problems.append("requirement ids must be unique")
    if any(re.fullmatch(r"req_[1-9]\d*", requirement_id) is None for requirement_id in ids):
        problems.append("requirement ids must use the req_<positive integer> format")
    return problems


def covers_all(requirements: RequirementList) -> Check:
    expected_ids = {requirement.id for requirement in requirements.requirements}

    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, MatchList):
            return ["the result is not a match list"]

        match_ids = [match.requirement_id for match in result.matches]
        counts = Counter(match_ids)
        missing = sorted(expected_ids - counts.keys())
        repeated = sorted(requirement_id for requirement_id, count in counts.items() if count > 1)
        unexpected = sorted(counts.keys() - expected_ids)

        problems = []
        if missing:
            problems.append(f"requirements are missing matches: {', '.join(missing)}")
        if repeated:
            problems.append(f"requirements have multiple matches: {', '.join(repeated)}")
        if unexpected:
            problems.append(f"matches reference unknown requirements: {', '.join(unexpected)}")
        return problems

    return check


def req_refs_ok(requirements: RequirementList) -> Check:
    valid_ids = {requirement.id for requirement in requirements.requirements}

    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, FindingsOutput):
            return ["the result is not a findings output"]

        invalid_ids = sorted({
            finding.related_requirement_id
            for finding in result.findings
            if finding.related_requirement_id not in valid_ids
        })
        if invalid_ids:
            return [
                "findings reference unknown requirements: "
                + ", ".join(invalid_ids)
            ]
        return []

    return check


def finding_ref_is(label: str) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, (QuestionList, FindingUpdate)):
            return ["the result does not contain a finding reference"]
        if result.finding_ref != label:
            return [f"finding_ref does not match {label}"]
        return []

    return check
