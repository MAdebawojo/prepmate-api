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
)
from app.services import analysis as analysis_service

router = APIRouter(tags=["analyses"])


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