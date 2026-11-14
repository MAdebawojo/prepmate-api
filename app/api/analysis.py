import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import require_verified_user
from app.core.response import ApiResponse, success
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.analysis import (
    AnalysisFindingList,
    AnalysisRunList,
    AnalysisRunResponse,
    AnalysisStartRequest,
    ClarificationResponseRequest,
    ClarificationResponseResult,
    ApplySuggestionsResult,
    SuggestionList,
    SuggestionResponse,
    SuggestionUpdateRequest,
    TailoringStatusResponse,
)
from app.services import analysis as analysis_service
from app.services import tailoring as tailoring_service

router = APIRouter(tags=["analyses"])


@router.post(
    "/analyses/{analysis_id}/tailoring",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ApiResponse[TailoringStatusResponse],
)
async def start_tailoring(
    analysis_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await tailoring_service.start_tailoring(
        session, user, analysis_id
    )
    background_tasks.add_task(tailoring_service.run_tailoring, analysis_id)
    return success(data=result, message="Tailoring has been queued.")


@router.get(
    "/analyses/{analysis_id}/suggestions",
    response_model=ApiResponse[SuggestionList],
)
async def list_tailoring_suggestions(
    analysis_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await tailoring_service.list_suggestions(
        session, user, analysis_id
    )
    return success(data=result, message="Tailoring suggestions retrieved.")


@router.patch(
    "/tailoring-suggestions/{suggestion_id}",
    response_model=ApiResponse[SuggestionResponse],
)
async def update_tailoring_suggestion(
    suggestion_id: uuid.UUID,
    body: SuggestionUpdateRequest,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await tailoring_service.update_suggestion(
        session, user, suggestion_id, body
    )
    return success(data=result, message="Tailoring suggestion updated.")


@router.post(
    "/analyses/{analysis_id}/apply",
    response_model=ApiResponse[ApplySuggestionsResult],
)
async def apply_tailoring_suggestions(
    analysis_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await tailoring_service.apply_tailoring_suggestions(
        session, user, analysis_id
    )
    return success(data=result, message="Tailoring suggestions applied.")


@router.post(
    "/clarification-questions/{question_id}/responses",
    response_model=ApiResponse[ClarificationResponseResult],
)
async def respond_to_clarification_question(
    question_id: uuid.UUID,
    body: ClarificationResponseRequest,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await analysis_service.respond_to_clarification_question(
        session, user, question_id, body.response_text
    )
    return success(data=result, message="Clarification response saved.")


@router.post(
    "/applications/{application_id}/analyses",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ApiResponse[AnalysisRunResponse],
)
async def start_analysis(
    application_id: uuid.UUID,
    body: AnalysisStartRequest,
    background_tasks: BackgroundTasks,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    run = await analysis_service.start_analysis(
        session, user, application_id, body.resume_id
    )
    background_tasks.add_task(analysis_service.run_analysis, run.id)
    return success(
        data=AnalysisRunResponse(
            id=run.id,
            application_id=run.application_id,
            resume_id=run.resume_id,
            status=run.status,
            progress_stage=run.progress_stage,
            overall_score=None,
            summary=None,
            report=None,
            created_at=run.created_at,
            completed_at=run.completed_at,
        ),
        message="Analysis started.",
    )


@router.get(
    "/analyses/{analysis_id}",
    response_model=ApiResponse[AnalysisRunResponse],
)
async def get_analysis(
    analysis_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await analysis_service.get_analysis(session, user, analysis_id)
    return success(data=result, message="Analysis retrieved successfully.")


@router.get(
    "/applications/{application_id}/analyses",
    response_model=ApiResponse[AnalysisRunList],
)
async def list_application_analyses(
    application_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await analysis_service.list_application_analyses(
        session, user, application_id
    )
    return success(data=result, message="Analysis history retrieved successfully.")


@router.get(
    "/analyses/{analysis_id}/findings",
    response_model=ApiResponse[AnalysisFindingList],
)
async def list_analysis_findings(
    analysis_id: uuid.UUID,
    user: User = Depends(require_verified_user),
    session: AsyncSession = Depends(get_session),
):
    result = await analysis_service.list_analysis_findings(
        session, user, analysis_id
    )
    return success(data=result, message="Analysis findings retrieved successfully.")