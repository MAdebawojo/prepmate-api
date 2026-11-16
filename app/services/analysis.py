import asyncio
import json
import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from types import MappingProxyType
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai.checks import (
    collect_ids,
    covers_all,
    finding_ref_is,
    paths_exist,
    quotes_exist,
    requirement_ids_ok,
    req_refs_ok,
)
from app.ai.errors import AIOutputError, AIProviderError
from app.ai.labels import LabelMap
from app.ai.runner import run_task, unwrap
from app.ai.schemas import (
    FindingsOutput,
    FindingUpdate,
    Match,
    MatchList,
    QuestionList,
    Requirement,
    RequirementList,
    TaskError,
)
from app.core.errors import AppError
from app.db.models.analysis_finding import AnalysisFinding
from app.db.models.analysis_run import AnalysisRun
from app.db.models.application import Application
from app.db.models.finding_clarification_question import FindingClarificationQuestion
from app.db.models.finding_response import FindingResponse as FindingResponseModel
from app.db.models.resume import Resume
from app.db.models.user import User
from app.schemas.analysis import (
    AnalysisFindingList,
    AnalysisFindingResponse,
    AnalysisRunList,
    AnalysisRunResponse,
    ClarificationQuestionResponse,
    ClarificationResponseRequest,
    ClarificationResponseResult,
)
from app.services.application import get_owned_application
from app.db.session import SessionLocal

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ScoreConfig:
    match_values: Mapping[str, float]
    importance_weights: Mapping[str, int]


SCORE_CONFIG = ScoreConfig(
    match_values=MappingProxyType(
        {"strong": 1.0, "partial": 0.6, "weak": 0.25, "none": 0.0}
    ),
    importance_weights=MappingProxyType(
        {"required": 3, "preferred": 1, "unclear": 1}
    ),
)


class AnalysisTaskError(Exception):
    def __init__(self, message: str):
        self.message = message
        super().__init__(message)


def compute_score(
    requirements: list[Requirement], matches: list[Match]
) -> float:
    by_id = {match.requirement_id: match for match in matches}
    total = earned = 0.0
    for requirement in requirements:
        weight = SCORE_CONFIG.importance_weights[requirement.importance]
        total += weight
        earned += (
            weight
            * SCORE_CONFIG.match_values[
                by_id[requirement.id].match_level
            ]
        )
    return round(100 * earned / total, 2) if total else 0.0


def score_breakdown(
    requirements: list[Requirement], matches: list[Match]
) -> dict[str, Any]:
    by_id = {match.requirement_id: match for match in matches}
    contributions = []
    total_weight = 0
    earned_weight = 0.0

    for requirement in requirements:
        match = by_id[requirement.id]
        weight = SCORE_CONFIG.importance_weights[requirement.importance]
        match_value = SCORE_CONFIG.match_values[match.match_level]
        earned = weight * match_value
        total_weight += weight
        earned_weight += earned
        contributions.append(
            {
                "requirement_id": requirement.id,
                "original_text": requirement.original_text,
                "importance": requirement.importance,
                "match_level": match.match_level,
                "weight": weight,
                "match_value": match_value,
                "earned": earned,
                "possible": weight,
            }
        )

    return {
        "contributions": contributions,
        "earned": earned_weight,
        "possible": total_weight,
    }


def raise_if_error(result: BaseModel | TaskError) -> None:
    if isinstance(result, TaskError):
        raise AnalysisTaskError(result.message)


def _content_text(node: Any) -> str:
    excluded = {"id", "start_date", "end_date", "date", "parse_warnings"}
    values: list[str] = []

    def collect(value: Any, key: str | None = None) -> None:
        if key in excluded:
            return
        if isinstance(value, dict):
            for child_key, child_value in value.items():
                collect(child_value, child_key)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, str) and value.strip():
            values.append(value.strip())

    collect(node)
    return "\n".join(values)


def _evidence_text(resume: Resume) -> str:
    ai_meta = resume.ai_meta if isinstance(resume.ai_meta, dict) else {}
    extracted_text = ai_meta.get("extracted_text")
    content_text = _content_text(resume.content)
    return "\n".join(
        value
        for value in (extracted_text if isinstance(extracted_text, str) else "", content_text)
        if value.strip()
    )


