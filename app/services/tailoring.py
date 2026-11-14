import asyncio
import copy
import json
import logging
import re
import uuid
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel
from sqlalchemy import ARRAY, Text, cast, func, select, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.checks import Check, norm
from app.ai.errors import AIOutputError
from app.ai.labels import LabelMap
from app.ai.registry import PROMPTS
from app.ai.runner import run_task, unwrap
from app.ai.schemas import (
    ResumeContent,
    SuggestionsOutput,
    TaskError,
    VerifierOutput,
)
from app.core.errors import AppError
from app.core.enums import DocumentType
from app.db.models.analysis_finding import AnalysisFinding
from app.db.models.analysis_run import AnalysisRun
from app.db.models.application import Application
from app.db.models.finding_clarification_question import FindingClarificationQuestion
from app.db.models.finding_response import FindingResponse as FindingResponseModel
from app.db.models.resume import Resume
from app.db.models.tailoring_suggestion import TailoringSuggestion
from app.db.models.user import User
from app.db.session import SessionLocal
from app.schemas.analysis import TailoringStatusResponse
from app.schemas.analysis import (
    ApplySuggestionsResult,
    SuggestionList,
    SuggestionResponse,
    SuggestionUpdateRequest,
)
from app.schemas.resume import ResumeResponse
from app.services.resume import (
    MAX_CONTENT_CHARS,
    create_version,
    get_owned_resume,
)

log = logging.getLogger(__name__)

NUMBER = re.compile(r"\d[\d,.]*%?")
SENIORITY = {
    "led",
    "managed",
    "owned",
    "directed",
    "headed",
    "architected",
}


def build_ledger(
    content: dict[str, Any], answers: Sequence[tuple[str, str]]
) -> dict[str, str]:
    ledger: dict[str, str] = {}
    summary = content.get("summary")
    if isinstance(summary, str) and summary:
        ledger["summary"] = summary

    for job in content.get("experience", []):
        ledger[job["id"]] = (
            f'{job["title"]}, {job["company"]}, '
            f'{job["start_date"]} to {job["end_date"]}'
        )
        for bullet in job["bullets"]:
            ledger[bullet["id"]] = bullet["text"]

    for education in content.get("education", []):
        ledger[education["id"]] = (
            f'{education["degree"]} {education["field"]}, '
            f'{education["institution"]}'
        )

    ledger["skills"] = ", ".join(
        skill["name"] for skill in content.get("skills", [])
    )
    for label, answer in answers:
        ledger[label] = answer
    return ledger


def node_text(content: dict[str, Any], key: str) -> str | None:
    if key == "summary":
        value = content.get("summary")
        return value if isinstance(value, str) else None

    def find_text(node: Any) -> str | None:
        if isinstance(node, dict):
            if node.get("id") == key and isinstance(node.get("text"), str):
                return node["text"]
            for value in node.values():
                found = find_text(value)
                if found is not None:
                    return found
        elif isinstance(node, list):
            for value in node:
                found = find_text(value)
                if found is not None:
                    return found
        return None

    return find_text(content)


def supported_by_exist(ledger: dict[str, str]) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, SuggestionsOutput):
            return ["the result is not a suggestions output"]
        return [
            f"unknown supported_by entry: {key}"
            for suggestion in result.suggestions
            for key in suggestion.supported_by
            if key not in ledger
        ]

    return check


def original_matches(content: dict[str, Any]) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, SuggestionsOutput):
            return ["the result is not a suggestions output"]
        return [
            f"original_text does not match {suggestion.section_key}"
            for suggestion in result.suggestions
            if node_text(content, suggestion.section_key) is None
            or norm(node_text(content, suggestion.section_key) or "")
            != norm(suggestion.original_text)
        ]

    return check


def numbers_supported(ledger: dict[str, str]) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, SuggestionsOutput):
            return ["the result is not a suggestions output"]
        problems = []
        for suggestion in result.suggestions:
            allowed = " ".join(
                ledger.get(key, "") for key in suggestion.supported_by
            )
            problems.extend(
                f"number {number} is not in the supporting facts"
                for number in NUMBER.findall(suggestion.suggested_text)
                if number not in allowed
            )
        return problems

    return check


