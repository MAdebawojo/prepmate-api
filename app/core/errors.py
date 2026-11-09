import logging
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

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


async def unhandled_error_handler(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return _error_response(500, "Something went wrong", {})