def _run_response(
    run: AnalysisRun, *, include_report: bool = True
) -> AnalysisRunResponse:
    return AnalysisRunResponse(
        id=run.id,
        application_id=run.application_id,
        resume_id=run.resume_id,
        status=run.status,
        progress_stage=run.progress_stage,
        overall_score=(
            float(run.overall_score) if run.overall_score is not None else None
        ),
        summary=run.summary,
        report=(
            run.report
            if include_report and run.status != "pending"
            else None
        ),
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


async def start_analysis(
    session: AsyncSession,
    user: User,
    application_id: uuid.UUID,
    resume_id: uuid.UUID,
) -> AnalysisRun:
    application = await get_owned_application(
        session, user, application_id, for_update=True
    )
    resume = await session.scalar(
        select(Resume)
        .where(
            Resume.id == resume_id,
            Resume.application_id == application.id,
        )
        .with_for_update()
    )
    if resume is None:
        raise AppError(404, "Resume not found for this application")
    if not isinstance(resume.content, dict) or not _content_text(resume.content):
        raise AppError(409, "This resume has not been structured yet")

    pending_run = await session.scalar(
        select(AnalysisRun.id).where(
            AnalysisRun.resume_id == resume_id,
            AnalysisRun.status == "pending",
        )
    )
    if pending_run is not None:
        raise AppError(409, "An analysis for this resume is already in progress")

    run = AnalysisRun(
        application_id=application.id,
        resume_id=resume.id,
        job_description_snapshot=application.job_description,
        status="pending",
    )
    session.add(run)
    await session.commit()
    await session.refresh(run)
    return run


async def set_progress(
    session: AsyncSession, run: AnalysisRun, stage: str
) -> None:
    run.progress_stage = stage
    await session.commit()


def save_findings(
    session: AsyncSession,
    run: AnalysisRun,
    findings: FindingsOutput,
    requirements: RequirementList,
) -> None:
    requirements_by_id = {
        requirement.id: requirement for requirement in requirements.requirements
    }
    for position, finding in enumerate(findings.findings):
        requirement = requirements_by_id[finding.related_requirement_id]
        session.add(
            AnalysisFinding(
                analysis_id=run.id,
                finding_type=finding.finding_type,
                position=position,
                title=finding.title,
                description=finding.description,
                evidence=[
                    evidence.model_dump(mode="json")
                    for evidence in finding.evidence
                ],
                related_requirement=requirement.original_text,
            )
        )


def _warnings(requirements: RequirementList, resume: Resume) -> list[str]:
    warnings = list(requirements.warnings)
    content = resume.content if isinstance(resume.content, dict) else {}
    parse_warnings = content.get("parse_warnings", [])
    if isinstance(parse_warnings, list):
        warnings.extend(
            warning for warning in parse_warnings if isinstance(warning, str)
        )
    return list(dict.fromkeys(warnings))


def safe_message(error: Exception) -> str:
    if isinstance(error, AnalysisTaskError):
        return error.message
    if isinstance(error, AIProviderError):
        return "The AI service is temporarily unavailable. Please try again later."
    if isinstance(error, AIOutputError):
        return "The AI service could not produce a usable answer. Please try again."
    return "The analysis could not be completed. Please try again."


async def run_analysis(run_id: uuid.UUID) -> None:
    async with SessionLocal() as session:
        run = await session.get(AnalysisRun, run_id)
        if run is None:
            log.warning("analysis run not found run_id=%s", run_id)
            return

        task_meta: dict[str, Any] = {}
        try:
            resume = await session.get(Resume, run.resume_id)
            if resume is None or not isinstance(resume.content, dict):
                raise AnalysisTaskError(
                    "The resume is no longer available. Please run the analysis again."
                )
            text = _evidence_text(resume)
            if not text.strip():
                raise AnalysisTaskError(
                    "The resume has no readable content. Please run the analysis again."
                )

            await set_progress(session, run, "reading the job description")
            requirements_result, m1 = await run_task(
                "P2",
                {"job_description": run.job_description_snapshot},
                checks=[requirement_ids_ok],
            )
            task_meta["P2"] = m1
            raise_if_error(requirements_result)
            if not isinstance(requirements_result, RequirementList):
                raise RuntimeError("P2 returned an unexpected result type")
            requirements = requirements_result

            await set_progress(session, run, "matching your resume")
            matches_result, m2 = await run_task(
                "P3",
                {
                    "resume_json": json.dumps(resume.content, ensure_ascii=False),
                    "valid_resume_paths": json.dumps(
                        sorted(collect_ids(resume.content)),
                        ensure_ascii=False,
                    ),
                    "requirements": requirements.model_dump_json(),
                },
                checks=[
                    quotes_exist(text),
                    paths_exist(resume.content),
                    covers_all(requirements),
                ],
            )
            task_meta["P3"] = m2
            raise_if_error(matches_result)
            if not isinstance(matches_result, MatchList):
                raise RuntimeError("P3 returned an unexpected result type")
            matches = matches_result

            score = compute_score(requirements.requirements, matches.matches)

            await set_progress(session, run, "writing findings")
            findings_result, m3 = await run_task(
                "P4",
                {
                    "resume_json": json.dumps(resume.content, ensure_ascii=False),
                    "matches": matches.model_dump_json(),
                },
                checks=[
                    quotes_exist(text),
                    paths_exist(resume.content),
                    req_refs_ok(requirements),
                ],
            )
            task_meta["P4"] = m3
            raise_if_error(findings_result)
            if not isinstance(findings_result, FindingsOutput):
                raise RuntimeError("P4 returned an unexpected result type")
            findings = findings_result

            breakdown = score_breakdown(requirements.requirements, matches.matches)
            save_findings(session, run, findings, requirements)
            run.overall_score = score
            run.summary = findings.summary
            run.report = {
                "requirements": requirements.model_dump(mode="json"),
                "matches": matches.model_dump(mode="json"),
                "score_breakdown": breakdown,
                "warnings": _warnings(requirements, resume),
                "ai_meta": task_meta,
            }
            run.status = "completed"
            run.completed_at = datetime.now(timezone.utc)
        except Exception as exc:
            log.exception("analysis failed run_id=%s", run_id)
            await session.rollback()
            run = await session.get(AnalysisRun, run_id)
            if run is None:
                log.warning("analysis run deleted before failure was saved run_id=%s", run_id)
                return
            run.status = "failed"
            run.overall_score = None
            run.summary = None
            run.report = {"error": safe_message(exc), "ai_meta": task_meta}
            run.completed_at = datetime.now(timezone.utc)
        finally:
            await session.commit()

        if run.status != "completed":
            return

        try:
            resume = await session.get(Resume, run.resume_id)
            if resume is None or not isinstance(resume.content, dict):
                raise AnalysisTaskError(
                    "The resume is no longer available for clarification generation."
                )
            await generate_clarification_questions(session, run, resume.content)
        except Exception:
            await session.rollback()
            log.exception(
                "clarification question generation failed run_id=%s", run_id
            )


async def generate_clarification_questions(
    session: AsyncSession,
    run: AnalysisRun,
    resume_content: dict[str, Any],
) -> None:
    findings = list(
        (
            await session.scalars(
                select(AnalysisFinding)
                .where(
                    AnalysisFinding.analysis_id == run.id,
                    AnalysisFinding.finding_type.in_(("gap", "weak_evidence")),
                )
                .order_by(
                    AnalysisFinding.position,
                    AnalysisFinding.created_at,
                    AnalysisFinding.id,
                )
            )
        ).all()
    )
    labels = LabelMap()
    eligible_findings: list[tuple[AnalysisFinding, str]] = []
    calls = []

    for finding in findings:
        label = labels.add("F", finding.id)
        eligible_findings.append((finding, label))
        line = (
            f"{label} | {finding.finding_type} | {finding.description} | "
            f"{finding.related_requirement or ''}"
        )
        calls.append(
            run_task(
                "P5",
                {
                    "finding": line,
                    "resume_json": json.dumps(resume_content, ensure_ascii=False),
                },
                checks=[finding_ref_is(label)],
            )
        )

    results = await asyncio.gather(*calls, return_exceptions=True)
    questions_to_save = []
    for (finding, label), result in zip(eligible_findings, results):
        if isinstance(result, asyncio.CancelledError):
            raise result
        if isinstance(result, Exception):
            log.warning(
                "clarification call failed run_id=%s finding_id=%s error_type=%s",
                run.id,
                finding.id,
                type(result).__name__,
            )
            continue

        question_list, _ = result
        if isinstance(question_list, TaskError):
            log.warning(
                "clarification call returned task error run_id=%s "
                "finding_id=%s error=%s",
                run.id,
                finding.id,
                question_list.error,
            )
            continue
        if not isinstance(question_list, QuestionList):
            log.warning(
                "clarification call returned unexpected result run_id=%s "
                "finding_id=%s",
                run.id,
                finding.id,
            )
            continue
        if question_list.finding_ref != label:
            log.warning(
                "clarification call returned mismatched label run_id=%s "
                "finding_id=%s",
                run.id,
                finding.id,
            )
            continue

        questions_to_save.extend(
            FindingClarificationQuestion(
                finding_id=finding.id,
                question_text=question.question_text,
                sequence_number=question.sequence_number,
            )
            for question in question_list.questions
        )

    if questions_to_save:
        session.add_all(questions_to_save)
        await session.commit()


async def respond_to_clarification_question(
    session: AsyncSession,
    user: User,
    question_id: uuid.UUID,
    response_text: str,
) -> ClarificationResponseResult:
    question = await session.scalar(
        select(FindingClarificationQuestion)
        .join(
            AnalysisFinding,
            AnalysisFinding.id == FindingClarificationQuestion.finding_id,
        )
        .join(AnalysisRun, AnalysisRun.id == AnalysisFinding.analysis_id)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            FindingClarificationQuestion.id == question_id,
            Application.user_id == user.id,
        )
        .options(
            selectinload(FindingClarificationQuestion.finding)
            .selectinload(AnalysisFinding.analysis)
            .selectinload(AnalysisRun.resume)
        )
    )
    if question is None:
        raise AppError(404, "Clarification question not found")

    finding = question.finding
    resume = finding.analysis.resume
    if not isinstance(resume.content, dict):
        raise AppError(409, "The resume is no longer available")

    response = FindingResponseModel(
        clarification_question_id=question.id,
        response_text=response_text,
    )
    session.add(response)
    question.status = "answered"
    await session.commit()

    label = LabelMap().add("F", finding.id)
    finding_line = (
        f"{label} | {finding.finding_type} | {finding.title} | "
        f"{finding.description} | {finding.related_requirement or ''}"
    )
    update_result, _ = await run_task(
        "P6",
        {
            "finding": finding_line,
            "question": question.question_text,
            "candidate_answer": response_text,
            "resume_json": json.dumps(resume.content, ensure_ascii=False),
        },
        checks=[finding_ref_is(label)],
    )
    update = unwrap(update_result)
    if not isinstance(update, FindingUpdate):
        raise RuntimeError("P6 returned an unexpected result type")

    finding.status = update.new_status
    finding.description = update.description
    response.usable_facts = update.usable_facts
    await session.commit()

    return ClarificationResponseResult(
        finding=AnalysisFindingResponse(
            id=finding.id,
            finding_type=finding.finding_type,
            position=finding.position,
            title=finding.title,
            description=finding.description,
            evidence=finding.evidence,
            related_requirement=finding.related_requirement,
            status=finding.status,
        ),
        needs_confirmation=update.needs_confirmation,
        contradiction_note=update.contradiction_note,
        usable_facts=update.usable_facts,
    )