def seniority_not_raised(ledger: dict[str, str]) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, SuggestionsOutput):
            return ["the result is not a suggestions output"]
        problems = []
        for suggestion in result.suggestions:
            allowed = set(
                " ".join(
                    ledger.get(key, "") for key in suggestion.supported_by
                )
                .lower()
                .split()
            )
            raised = SENIORITY & (
                set(suggestion.suggested_text.lower().split()) - allowed
            )
            problems.extend(
                f"stronger verb not in the facts: {word}"
                for word in sorted(raised)
            )
        return problems

    return check


def finding_refs_exist(labels: LabelMap) -> Check:
    def check(result: BaseModel) -> list[str]:
        if not isinstance(result, SuggestionsOutput):
            return ["the result is not a suggestions output"]
        return [
            f"unknown finding_ref: {suggestion.finding_ref}"
            for suggestion in result.suggestions
            if suggestion.finding_ref is not None
            and not labels.has(suggestion.finding_ref)
        ]

    return check


async def start_tailoring(
    session: AsyncSession, user: User, analysis_id: uuid.UUID
) -> TailoringStatusResponse:
    run = await session.scalar(
        select(AnalysisRun)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            AnalysisRun.id == analysis_id,
            Application.user_id == user.id,
        )
        .with_for_update()
    )
    if run is None:
        raise AppError(404, "Analysis not found")
    if run.status != "completed" or not isinstance(run.report, dict):
        raise AppError(409, "Analysis must be completed before tailoring")
    tailoring_status = run.report.get("tailoring")
    if tailoring_status == "generating":
        raise AppError(409, "Tailoring is already in progress")
    if tailoring_status == "completed":
        raise AppError(409, "Tailoring has already been completed")

    await session.execute(
        update(AnalysisRun)
        .where(AnalysisRun.id == analysis_id)
        .values(
            report=func.jsonb_set(
                AnalysisRun.report,
                cast(["tailoring"], ARRAY(Text)),
                cast("generating", JSONB),
                True,
            )
        )
    )
    await session.commit()
    return TailoringStatusResponse(
        analysis_id=analysis_id,
        status="generating",
    )


async def _set_report_entry(
    session: AsyncSession,
    analysis_id: uuid.UUID,
    key: str,
    value: Any,
) -> None:
    await session.execute(
        update(AnalysisRun)
        .where(AnalysisRun.id == analysis_id)
        .values(
            report=func.jsonb_set(
                AnalysisRun.report,
                cast([key], ARRAY(Text)),
                cast(value, JSONB),
                True,
            )
        )
    )
    await session.commit()


async def _latest_clarification_answers(
    session: AsyncSession,
    analysis_id: uuid.UUID,
) -> list[tuple[str, str]]:
    rows = (
        await session.execute(
            select(
                FindingResponseModel,
                FindingClarificationQuestion.id,
                AnalysisFinding.status,
            )
            .join(
                FindingClarificationQuestion,
                FindingClarificationQuestion.id
                == FindingResponseModel.clarification_question_id,
            )
            .join(
                AnalysisFinding,
                AnalysisFinding.id == FindingClarificationQuestion.finding_id,
            )
            .where(AnalysisFinding.analysis_id == analysis_id)
            .order_by(
                FindingClarificationQuestion.id,
                FindingResponseModel.created_at.desc(),
                FindingResponseModel.id.desc(),
            )
        )
    ).all()

    latest_by_question = {}
    for response, question_id, finding_status in rows:
        latest_by_question.setdefault(
            question_id, (response, finding_status)
        )

    latest_responses = sorted(
        latest_by_question.values(),
        key=lambda item: (item[0].created_at, item[0].id),
    )
    labels = LabelMap()
    answers = []
    for response, finding_status in latest_responses:
        usable_facts = response.usable_facts
        has_facts = isinstance(usable_facts, list) and any(
            isinstance(fact, str) and fact.strip() for fact in usable_facts
        )
        if finding_status == "confirmed_gap" and not has_facts:
            continue
        answers.append(
            (labels.add("C", response.id), response.response_text)
        )
    return answers


def _log_verification_rejection(reason: str, analysis_id: uuid.UUID) -> None:
    log.warning(
        "tailoring suggestion rejected analysis_id=%s prompt_id=P8 "
        "prompt_version=%s reason=%s",
        analysis_id,
        PROMPTS["P8"].version,
        reason,
    )


