"""Tombstone endpoints for the removed legacy grading workflow."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query

from app.core.deps import CurrentUser, require_permission, require_roles
from app.core.errors import business_error

router = APIRouter(tags=["旧阅卷链路"], deprecated=True)


def _legacy_grading_disabled():
    raise business_error(
        "LEGACY_GRADING_FEATURE_DISABLED",
        "旧阅卷任务、提交记录和申诉链路已停用，请使用考试下发、考试快照提交和即时判分流程。",
        410,
    )


@router.get("/grading-tasks", deprecated=True)
async def list_grading_tasks(
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("grading.read"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
):
    _ = (page, page_size, status)
    _legacy_grading_disabled()


@router.post("/grading-tasks/{task_id}/run-ai", deprecated=True)
async def run_ai_grading(
    task_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("grading.ai"))],
):
    _ = task_id
    _legacy_grading_disabled()


@router.post("/grading-results/{task_id}/review", deprecated=True)
async def review_grade(
    task_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("grading.review"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = (task_id, data)
    _legacy_grading_disabled()


@router.post("/submissions/{submission_id}/publish-grade", deprecated=True)
async def publish_grade(
    submission_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("grading.publish"))],
):
    _ = submission_id
    _legacy_grading_disabled()


@router.post("/submissions/{submission_id}/appeals", deprecated=True)
async def create_appeal(
    submission_id: str,
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = (submission_id, data)
    _legacy_grading_disabled()


@router.get("/me/submissions", deprecated=True)
async def my_submissions(
    _: Annotated[CurrentUser, Depends(require_roles("WORKER"))],
):
    _legacy_grading_disabled()
