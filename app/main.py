from fastapi import FastAPI

from app.api.auth import router as auth_router
from app.api.root import router as root_router

from app.core.config import settings
from app.core.errors import (
    AppError,
    app_error_handler,
    unhandled_error_handler,
)
from app.core.logging import setup_logging

setup_logging(settings.log_level)

app = FastAPI(title="PrepMate API")

app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)

# Register routers
app.include_router(root_router)
app.include_router(auth_router)
