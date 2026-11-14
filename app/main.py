from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.ai.errors import AIOutputError, AIProviderError
from app.api import resume
from app.api.analysis import router as analysis_router
from app.api.auth import router as auth_router
from app.api.root import router as root_router
from app.api.applications import router as applications_router

from app.core.config import settings
from app.core.errors import (
    AppError,
    ai_output_error_handler,
    ai_provider_error_handler,
    app_error_handler,
    http_exception_handler,
    request_validation_error_handler,
    unhandled_error_handler,
)
from app.core.logging import setup_logging
from app.db.session import SessionLocal
from app.services.analysis import sweep_stale_runs


@asynccontextmanager
async def lifespan(_: FastAPI):
    async with SessionLocal() as session:
        await sweep_stale_runs(session)
    yield

setup_logging(settings.log_level)

app = FastAPI(title="PrepMate API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError,request_validation_error_handler)
app.add_exception_handler(AIOutputError, ai_output_error_handler)
app.add_exception_handler(AIProviderError, ai_provider_error_handler)

app.add_exception_handler(Exception, unhandled_error_handler)

# Register routers
app.include_router(root_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(applications_router, prefix="/api/v1")
app.include_router(resume.router, prefix="/api/v1")
app.include_router(analysis_router, prefix="/api/v1")
