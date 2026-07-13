"""Tombstone endpoints for the removed legacy exam workflow."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query

from app.core.deps import CurrentUser, require_permission, require_roles
from app.core.errors import business_error

router = APIRouter(tags=["旧考试管理"], deprecated=True)


def _legacy_exam_disabled():
    raise business_error(
        "LEGACY_EXAM_FEATURE_DISABLED",
        "旧 exams/paper_items 考试链路已停用，请使用 exam-tasks、paper-versions 和考试快照答题流程。",
        410,
    )


@router.post("/exams", deprecated=True)
async def create_exam(
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("exam.create"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = data
    _legacy_exam_disabled()


@router.post("/exams/{exam_id}/publish", deprecated=True)
async def publish_exam(
    exam_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("exam.publish"))],
):
    _ = exam_id
    _legacy_exam_disabled()


@router.get("/exams", deprecated=True)
async def list_exams(
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
):
    _ = (page, page_size, status)
    _legacy_exam_disabled()


@router.get("/me/exams", deprecated=True)
async def my_exams(
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
):
    _legacy_exam_disabled()


@router.post("/exams/{exam_id}/attempts", deprecated=True)
async def create_attempt(
    exam_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
):
    _ = exam_id
    _legacy_exam_disabled()


@router.get("/attempts/{attempt_id}", deprecated=True)
async def get_attempt(
    attempt_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
):
    _ = attempt_id
    _legacy_exam_disabled()


@router.put("/attempts/{attempt_id}/answers/{item_id}", deprecated=True)
async def save_answer(
    attempt_id: str,
    item_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = (attempt_id, item_id, data)
    _legacy_exam_disabled()


@router.post("/attempts/{attempt_id}/events", deprecated=True)
async def report_event(
    attempt_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = (attempt_id, data)
    _legacy_exam_disabled()


@router.post("/attempts/{attempt_id}/submit", deprecated=True)
async def submit_exam(
    attempt_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = (attempt_id, data)
    _legacy_exam_disabled()