async def get_analysis(
    session: AsyncSession, user: User, analysis_id: uuid.UUID
) -> AnalysisRunResponse:
    run = await session.scalar(
        select(AnalysisRun)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            AnalysisRun.id == analysis_id,
            Application.user_id == user.id,
        )
    )
    if run is None:
        raise AppError(404, "Analysis not found")
    return _run_response(run)


async def list_application_analyses(
    session: AsyncSession, user: User, application_id: uuid.UUID
) -> AnalysisRunList:
    application = await get_owned_application(session, user, application_id)
    runs = list(
        (
            await session.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.application_id == application.id)
                .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
            )
        ).all()
    )
    return AnalysisRunList(
        items=[_run_response(run) for run in runs],
        total=len(runs),
    )


async def list_analysis_findings(
    session: AsyncSession, user: User, analysis_id: uuid.UUID
) -> AnalysisFindingList:
    run_id = await session.scalar(
        select(AnalysisRun.id)
        .join(Application, Application.id == AnalysisRun.application_id)
        .where(
            AnalysisRun.id == analysis_id,
            Application.user_id == user.id,
        )
    )
    if run_id is None:
        raise AppError(404, "Analysis not found")

    findings = list(
        (
            await session.scalars(
                select(AnalysisFinding)
                .where(AnalysisFinding.analysis_id == run_id)
                .options(
                    selectinload(AnalysisFinding.clarification_questions)
                )
                .order_by(
                    AnalysisFinding.position,
                    AnalysisFinding.created_at,
                    AnalysisFinding.id,
                )
            )
        ).all()
    )
    items = [
        AnalysisFindingResponse(
            id=finding.id,
            finding_type=finding.finding_type,
            position=finding.position,
            title=finding.title,
            description=finding.description,
            evidence=finding.evidence,
            related_requirement=finding.related_requirement,
            status=finding.status,
            clarification_questions=[
                ClarificationQuestionResponse.model_validate(question)
                for question in sorted(
                    finding.clarification_questions,
                    key=lambda question: question.sequence_number,
                )
            ],
        )
        for finding in findings
    ]
    return AnalysisFindingList(items=items, total=len(items))


async def sweep_stale_runs(session: AsyncSession) -> None:
    await session.execute(
        update(AnalysisRun)
        .where(
            AnalysisRun.status == "pending",
            AnalysisRun.created_at < func.now() - text("interval '10 minutes'"),
        )
        .values(
            status="failed",
            completed_at=func.now(),
            report={
                "error": "The analysis was interrupted. Please run it again."
            },
        )
    )
    await session.commit()
