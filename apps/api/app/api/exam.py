"""Exam 路由 - 考试、答题、提交"""

import json
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    require_permission,
    require_roles,
)
from app.database import get_db
from app.models.exam import Exam, ExamAnswer, ExamAttempt, ExamEvent
from app.models.identity import User
from app.models.operations import ExamParticipant
from app.models.paper import Paper, PaperItem
from app.models.question import Question
from app.schemas.business import (
    AnswerSave,
    ExamAttemptOut,
    ExamCreate,
    ExamEventCreate,
    ExamOut,
    SubmitExam,
)
from app.schemas.common import paginate, success
from app.services.question_service import get_question_options

router = APIRouter(tags=["考试管理"])


@router.post("/exams")
async def create_exam(
    data: ExamCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("exam.create"))],
):
    # 获取试卷并创建快照
    paper_result = await db.execute(
        select(Paper).where(Paper.id == data.paper_id, Paper.tenant_id == user.tenant_id)
    )
    paper = paper_result.scalar_one_or_none()
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    ensure_workshop_access(user, paper.workshop_id)
    items_result = await db.execute(
        select(PaperItem).where(PaperItem.paper_id == data.paper_id).order_by(PaperItem.sort_order)
    )
    items = items_result.scalars().all()
    snapshot = {
        "paper_id": paper.id,
        "paper_name": paper.name,
        "total_score": paper.total_score,
        "duration_minutes": data.duration_minutes,
        "items": [json.loads(i.question_snapshot or "{}") for i in items],
    }
    exam = Exam(
        tenant_id=user.tenant_id,
        paper_id=data.paper_id,
        workshop_id=paper.workshop_id,
        class_id=data.class_id,
        name=data.name,
        description=data.description,
        exam_type=data.exam_type,
        status="draft",
        start_time=data.start_time,
        end_time=data.end_time,
        duration_minutes=data.duration_minutes,
        max_attempts=data.max_attempts,
        passing_score=data.passing_score,
        is_timed=data.is_timed,
        show_result_immediately=data.show_result_immediately,
        allow_review=data.allow_review,
        shuffle_questions=data.shuffle_questions,
        shuffle_options=data.shuffle_options,
        exam_snapshot=json.dumps(snapshot),
        created_by=user.id,
    )
    db.add(exam)
    await db.flush()
    return success(ExamOut.model_validate(exam).model_dump())


@router.post("/exams/{exam_id}/publish")
async def publish_exam(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("exam.publish"))],
):
    result = await db.execute(select(Exam).where(Exam.id == exam_id, Exam.tenant_id == user.tenant_id))
    exam = result.scalar_one_or_none()
    if exam is None:
        raise HTTPException(status_code=404, detail="考试不存在")
    ensure_workshop_access(user, exam.workshop_id)
    exam.status = "published"
    await db.flush()
    return success(ExamOut.model_validate(exam).model_dump())


@router.get("/exams")
async def list_exams(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
):
    query = select(Exam).where(Exam.tenant_id == user.tenant_id, Exam.deleted_at.is_(None))
    query = apply_workshop_scope(query, Exam.workshop_id, user)
    if status:
        query = query.where(Exam.status == status)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    exams = result.scalars().all()
    return success(paginate([ExamOut.model_validate(e).model_dump() for e in exams], total, page, page_size))


@router.get("/me/exams")
async def my_exams(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """考生 - 我的考试列表"""
    query = select(Exam).where(
        Exam.tenant_id == user.tenant_id,
        Exam.status.in_(["published", "in_progress", "completed", "NOT_STARTED", "IN_PROGRESS", "FINISHED"]),
        Exam.deleted_at.is_(None),
    )
    query = query.join(ExamParticipant, ExamParticipant.exam_id == Exam.id).where(
        ExamParticipant.user_id == user.id,
        ExamParticipant.deleted_at.is_(None),
    )
    result = await db.execute(query)
    exams = result.scalars().all()
    # 查询用户是否有尝试
    items = []
    for exam in exams:
        attempt_result = await db.execute(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_id == exam.id,
                ExamAttempt.user_id == user.id,
            )
            .order_by(ExamAttempt.attempt_number.desc())
            .limit(1)
        )
        attempt = attempt_result.scalar_one_or_none()
        items.append(
            {
                "exam": ExamOut.model_validate(exam).model_dump(),
                "attempt": ExamAttemptOut.model_validate(attempt).model_dump() if attempt else None,
            }
        )
    return success(items)


