from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user
from app.core.response import ApiResponse
from app.db.models.user import User
from app.db.session import get_session
from app.schemas.auth import (LoginRequest, RegisterRequest, TokenResponse,
                              UserOut, VerifyEmailRequest)
from app.services import auth as auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=ApiResponse[UserOut], status_code=201)
async def register(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    user = await auth_service.register_user(session, body)
    return ApiResponse[UserOut](
        status="success",
        data=user,
        message="Account created successfully",
    )

@router.post("/verify-email", response_model=ApiResponse[dict[str, str]])
async def verify_email(body: VerifyEmailRequest, session: AsyncSession = Depends(get_session)):
    await auth_service.verify_email(session, body.token)
    return ApiResponse[dict[str, str]](
        status="success",
        data={},
        message="Email verified successfully",
    )

@router.post("/login", response_model=ApiResponse[TokenResponse])
async def login(body: LoginRequest, session: AsyncSession = Depends(get_session)):
    token = await auth_service.authenticate(session, body.email, body.password)
    return ApiResponse[TokenResponse](
        status="success",
        data=TokenResponse(access_token=token),
        message="Signed in successfully",
    )

@router.get("/me", response_model=ApiResponse[UserOut])
async def me(user: User = Depends(get_current_user)):
    return ApiResponse[UserOut](
        status="success",
        data=user,
        message="User retrieved successfully",
    )
