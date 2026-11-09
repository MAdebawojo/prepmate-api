import logging
import uuid
from datetime import datetime, timezone
import jwt
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.errors import AppError
from app.core.logging import mask_email
from app.core.security import hash_password, make_token, read_token, verify_password
from app.db.models.user import User
from app.schemas.auth import RegisterRequest

log = logging.getLogger(__name__)

# Checked when the email is unknown, so a wrong email and a wrong password
# take about the same time and give the same answer.
_DUMMY_HASH = hash_password("not-a-real-password")

async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(select(User).where(func.lower(User.email) == email.lower()))

async def send_verification_email(email: str, token: str) -> None:
    link = f"{settings.frontend_url}/verify-email?token={token}"
    # Replace this body with the chosen email provider.
    log.info("verification email queued to=%s", mask_email(email))
    if settings.environment == "development":
        log.info("DEV ONLY verification link: %s", link)

async def register_user(session: AsyncSession, data: RegisterRequest) -> User:
    email = data.email.lower()
    user = User(
        first_name=data.first_name.strip(),
        last_name=data.last_name.strip(),
        email=email,
        password_hash=hash_password(data.password),
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        log.warning("register rejected, email already used email=%s", mask_email(email))
        raise AppError(409, "An account with this email already exists")
    await session.refresh(user)
    await send_verification_email(user.email, make_token(str(user.id), "verify", settings.verification_token_minutes))
    log.info("user registered user_id=%s", user.id)
    return user

async def authenticate(session: AsyncSession, email: str, password: str) -> str:
    # Unverified users are allowed to log in, but they can't do anything until they verify their email.?
    user = await get_user_by_email(session, email)
    password_ok = verify_password(password, user.password_hash if user else _DUMMY_HASH)
    if user is None or not password_ok:
        log.warning("login failed email=%s", mask_email(email))
        raise AppError(401, "Email or password is incorrect")
    log.info("login ok user_id=%s", user.id)
    return make_token(str(user.id), "access", settings.access_token_minutes)

async def verify_email(session: AsyncSession, token: str) -> None:
    invalid = AppError(400, "This verification link is invalid or has expired")
    try:
        user_id = uuid.UUID(read_token(token, "verify"))
    except (jwt.InvalidTokenError, ValueError):
        log.warning("email verification failed, bad token")
        raise invalid
    user = await session.get(User, user_id)
    if user is None:
        log.warning("email verification failed, unknown user")
        raise invalid
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(timezone.utc)
        await session.commit()
        log.info("email verified user_id=%s", user.id)