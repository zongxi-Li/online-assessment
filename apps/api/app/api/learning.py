"""Learning 路由 - 错题本、学习报告、推荐"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, require_permission
from app.database import get_db
from app.models.learning import (
    FavoriteQuestion,
    Recommendation,
    WrongQuestion,
)
from app.models.question import Question
from app.schemas.business import RecommendationOut, WrongQuestionOut
from app.schemas.common import paginate, success
from app.services.question_service import get_question_options

router = APIRouter(tags=["学习分析"])


@router.get("/me/wrong-questions")
async def my_wrong_questions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_mastered: bool | None = None,
):
    query = select(WrongQuestion).where(WrongQuestion.user_id == user.id)
    if is_mastered is not None:
        query = query.where(WrongQuestion.is_mastered == is_mastered)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    wrongs = result.scalars().all()
    items = []
    for w in wrongs:
        d = WrongQuestionOut.model_validate(w).model_dump()
        try:
            d["knowledge_point_ids"] = json.loads(w.knowledge_point_ids or "[]")
        except Exception:
            pass
        # 获取题目信息
        q_result = await db.execute(select(Question).where(Question.id == w.question_id))
        q = q_result.scalar_one_or_none()
        d["question"] = (
            {
                "id": q.id,
                "question_type": q.question_type,
                "stem": q.stem,
                "options": await get_question_options(db, q),
                "answer": q.answer,
                "analysis": q.analysis,
            }
            if q
            else None
        )
        items.append(d)
    return success(paginate(items, total, page, page_size))


@router.post("/me/wrong-questions/{wrong_id}/mastered")
async def mark_mastered(
    wrong_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from datetime import datetime, timezone

    result = await db.execute(
        select(WrongQuestion).where(WrongQuestion.id == wrong_id, WrongQuestion.user_id == user.id)
    )
    wq = result.scalar_one_or_none()
    if wq is None:
        raise HTTPException(status_code=404, detail="错题不存在")
    wq.is_mastered = True
    wq.mastered_at = datetime.now(timezone.utc)
    await db.flush()
    return success({"id": wrong_id, "is_mastered": True})


@router.post("/me/favorites/{question_id}")
async def toggle_favorite(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(FavoriteQuestion).where(
            FavoriteQuestion.user_id == user.id,
            FavoriteQuestion.question_id == question_id,
        )
    )
    fav = result.scalar_one_or_none()
    if fav:
        await db.delete(fav)
        return success({"favorited": False})
    else:
        fav = FavoriteQuestion(tenant_id=user.tenant_id, user_id=user.id, question_id=question_id)
        db.add(fav)
        await db.flush()
        return success({"favorited": True})


@router.get("/me/learning-report")
async def my_learning_report(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """个人学习报告"""
    from app.services.learning_service import generate_report_sync

    report = await generate_report_sync(db, user.id, user.tenant_id)
    return success(report)


@router.get("/classes/{class_id}/learning-report")
async def class_report(
    class_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("report.class"))],
):
    """班级学习报告"""
    from app.services.learning_service import generate_class_report_sync

    report = await generate_class_report_sync(db, class_id, user.tenant_id)
    return success(report)


@router.post("/recommendations/generate")
async def generate_recommendations(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """生成推荐练习"""
    from app.services.learning_service import generate_recommendations_sync

    recs = await generate_recommendations_sync(db, user.id, user.tenant_id)
    return success(recs)


@router.get("/me/recommendations")
async def my_recommendations(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(Recommendation)
        .where(
            Recommendation.user_id == user.id,
            Recommendation.is_completed.is_(False),
        )
        .order_by(Recommendation.priority.desc())
    )
    recs = result.scalars().all()
    items = []
    for r in recs:
        d = RecommendationOut.model_validate(r).model_dump()
        try:
            d["question_ids"] = json.loads(r.question_ids or "[]")
            d["knowledge_point_ids"] = json.loads(r.knowledge_point_ids or "[]")
        except Exception:
            pass
        items.append(d)
    return success(items)


# ===== 练习模式 =====
@router.get("/me/practice/questions")
async def practice_questions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    question_type: str | None = None,
    count: int = Query(10, ge=1, le=50),
    mode: str = "random",  # random / wrong / chapter
):
    """获取练习题目"""
    query = select(Question).where(
        Question.tenant_id == user.tenant_id,
        Question.status == "published",
    )
    if question_type:
        query = query.where(Question.question_type == question_type)
    if mode == "wrong":
        # 从错题本获取
        wrong_result = await db.execute(
            select(WrongQuestion)
            .where(
                WrongQuestion.user_id == user.id,
                WrongQuestion.is_mastered.is_(False),
            )
            .limit(count)
        )
        wrongs = wrong_result.scalars().all()
        question_ids = [w.question_id for w in wrongs]
        if question_ids:
            query = query.where(Question.id.in_(question_ids))
    result = await db.execute(query.limit(count))
    questions = result.scalars().all()
    items = []
    for q in questions:
        d = {
            "id": q.id,
            "question_type": q.question_type,
            "stem": q.stem,
            "options": await get_question_options(db, q),
            "answer": q.answer,  # 练习模式可返回答案
            "analysis": q.analysis,
            "difficulty": q.difficulty,
            "score": q.score,
        }
        try:
            d["knowledge_point_ids"] = json.loads(q.knowledge_point_ids or "[]")
        except Exception:
            d["knowledge_point_ids"] = []
        items.append(d)
    return success(items)


@router.post("/me/practice/submit")
async def submit_practice(
    data: dict,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """提交练习 - 即时判题"""
    from app.services.grading_service import grade_practice_sync

    result = await grade_practice_sync(db, data, user.id, user.tenant_id)
    return success(result)
