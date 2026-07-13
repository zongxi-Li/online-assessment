"""Tombstone endpoints for the removed legacy learning workflow."""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query

from app.core.deps import CurrentUser, require_permission, require_roles
from app.core.errors import business_error

router = APIRouter(tags=["旧学习分析"], deprecated=True)


def _legacy_learning_disabled():
    raise business_error(
        "LEGACY_LEARNING_FEATURE_DISABLED",
        "旧错题本、收藏、学习报告、推荐练习和练习模式已停用，请使用正式考试快照、成绩统计和题库流程。",
        410,
    )


@router.get("/me/wrong-questions", deprecated=True)
async def my_wrong_questions(
    _: CurrentUser,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_mastered: bool | None = None,
):
    _ = (page, page_size, is_mastered)
    _legacy_learning_disabled()


@router.post("/me/wrong-questions/{wrong_id}/mastered", deprecated=True)
async def mark_mastered(
    wrong_id: str,
    _: CurrentUser,
):
    _ = wrong_id
    _legacy_learning_disabled()


@router.post("/me/favorites/{question_id}", deprecated=True)
async def toggle_favorite(
    question_id: str,
    _: CurrentUser,
):
    _ = question_id
    _legacy_learning_disabled()


@router.get("/me/learning-report", deprecated=True)
async def my_learning_report(
    _: CurrentUser,
):
    _legacy_learning_disabled()


@router.get("/classes/{class_id}/learning-report", deprecated=True)
async def class_report(
    class_id: str,
    _: CurrentUser,
    __: Annotated[CurrentUser, Depends(require_permission("report.class"))],
):
    _ = class_id
    _legacy_learning_disabled()


@router.post("/recommendations/generate", deprecated=True)
async def generate_recommendations(
    _: CurrentUser,
):
    _legacy_learning_disabled()


@router.get("/me/recommendations", deprecated=True)
async def my_recommendations(
    _: CurrentUser,
):
    _legacy_learning_disabled()


@router.get("/me/practice/questions", deprecated=True)
async def practice_questions(
    _: CurrentUser,
    question_type: str | None = None,
    count: int = Query(10, ge=1, le=50),
    mode: str = "random",
):
    _ = (question_type, count, mode)
    _legacy_learning_disabled()


@router.post("/me/practice/submit", deprecated=True)
async def submit_practice(
    _: Annotated[CurrentUser, Depends(require_roles("WORKER", "ADMIN", "WORKSHOP_MANAGER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    _ = data
    _legacy_learning_disabled()
