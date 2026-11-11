import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.models.application import Application
from app.db.models.user import User
from app.schemas.application import ApplicationCreate, ApplicationUpdate

log = logging.getLogger(__name__)


async def get_owned_application(
    session: AsyncSession,
    user: User,
    application_id: uuid.UUID,
    for_update: bool = False,
) -> Application:
    statement = select(Application).where(
        Application.id == application_id,
        Application.user_id == user.id,
    )
    if for_update:
        statement = statement.with_for_update()

    application = await session.scalar(statement)
    if application is None:
        log.warning(
            "application not found or not owned user_id=%s application_id=%s",
            user.id, application_id)
        raise AppError(404, "Application not found")
    return application


async def create_application(
    session: AsyncSession, user: User, data: ApplicationCreate
) -> Application:
    application = Application(user_id=user.id, **data.model_dump())
    session.add(application)
    await session.commit()
    await session.refresh(application)
    log.info("application created user_id=%s application_id=%s", user.id, application.id)
    return application


async def list_applications(
    session: AsyncSession, user: User, limit: int, offset: int
) -> tuple[list[Application], int]:
    total = await session.scalar(
        select(func.count()).select_from(Application).where(Application.user_id == user.id))
    rows = await session.scalars(
        select(Application)
        .where(Application.user_id == user.id)
        .order_by(Application.created_at.desc(), Application.id.desc())
        .limit(limit)
        .offset(offset))
    return list(rows.all()), total or 0


async def update_application(
    session: AsyncSession, user: User, application_id: uuid.UUID, data: ApplicationUpdate
) -> Application:
    application = await get_owned_application(session, user, application_id)
    changes = {k: v for k, v in data.model_dump(exclude_unset=True).items() if v is not None}
    if not changes:
        raise AppError(400, "Send at least one field to change")
    for field, value in changes.items():
        setattr(application, field, value)
    await session.commit()
    await session.refresh(application)
    log.info("application updated user_id=%s application_id=%s fields=%s",
             user.id, application.id, sorted(changes))
    return application


async def delete_application(
    session: AsyncSession, user: User, application_id: uuid.UUID
) -> None:
    application = await get_owned_application(session, user, application_id)
    # Phase B2 adds two lines here: collect the storage paths of this
    # application's resumes before the delete, and remove those files after it.
    await session.delete(application)
    await session.commit()
    log.info("application deleted user_id=%s application_id=%s", user.id, application_id)