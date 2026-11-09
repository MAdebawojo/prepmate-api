import logging
import uuid
import jwt
from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.security import read_token
from app.db.models.user import User
from app.db.session import get_session

log = logging.getLogger(__name__)
bearer = HTTPBearer(auto_error=False)

async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    session: AsyncSession = Depends(get_session),
) -> User:
    if creds is None:
        raise AppError(401, "You are not signed in")
    try:
        user_id = uuid.UUID(read_token(creds.credentials, "access"))
    except (jwt.InvalidTokenError, ValueError):
        log.warning("rejected an invalid or expired access token")
        raise AppError(401, "Your session has expired. Please sign in again")
    user = await session.get(User, user_id)
    if user is None:
        log.warning("access token for a missing user user_id=%s", user_id)
        raise AppError(401, "You are not signed in")
    return user

async def require_verified_user(user: User = Depends(get_current_user)) -> User:
    if user.email_verified_at is None:
        log.info("blocked unverified user user_id=%s", user.id)
        raise AppError(403, "Please verify your email first")
    return user