async def run_tailoring(analysis_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        try:
            run = await session.get(AnalysisRun, analysis_id)
            if run is None:
                log.warning("tailoring analysis not found analysis_id=%s", analysis_id)
                return
            if run.status != "completed" or not isinstance(run.report, dict):
                raise RuntimeError("analysis is not ready for tailoring")

            resume = await session.get(Resume, run.resume_id)
            if resume is None or not isinstance(resume.content, dict):
                raise RuntimeError("resume is unavailable for tailoring")
            content = ResumeContent.model_validate(resume.content).model_dump(
                mode="json"
            )
            requirements = run.report.get("requirements")
            if not isinstance(requirements, dict):
                raise RuntimeError("analysis report has no requirements")

            findings = list(
                (
                    await session.scalars(
                        select(AnalysisFinding)
                        .where(AnalysisFinding.analysis_id == analysis_id)
                        .order_by(
                            AnalysisFinding.position,
                            AnalysisFinding.created_at,
                            AnalysisFinding.id,
                        )
                    )
                ).all()
            )
            finding_labels = LabelMap()
            finding_lines = []
            for finding in findings:
                label = finding_labels.add("F", finding.id)
                finding_lines.append(
                    f"{label} | {finding.finding_type} | {finding.status} | "
                    f"{finding.description} | {finding.related_requirement or ''}"
                )

            answers = await _latest_clarification_answers(session, analysis_id)
            ledger = build_ledger(content, answers)
            ledger_text = "\n".join(
                f"{key} | {value}" for key, value in ledger.items()
            )
            p7_result, p7_meta = await run_task(
                "P7",
                {
                    "resume_json": json.dumps(content, ensure_ascii=False),
                    "requirements": json.dumps(
                        requirements, ensure_ascii=False
                    ),
                    "findings": "\n".join(finding_lines),
                    "ledger": ledger_text,
                },
                checks=[
                    supported_by_exist(ledger),
                    original_matches(content),
                    numbers_supported(ledger),
                    seniority_not_raised(ledger),
                    finding_refs_exist(finding_labels),
                ],
            )
            suggestions_output = unwrap(p7_result)
            if not isinstance(suggestions_output, SuggestionsOutput):
                raise RuntimeError("P7 returned an unexpected result type")

            verifier_calls = []
            for suggestion in suggestions_output.suggestions:
                supporting_ledger = "\n".join(
                    f"{key} | {ledger[key]}"
                    for key in dict.fromkeys(suggestion.supported_by)
                )
                verifier_calls.append(
                    run_task(
                        "P8",
                        {
                            "ledger": supporting_ledger,
                            "suggested_text": suggestion.suggested_text,
                        },
                    )
                )
            verifier_results = await asyncio.gather(
                *verifier_calls, return_exceptions=True
            )

            kept_suggestions = []
            for suggestion, verifier_result in zip(
                suggestions_output.suggestions, verifier_results
            ):
                if isinstance(verifier_result, asyncio.CancelledError):
                    raise verifier_result
                if isinstance(verifier_result, Exception):
                    reason = (
                        verifier_result.reason
                        if isinstance(verifier_result, AIOutputError)
                        else type(verifier_result).__name__
                    )
                    _log_verification_rejection(reason, analysis_id)
                    continue

                verifier, p8_meta = verifier_result
                if isinstance(verifier, TaskError):
                    _log_verification_rejection(
                        f"{verifier.error}: {verifier.message}", analysis_id
                    )
                    continue
                if not isinstance(verifier, VerifierOutput):
                    _log_verification_rejection(
                        "unexpected verifier result type", analysis_id
                    )
                    continue
                if verifier.verdict != "pass":
                    _log_verification_rejection(
                        "; ".join(
                            f"{claim.words}: {claim.reason}"
                            for claim in verifier.unsupported_claims
                        ),
                        analysis_id,
                    )
                    continue

                finding_id = (
                    finding_labels.resolve(suggestion.finding_ref)
                    if suggestion.finding_ref is not None
                    else None
                )
                kept_suggestions.append(
                    TailoringSuggestion(
                        analysis_id=analysis_id,
                        finding_id=finding_id,
                        section_key=suggestion.section_key,
                        original_text=suggestion.original_text,
                        suggested_text=suggestion.suggested_text,
                        status="pending",
                        ai_meta={
                            "P7": p7_meta,
                            "P8": p8_meta,
                            "change_type": suggestion.change_type,
                            "supported_by": suggestion.supported_by,
                            "reason": suggestion.reason,
                        },
                    )
                )

            if kept_suggestions:
                session.add_all(kept_suggestions)
            await _set_report_entry(
                session,
                analysis_id,
                "unsupported_requirements",
                suggestions_output.unsupported_requirements,
            )
            await _set_report_entry(
                session, analysis_id, "tailoring", "completed"
            )
        except Exception:
            await session.rollback()
            log.exception("tailoring failed analysis_id=%s", analysis_id)
            try:
                await _set_report_entry(session, analysis_id, "tailoring", "failed")
            except Exception:
                await session.rollback()
                log.exception(
                    "tailoring failure status could not be saved analysis_id=%s",
                    analysis_id,
                )


def _suggestion_response(
    suggestion: TailoringSuggestion, warnings: list[str] | None = None
) -> SuggestionResponse:
    metadata = suggestion.ai_meta if isinstance(suggestion.ai_meta, dict) else {}
    supported_by = metadata.get("supported_by")
    return SuggestionResponse(
        id=suggestion.id,
        analysis_id=suggestion.analysis_id,
        finding_id=suggestion.finding_id,
        section_key=suggestion.section_key,
        original_text=suggestion.original_text,
        suggested_text=suggestion.suggested_text,
        user_edited_text=suggestion.user_edited_text,
        status=suggestion.status,
        change_type=metadata.get("change_type"),
        supported_by=(
            [key for key in supported_by if isinstance(key, str)]
            if isinstance(supported_by, list)
            else []
        ),
        reason=(
            metadata.get("reason")
            if isinstance(metadata.get("reason"), str)
            else None
        ),
        warnings=warnings or [],
    )


async def list_suggestions(
    session: AsyncSession,
    user: User,
    analysis_id: uuid.UUID,
) -> SuggestionList:
    owned_analysis_id = await session.scalar(
        select(AnalysisRun.id)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            AnalysisRun.id == analysis_id,
            Application.user_id == user.id,
        )
    )
    if owned_analysis_id is None:
        raise AppError(404, "Analysis not found")

    suggestions = list(
        (
            await session.scalars(
                select(TailoringSuggestion)
                .where(TailoringSuggestion.analysis_id == analysis_id)
                .order_by(
                    TailoringSuggestion.created_at,
                    TailoringSuggestion.id,
                )
            )
        ).all()
    )
    return SuggestionList(
        items=[_suggestion_response(suggestion) for suggestion in suggestions],
        total=len(suggestions),
    )


