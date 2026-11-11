from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    status: Literal["success", "error"]
    data: T
    message: str

def success(data: Any = None, message: str = "") -> ApiResponse[Any]:
    return ApiResponse[Any](
        status="success",
        data={} if data is None else data,
        message=message,
    )