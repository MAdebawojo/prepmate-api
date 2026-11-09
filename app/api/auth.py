from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.auth import (LoginRequest, RegisterRequest, TokenResponse,
                              UserOut, VerifyEmailRequest)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=UserOut, status_code=201)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    return await auth_service.register_user(session, body)

@router.post("/verify-email", status_code=204)
async def verify_email(body: VerifyEmailRequest, session: AsyncSession = Depends(get_session)):
    await auth_service.verify_email(session, body.token)

@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)):
    token = await auth_service.authenticate(session, body.email, body.password)
    return TokenResponse(access_token=token)

@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user