TERM = re.compile(r"\b(?:[A-Z][A-Za-z0-9+#.-]*|[A-Z]{2,})\b")


def _all_resume_text(node: Any, key: str | None = None) -> list[str]:
    if key in {"id", "parse_warnings"}:
        return []
    if isinstance(node, dict):
        return [
            text
            for child_key, child in node.items()
            for text in _all_resume_text(child, child_key)
        ]
    if isinstance(node, list):
        return [
            text
            for child in node
            for text in _all_resume_text(child)
        ]
    if isinstance(node, str) and node.strip():
        return [node]
    return []


def edit_warnings(
    edited_text: str,
    content: dict[str, Any],
    answers: Sequence[tuple[str, str]],
) -> list[str]:
    source_text = " ".join(_all_resume_text(content) + [answer for _, answer in answers])
    warnings = []
    unsupported_numbers = sorted(
        {
            number
            for number in NUMBER.findall(edited_text)
            if number not in source_text
        }
    )
    if unsupported_numbers:
        warnings.append(
            "This text includes numbers not elsewhere in your resume or "
            f"clarification answers: {', '.join(unsupported_numbers)}."
        )

    known_terms = {term.casefold() for term in TERM.findall(source_text)}
    new_terms = list(
        dict.fromkeys(
            term
            for term in TERM.findall(edited_text)
            if term.casefold() not in known_terms
        )
    )
    if new_terms:
        warnings.append(
            "This text includes terms not elsewhere in your resume or "
            f"clarification answers: {', '.join(new_terms)}."
        )
    return warnings


