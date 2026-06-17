"""通用 Schema - 分页、统一响应"""

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

T = TypeVar("T")


class PageRequest(BaseModel):
    page: int = 1
    page_size: int = 20


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "success"
    data: Any | None = None


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: dict[str, Any]


class TaskProgressEvent(BaseModel):
    task_id: str
    status: str
    progress: int
    stage: str
    message: str | None = None
    trace_id: str | None = None


def success(data: Any = None, message: str = "success") -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data}


def error(message: str, code: int = -1) -> dict[str, Any]:
    return {"code": code, "message": message, "data": None}


def paginate(items: list[Any], total: int, page: int, page_size: int) -> dict[str, Any]:
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    }
