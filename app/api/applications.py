import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.response import ApiResponse, success
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.application import (ApplicationCreate, ApplicationList, ApplicationOut,
                                     ApplicationSummary, ApplicationUpdate)
from app.services import application as application_service

router = APIRouter(prefix="/applications", tags=["applications"])


@router.post("", response_model=ApiResponse[ApplicationOut], status_code=201)
async def create_application(
    body: ApplicationCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    application = await application_service.create_application(session, user, body)
    return success(ApplicationOut.model_validate(application), "Application created")


@router.get("", response_model=ApiResponse[ApplicationList])
async def list_applications(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    rows, total = await application_service.list_applications(session, user, limit, offset)
    return success(ApplicationList(
        items=[ApplicationSummary.model_validate(row) for row in rows],
        total=total, limit=limit, offset=offset))


@router.get("/{application_id}", response_model=ApiResponse[ApplicationOut])
async def get_application(
    application_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    application = await application_service.get_owned_application(session, user, application_id)
    return success(ApplicationOut.model_validate(application))


@router.patch("/{application_id}", response_model=ApiResponse[ApplicationOut])
async def update_application(
    application_id: uuid.UUID,
    body: ApplicationUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    application = await application_service.update_application(
        session, user, application_id, body)
    return success(ApplicationOut.model_validate(application), "Application updated")


@router.delete("/{application_id}", response_model=ApiResponse[dict[str, Any]])
async def delete_application(
    application_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await application_service.delete_application(session, user, application_id)
    return success(message="Application deleted")