@router.post("/exams/{exam_id}/attempts")
async def create_attempt(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """创建或恢复考试尝试"""
    exam_result = await db.execute(
        select(Exam).where(Exam.id == exam_id, Exam.tenant_id == user.tenant_id, Exam.deleted_at.is_(None))
    )
    exam = exam_result.scalar_one_or_none()
    if exam is None:
        raise HTTPException(status_code=404, detail="考试不存在")
    participant = await db.scalar(
        select(ExamParticipant)
        .where(
            ExamParticipant.exam_id == exam.id,
            ExamParticipant.user_id == user.id,
            ExamParticipant.deleted_at.is_(None),
        )
        .with_for_update()
    )
    if participant is None:
        raise HTTPException(status_code=403, detail="该考试未下发给当前用户")
    # 检查是否有进行中的尝试
    existing = await db.execute(
        select(ExamAttempt).where(
            ExamAttempt.exam_id == exam_id,
            ExamAttempt.user_id == user.id,
            ExamAttempt.status == "in_progress",
        )
    )
    attempt = existing.scalar_one_or_none()
    if attempt:
        # 恢复
        return success(ExamAttemptOut.model_validate(attempt).model_dump())
    # 检查尝试次数
    count_result = await db.execute(
        select(func.count()).select_from(
            select(ExamAttempt)
            .where(
                ExamAttempt.exam_id == exam_id,
                ExamAttempt.user_id == user.id,
            )
            .subquery()
        )
    )
    attempt_count = count_result.scalar()
    if attempt_count >= exam.max_attempts:
        raise HTTPException(status_code=400, detail="已达到最大尝试次数")
    # 创建新尝试
    now = datetime.now(timezone.utc)
    deadline = now + timedelta(minutes=exam.duration_minutes) if exam.is_timed else None
    attempt = ExamAttempt(
        tenant_id=user.tenant_id,
        exam_id=exam_id,
        user_id=user.id,
        attempt_number=attempt_count + 1,
        status="in_progress",
        started_at=now,
        deadline=deadline,
    )
    db.add(attempt)
    await db.flush()
    # 初始化答题记录
    try:
        paper_items_result = await db.execute(
            select(PaperItem).where(PaperItem.paper_id == exam.paper_id).order_by(PaperItem.sort_order)
        )
        paper_items = paper_items_result.scalars().all()
        for pi in paper_items:
            answer = ExamAnswer(
                tenant_id=user.tenant_id,
                attempt_id=attempt.id,
                paper_item_id=pi.id,
                question_id=pi.question_id,
                answer="",
                base_version=1,
            )
            db.add(answer)
    except Exception:
        pass
    exam.total_participants += 1
    return success(ExamAttemptOut.model_validate(attempt).model_dump())


@router.get("/attempts/{attempt_id}")
async def get_attempt(
    attempt_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """获取尝试快照 - 包含题目和已答内容"""
    attempt_result = await db.execute(select(ExamAttempt).where(ExamAttempt.id == attempt_id))
    attempt = attempt_result.scalar_one_or_none()
    if attempt is None:
        raise HTTPException(status_code=404, detail="尝试不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权访问")
    exam_result = await db.execute(select(Exam).where(Exam.id == attempt.exam_id))
    exam = exam_result.scalar_one()
    # 获取试卷总分
    paper_result = await db.execute(select(Paper).where(Paper.id == exam.paper_id))
    paper = paper_result.scalar_one_or_none()
    exam_total_score = paper.total_score if paper else 100.0
    # 获取题目和答案
    answers_result = await db.execute(select(ExamAnswer).where(ExamAnswer.attempt_id == attempt_id))
    answers = answers_result.scalars().all()
    # 合并题目和答案
    answer_map = {a.paper_item_id: a for a in answers}
    paper_items_result = await db.execute(
        select(PaperItem).where(PaperItem.paper_id == exam.paper_id).order_by(PaperItem.sort_order)
    )
    paper_items = paper_items_result.scalars().all()
    question_list = []
    for pi in paper_items:
        ans = answer_map.get(pi.id)
        try:
            q_snapshot = json.loads(pi.question_snapshot or "{}")
        except Exception:
            q_snapshot = {}
        if "options" not in q_snapshot and q_snapshot.get("question_type") in ("single_choice", "multiple_choice"):
            q_result = await db.execute(select(Question).where(Question.id == pi.question_id))
            question = q_result.scalar_one_or_none()
            q_snapshot["options"] = await get_question_options(db, question) if question else []
        # 正式考试不返回答案和解析
        if exam.exam_type == "formal" and attempt.status == "in_progress":
            q_snapshot.pop("answer", None)
            q_snapshot.pop("analysis", None)
        question_list.append(
            {
                "item_id": pi.id,
                "question_id": pi.question_id,
                "section_name": pi.section_name,
                "sort_order": pi.sort_order,
                "score": pi.score,
                "question": q_snapshot,
                "answer": ans.answer if ans else "",
                "is_marked": ans.is_marked if ans else False,
                "saved_at": ans.saved_at.isoformat() if ans and ans.saved_at else None,
            }
        )
    # 计算剩余时间
    remaining_seconds = None
    if attempt.deadline:
        deadline = (
            attempt.deadline.replace(tzinfo=timezone.utc) if attempt.deadline.tzinfo is None else attempt.deadline
        )
        remaining_seconds = max(0, int((deadline - datetime.now(timezone.utc)).total_seconds()))

    return success(
        {
            "attempt": ExamAttemptOut.model_validate(attempt).model_dump(),
            "exam": {
                "id": exam.id,
                "name": exam.name,
                "exam_type": exam.exam_type,
                "duration_minutes": exam.duration_minutes,
                "total_score": exam_total_score,
                "passing_score": exam.passing_score,
                "is_timed": exam.is_timed,
                "show_result_immediately": exam.show_result_immediately,
                "allow_review": exam.allow_review,
            },
            "questions": question_list,
            "remaining_seconds": remaining_seconds,
        }
    )


@router.put("/attempts/{attempt_id}/answers/{item_id}")
async def save_answer(
    attempt_id: str,
    item_id: str,
    data: AnswerSave,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """保存答案 - 幂等"""
    attempt_result = await db.execute(
        select(ExamAttempt).where(ExamAttempt.id == attempt_id).with_for_update()
    )
    attempt = attempt_result.scalar_one_or_none()
    if attempt is None:
        raise HTTPException(status_code=404, detail="尝试不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权操作")
    if attempt.status != "in_progress":
        raise HTTPException(status_code=400, detail="考试已结束")
    answer_result = await db.execute(
        select(ExamAnswer).where(ExamAnswer.attempt_id == attempt_id, ExamAnswer.paper_item_id == item_id)
    )
    answer = answer_result.scalar_one_or_none()
    if answer is None:
        raise HTTPException(status_code=404, detail="题目不属于本次考试")
    if data.client_seq < answer.client_seq:
        return success({"saved": False, "answer_version": attempt.answer_version})
    answer.answer = json.dumps(data.answer)
    answer.is_marked = data.marked
    answer.client_seq = data.client_seq
    answer.base_version = data.base_version
    answer.sync_status = "synced"
    answer.saved_at = datetime.now(timezone.utc)
    attempt.spent_seconds = data.spent_seconds
    attempt.answer_version += 1
    await db.flush()
    return success({"saved": True, "answer_version": attempt.answer_version})


@router.post("/attempts/{attempt_id}/events")
async def report_event(
    attempt_id: str,
    data: ExamEventCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """上报异常行为"""
    attempt = await db.scalar(
        select(ExamAttempt).where(
            ExamAttempt.id == attempt_id,
            ExamAttempt.tenant_id == user.tenant_id,
            ExamAttempt.user_id == user.id,
        )
    )
    if attempt is None:
        raise HTTPException(status_code=404, detail="尝试不存在")
    event = ExamEvent(
        tenant_id=user.tenant_id,
        attempt_id=attempt_id,
        user_id=user.id,
        event_type=data.event_type,
        event_data=json.dumps(data.event_data),
        occurred_at=datetime.now(timezone.utc),
    )
    db.add(event)
    await db.flush()
    return success({"recorded": True})


@router.post("/attempts/{attempt_id}/submit")
async def submit_exam(
    attempt_id: str,
    data: SubmitExam,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("WORKER"))],
):
    """交卷 - 幂等"""
    attempt_result = await db.execute(
        select(ExamAttempt).where(ExamAttempt.id == attempt_id).with_for_update()
    )
    attempt = attempt_result.scalar_one_or_none()
    if attempt is None:
        raise HTTPException(status_code=404, detail="尝试不存在")
    if attempt.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权操作")
    # 幂等：已提交则返回
    if attempt.status in ("submitted", "auto_submitted"):
        return success({"submission_id": attempt.id, "status": attempt.status, "already_submitted": True})
    if attempt.status != "in_progress":
        raise HTTPException(status_code=400, detail="考试不在进行中")
    attempt.status = "submitted"
    attempt.submitted_at = datetime.now(timezone.utc)
    # 更新考试提交数
    exam_result = await db.execute(select(Exam).where(Exam.id == attempt.exam_id))
    exam = exam_result.scalar_one()
    exam.submitted_count += 1
    await db.flush()
    # 触发阅卷
    from app.services.grading_service import grade_submission_sync

    await grade_submission_sync(db, attempt.id, user.tenant_id)
    return success(
        {
            "submission_id": attempt.id,
            "status": attempt.status,
            "grading_status": attempt.grading_status,
        }
    )
