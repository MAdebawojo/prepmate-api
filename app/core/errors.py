import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.ai.errors import AIOutputError, AIProviderError

from app.core.response import ApiResponse

log = logging.getLogger(__name__)


class AppError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message


def _error_response(
    status_code: int,
    message: str,
    data: dict[str, Any],
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    content = ApiResponse[dict[str, Any]](
        status="error",
        data=data,
        message=message,
    ).model_dump(mode="json")
    return JSONResponse(
        status_code=status_code,
        content=content,
        headers=headers,
    )


async def app_error_handler(request: Request, exc: AppError):
    return _error_response(exc.status_code, exc.message, {})


async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    return _error_response(
        exc.status_code,
        str(exc.detail),
        {},
        headers=exc.headers,
    )


async def request_validation_error_handler(
    request: Request,
    exc: RequestValidationError,
):
    errors = [
        {
            "loc": list(error["loc"]),
            "msg": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]
    return _error_response(
        422,
        "Request validation failed",
        {"errors": errors},
    )

async def ai_output_error_handler(request: Request, exc: AIOutputError):
    log.error("ai output error prompt=%s reason=%s", exc.prompt_id, exc.reason)
    return _error_response(
        502, "The AI service could not produce a usable answer. Please try again", {})


async def ai_provider_error_handler(request: Request, exc: AIProviderError):
    log.error("ai provider error: %s", exc)
    return _error_response(
        503, "The AI service is temporarily unavailable. Please try again later", {})

async def unhandled_error_handler(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return _error_response(500, "Something went wrong", {})
