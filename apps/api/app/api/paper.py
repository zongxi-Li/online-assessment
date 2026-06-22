"""Paper 路由 - 试卷蓝图、组卷"""

import json
import random
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    require_admin_role,
    require_permission,
)
from app.database import get_db
from app.models.paper import Paper, PaperBlueprint, PaperItem
from app.models.question import Question
from app.schemas.business import (
    PaperBlueprintCreate,
    PaperBlueprintOut,
    PaperGenerateRequest,
    PaperOut,
)
from app.schemas.common import paginate, success
from app.services.question_service import build_question_snapshot, get_question_options

router = APIRouter(tags=["试卷管理"], dependencies=[Depends(require_admin_role)])


@router.post("/paper-blueprints")
async def create_blueprint(
    data: PaperBlueprintCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("paper.create"))],
):
    bp = PaperBlueprint(
        tenant_id=user.tenant_id,
        course_id=data.course_id,
        name=data.name,
        description=data.description,
        total_score=data.total_score,
        duration_minutes=data.duration_minutes,
        config=json.dumps(data.config),
        created_by=user.id,
    )
    db.add(bp)
    await db.flush()
    return success(PaperBlueprintOut.model_validate(bp).model_dump())


@router.get("/paper-blueprints")
async def list_blueprints(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(PaperBlueprint).where(PaperBlueprint.tenant_id == user.tenant_id))
    bps = result.scalars().all()
    items = []
    for bp in bps:
        d = PaperBlueprintOut.model_validate(bp).model_dump()
        try:
            d["config"] = json.loads(bp.config or "{}")
        except Exception:
            d["config"] = {}
        items.append(d)
    return success(items)


@router.post("/papers/generate")
async def generate_paper(
    data: PaperGenerateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("paper.generate"))],
):
    # 获取蓝图
    bp_result = await db.execute(
        select(PaperBlueprint).where(
            PaperBlueprint.id == data.blueprint_id,
            PaperBlueprint.tenant_id == user.tenant_id,
        )
    )
    bp = bp_result.scalar_one_or_none()
    if bp is None:
        raise HTTPException(status_code=404, detail="试卷蓝图不存在")
    try:
        config = json.loads(bp.config or "{}")
    except Exception:
        config = {}

    sections = config.get(
        "sections",
        [
            {"name": "单选题", "question_type": "single_choice", "count": 10, "score_per": 2},
            {"name": "多选题", "question_type": "multiple_choice", "count": 5, "score_per": 4},
            {"name": "判断题", "question_type": "true_false", "count": 10, "score_per": 2},
        ],
    )

    papers = []
    for paper_idx in range(data.count):
        paper = Paper(
            tenant_id=user.tenant_id,
            blueprint_id=bp.id,
            course_id=bp.course_id,
            name=f"{data.name}{'-' + str(paper_idx + 1) if data.count > 1 else ''}",
            total_score=bp.total_score,
            duration_minutes=bp.duration_minutes,
            status="draft",
            is_generated=True,
            created_by=user.id,
        )
        db.add(paper)
        await db.flush()

        sort_order = 0
        for section in sections:
            q_type = section.get("question_type", "single_choice")
            count = section.get("count", 5)
            score_per = section.get("score_per", 2)
            # 从已发布题库中随机抽取
            q_query = select(Question).where(
                Question.tenant_id == user.tenant_id,
                Question.question_type == q_type,
                Question.status == "published",
            )
            q_result = await db.execute(q_query)
            all_questions = q_result.scalars().all()
            selected = random.sample(all_questions, min(count, len(all_questions))) if all_questions else []
            for q in selected:
                snapshot = await build_question_snapshot(db, q)
                item = PaperItem(
                    tenant_id=user.tenant_id,
                    paper_id=paper.id,
                    question_id=q.id,
                    section_name=section.get("name", ""),
                    sort_order=sort_order,
                    score=score_per,
                    question_snapshot=json.dumps(snapshot),
                )
                db.add(item)
                sort_order += 1
        papers.append({"id": paper.id, "name": paper.name, "status": paper.status})
    return success(papers)


@router.get("/papers")
async def list_papers(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    query = select(Paper).where(Paper.tenant_id == user.tenant_id, Paper.deleted_at.is_(None))
    query = apply_workshop_scope(query, Paper.workshop_id, user)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    papers = result.scalars().all()
    return success(paginate([PaperOut.model_validate(p).model_dump() for p in papers], total, page, page_size))


@router.get("/papers/{paper_id}/preview")
async def preview_paper(
    paper_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(Paper).where(Paper.id == paper_id, Paper.tenant_id == user.tenant_id))
    paper = result.scalar_one_or_none()
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    ensure_workshop_access(user, paper.workshop_id)
    items_result = await db.execute(
        select(PaperItem).where(PaperItem.paper_id == paper_id).order_by(PaperItem.sort_order)
    )
    items = items_result.scalars().all()
    sections = {}
    for item in items:
        section_name = item.section_name or "默认"
        if section_name not in sections:
            sections[section_name] = []
        try:
            snapshot = json.loads(item.question_snapshot or "{}")
        except Exception:
            snapshot = {}
        if "options" not in snapshot and snapshot.get("question_type") in ("single_choice", "multiple_choice"):
            q_result = await db.execute(select(Question).where(Question.id == item.question_id))
            question = q_result.scalar_one_or_none()
            snapshot["options"] = await get_question_options(db, question) if question else []
        sections[section_name].append(
            {
                "item_id": item.id,
                "question_id": item.question_id,
                "score": item.score,
                "sort_order": item.sort_order,
                "question": snapshot,
            }
        )
    return success(
        {
            "paper": PaperOut.model_validate(paper).model_dump(),
            "sections": sections,
            "total_items": len(items),
        }
    )


@router.post("/papers/{paper_id}/publish")
async def publish_paper(
    paper_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("paper.publish"))],
):
    result = await db.execute(select(Paper).where(Paper.id == paper_id, Paper.tenant_id == user.tenant_id))
    paper = result.scalar_one_or_none()
    if paper is None:
        raise HTTPException(status_code=404, detail="试卷不存在")
    ensure_workshop_access(user, paper.workshop_id)
    paper.status = "published"
    await db.flush()
    return success(PaperOut.model_validate(paper).model_dump())