async def update_suggestion(
    session: AsyncSession,
    user: User,
    suggestion_id: uuid.UUID,
    request: SuggestionUpdateRequest,
) -> SuggestionResponse:
    suggestion = await session.scalar(
        select(TailoringSuggestion)
        .join(AnalysisRun, AnalysisRun.id == TailoringSuggestion.analysis_id)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            TailoringSuggestion.id == suggestion_id,
            Application.user_id == user.id,
        )
        .options(
            selectinload(TailoringSuggestion.analysis)
            .selectinload(AnalysisRun.resume)
        )
    )
    if suggestion is None:
        raise AppError(404, "Tailoring suggestion not found")

    warnings = []
    if request.user_edited_text is not None:
        resume = suggestion.analysis.resume
        if resume is None or not isinstance(resume.content, dict):
            raise AppError(409, "The resume is no longer available")
        answers = await _latest_clarification_answers(
            session, suggestion.analysis_id
        )
        warnings = edit_warnings(
            request.user_edited_text,
            resume.content,
            answers,
        )
        suggestion.user_edited_text = request.user_edited_text
        suggestion.status = "edited"
    else:
        if request.status is None:
            raise AppError(422, "Provide an accepted or rejected status")
        suggestion.status = request.status
        suggestion.user_edited_text = None

    await session.commit()
    return _suggestion_response(suggestion, warnings)


def _set_text_node(node: Any, key: str, value: str) -> bool:
    if isinstance(node, dict):
        if node.get("id") == key and isinstance(node.get("text"), str):
            node["text"] = value
            return True
        for child in node.values():
            if _set_text_node(child, key, value):
                return True
    elif isinstance(node, list):
        for child in node:
            if _set_text_node(child, key, value):
                return True
    return False


def set_node_text(content: dict[str, Any], key: str, value: str) -> bool:
    if key == "summary":
        content["summary"] = value
        return True
    return _set_text_node(content, key, value)


def apply_suggestions(
    content: dict[str, Any],
    suggestions: Sequence[TailoringSuggestion],
) -> tuple[dict[str, Any], list[str]]:
    new_content = copy.deepcopy(content)
    skipped = []
    for suggestion in suggestions:
        current_text = node_text(new_content, suggestion.section_key)
        if (
            current_text is None
            or norm(current_text) != norm(suggestion.original_text)
        ):
            skipped.append(suggestion.section_key)
            continue
        final_text = suggestion.user_edited_text or suggestion.suggested_text
        if not set_node_text(new_content, suggestion.section_key, final_text):
            skipped.append(suggestion.section_key)
    return new_content, skipped


async def apply_tailoring_suggestions(
    session: AsyncSession,
    user: User,
    analysis_id: uuid.UUID,
) -> ApplySuggestionsResult:
    run = await session.scalar(
        select(AnalysisRun)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            AnalysisRun.id == analysis_id,
            Application.user_id == user.id,
        )
        .with_for_update()
    )
    if run is None:
        raise AppError(404, "Analysis not found")

    source = await get_owned_resume(session, user, run.resume_id)
    if not isinstance(source.content, dict):
        raise AppError(409, "The resume is no longer available")

    suggestions = list(
        (
            await session.scalars(
                select(TailoringSuggestion)
                .where(
                    TailoringSuggestion.analysis_id == analysis_id,
                    TailoringSuggestion.status.in_(("accepted", "edited")),
                )
                .order_by(
                    TailoringSuggestion.created_at,
                    TailoringSuggestion.id,
                )
            )
        ).all()
    )
    text_suggestions = []
    advice_ids = []
    for suggestion in suggestions:
        metadata = (
            suggestion.ai_meta
            if isinstance(suggestion.ai_meta, dict)
            else {}
        )
        if metadata.get("change_type") == "reorder":
            advice_ids.append(suggestion.id)
        else:
            text_suggestions.append(suggestion)

    content, skipped = apply_suggestions(source.content, text_suggestions)
    if content == source.content:
        resume = source
        created_new_version = False
    else:
        validated_content = ResumeContent.model_validate(content).model_dump(
            mode="json"
        )
        if len(json.dumps(validated_content, ensure_ascii=False)) > MAX_CONTENT_CHARS:
            raise AppError(413, "The tailored resume content is too large")
        resume = await create_version(
            session,
            user,
            source.id,
            validated_content,
            DocumentType.TAILORED,
            "tailoring_apply",
        )
        created_new_version = True

    return ApplySuggestionsResult(
        resume=ResumeResponse.model_validate(resume),
        created_new_version=created_new_version,
        skipped_section_keys=skipped,
        advice_suggestion_ids=advice_ids,
    )
