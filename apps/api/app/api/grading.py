"""Grading 路由 - 阅卷、复核、申诉"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, require_permission
from app.database import get_db
from app.models.grading import Appeal, GradingTask, Submission
from app.schemas.business import AppealCreate, GradingTaskOut, ReviewGrade
from app.schemas.common import paginate, success

router = APIRouter(tags=["阅卷与成绩"])


@router.get("/grading-tasks")
async def list_grading_tasks(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    _: Annotated[CurrentUser, Depends(require_permission("grading.read"))] = None,
):
    query = select(GradingTask).where(GradingTask.tenant_id == user.tenant_id)
    if status:
        query = query.where(GradingTask.status == status)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    tasks = result.scalars().all()
    return success(paginate([GradingTaskOut.model_validate(t).model_dump() for t in tasks], total, page, page_size))


@router.post("/grading-tasks/{task_id}/run-ai")
async def run_ai_grading(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("grading.ai"))],
):
    result = await db.execute(select(GradingTask).where(GradingTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="阅卷任务不存在")
    from app.services.grading_service import run_ai_grade_sync

    await run_ai_grade_sync(db, task_id, user.tenant_id)
    return success(GradingTaskOut.model_validate(task).model_dump())


@router.post("/grading-results/{task_id}/review")
async def review_grade(
    task_id: str,
    data: ReviewGrade,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("grading.review"))],
):
    result = await db.execute(select(GradingTask).where(GradingTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="阅卷任务不存在")
    task.original_score = task.score
    task.score = data.score
    task.grade_source = "corrected"
    task.reviewer_id = user.id
    task.review_comment = data.comment
    task.status = "completed"
    from datetime import datetime, timezone

    task.reviewed_at = datetime.now(timezone.utc)
    await db.flush()
    # 更新提交总分
    submission_result = await db.execute(select(Submission).where(Submission.attempt_id == task.attempt_id))
    submission = submission_result.scalar_one_or_none()
    if submission:
        # 重新计算总分
        all_tasks = await db.execute(select(GradingTask).where(GradingTask.attempt_id == task.attempt_id))
        all_t = all_tasks.scalars().all()
        total = sum(t.score or 0 for t in all_t)
        submission.total_score = total
        submission.status = "corrected"
    return success(GradingTaskOut.model_validate(task).model_dump())


@router.post("/submissions/{submission_id}/publish-grade")
async def publish_grade(
    submission_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("grading.publish"))],
):
    result = await db.execute(select(Submission).where(Submission.id == submission_id))
    submission = result.scalar_one_or_none()
    if submission is None:
        raise HTTPException(status_code=404, detail="提交记录不存在")
    from datetime import datetime, timezone

    submission.status = "published"
    submission.published_at = datetime.now(timezone.utc)
    if submission.total_score is not None:
        submission.is_passed = submission.total_score >= 60.0
    await db.flush()
    return success(
        {
            "id": submission.id,
            "status": submission.status,
            "total_score": submission.total_score,
            "is_passed": submission.is_passed,
        }
    )


@router.post("/submissions/{submission_id}/appeals")
async def create_appeal(
    submission_id: str,
    data: AppealCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(Submission).where(Submission.id == submission_id))
    submission = result.scalar_one_or_none()
    if submission is None:
        raise HTTPException(status_code=404, detail="提交记录不存在")
    if submission.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权操作")
    appeal = Appeal(
        tenant_id=user.tenant_id,
        submission_id=submission_id,
        user_id=user.id,
        reason=data.reason,
        status="pending",
        score_before=submission.total_score,
    )
    db.add(appeal)
    await db.flush()
    return success({"id": appeal.id, "status": appeal.status})


@router.get("/me/submissions")
async def my_submissions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(Submission).where(Submission.user_id == user.id).order_by(Submission.created_at.desc())
    )
    submissions = result.scalars().all()
    return success(
        [
            {
                "id": s.id,
                "exam_id": s.exam_id,
                "attempt_id": s.attempt_id,
                "status": s.status,
                "total_score": s.total_score,
                "max_score": s.max_score,
                "is_passed": s.is_passed,
                "published_at": s.published_at.isoformat() if s.published_at else None,
            }
            for s in submissions
        ]
    )
