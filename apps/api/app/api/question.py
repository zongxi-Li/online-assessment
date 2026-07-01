"""Question 路由 - 题库、出题、审核"""

import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    require_admin_role,
    require_permission,
)
from app.database import get_db
from app.models.operations import PaperQuestion, QuestionResult
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionGenerationTask,
    QuestionReview,
    QuestionVersion,
    StyleProfile,
    StyleProfileVersion,
)
from app.schemas.business import (
    GeneratedQuestionCandidateCreate,
    QuestionCreate,
    QuestionGenerationTaskCreate,
    QuestionGenerationTaskOut,
    QuestionOut,
    QuestionUpdate,
    ReviewRequest,
)
from app.schemas.common import paginate, success
from app.services.audit_service import add_audit_log
from app.services.candidate_generation_service import (
    QuestionCandidateGenerationService,
    QuestionCandidateValidationOrchestrator,
    recalculate_generation_task_counts,
)
from app.services.question_service import (
    get_current_question_version,
    get_question_options,
    parse_json_value,
)
from app.services.storage_service import presigned_get_object

router = APIRouter(tags=["题库与出题"], dependencies=[Depends(require_admin_role)])


class CandidateGenerationRequest(BaseModel):
    knowledgePointIds: list[str] = Field(default_factory=list)
    optionCount: int = 2

    @field_validator("optionCount")
    @classmethod
    def validate_option_count(cls, value: int) -> int:
        if value not in {2, 4}:
            raise ValueError("optionCount 仅允许 2 或 4")
        return value


async def question_to_out(db: AsyncSession, q: Question) -> dict:
    d = QuestionOut.model_validate(q).model_dump()
    d["status"] = q.status.lower()
    d["knowledge_point_ids"] = parse_json_value(q.knowledge_point_ids, [])
    d["tags"] = parse_json_value(q.tags, [])
    d["options"] = await get_question_options(db, q)
    d["source_image_url"] = await presigned_get_object(q.source_image_object_key) if q.source_image_object_key else None
    d["source_context_image_url"] = (
        await presigned_get_object(q.source_context_image_object_key) if q.source_context_image_object_key else None
    )
    return d


def generation_task_to_out(task: QuestionGenerationTask) -> dict:
    data = QuestionGenerationTaskOut.model_validate(task).model_dump()
    data["metadata"] = parse_json_value(task.metadata_json, {})
    return data


def candidate_to_out(candidate: GeneratedQuestionCandidate) -> dict:
    values = candidate.__dict__
    return {
        "id": candidate.id,
        "generation_task_id": candidate.generation_task_id,
        "source_document_id": candidate.source_document_id,
        "question_type": candidate.question_type,
        "stem": candidate.stem,
        "options": parse_json_value(candidate.options, []),
        "correct_answers": parse_json_value(candidate.correct_answers, []),
        "status": candidate.status,
        "validation_status": candidate.validation_status,
        "validation_result": parse_json_value(candidate.validation_result, {}),
        "generation_attempts": candidate.generation_attempts,
        "knowledge_point_ids": parse_json_value(candidate.knowledge_point_ids, []),
        "source_evidence": parse_json_value(candidate.source_evidence, []),
        "generation_prompt_version": candidate.generation_prompt_version,
        "review_prompt_version": candidate.review_prompt_version,
        "model_metadata": parse_json_value(candidate.model_metadata, {}),
        "generated_at": values.get("generated_at"),
        "validated_at": values.get("validated_at"),
        "created_at": values.get("created_at"),
        "updated_at": values.get("updated_at"),
    }


async def get_scoped_generation_task(db: AsyncSession, user: CurrentUser, task_id: str) -> QuestionGenerationTask:
    task = await db.scalar(
        select(QuestionGenerationTask).where(
            QuestionGenerationTask.id == task_id,
            QuestionGenerationTask.tenant_id == user.tenant_id,
            QuestionGenerationTask.deleted_at.is_(None),
        )
    )
    if task is None:
        raise HTTPException(status_code=404, detail="出题任务不存在")
    ensure_workshop_access(user, task.workshop_id)
    return task


async def get_scoped_generation_task_candidate(
    db: AsyncSession,
    user: CurrentUser,
    task: QuestionGenerationTask,
    candidate_id: str,
) -> GeneratedQuestionCandidate:
    candidate = await db.scalar(
        select(GeneratedQuestionCandidate).where(
            GeneratedQuestionCandidate.id == candidate_id,
            GeneratedQuestionCandidate.generation_task_id == task.id,
            GeneratedQuestionCandidate.tenant_id == user.tenant_id,
            GeneratedQuestionCandidate.deleted_at.is_(None),
        )
    )
    if candidate is None:
        raise HTTPException(status_code=404, detail="候选题不存在")
    return candidate


# ===== 题库 =====
@router.get("/questions")
async def list_questions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    question_type: str | None = None,
    status: str | None = None,
    course_id: str | None = None,
    keyword: str | None = None,
    difficulty_min: float | None = None,
    difficulty_max: float | None = None,
    workshop_id: str | None = None,
    source_document_id: str | None = None,
    source_kind: str | None = Query(None, pattern="^(text|image)$"),
    training_only: bool = False,
):
    query = select(Question).where(Question.tenant_id == user.tenant_id, Question.deleted_at.is_(None))
    query = apply_workshop_scope(query, Question.workshop_id, user)
    if training_only:
        query = query.where(Question.workshop_id.is_not(None))
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
        query = query.where(Question.workshop_id == workshop_id)
    if source_document_id:
        query = query.where(Question.source_document_id == source_document_id)
    if source_kind == "image":
        query = query.where(Question.source_image_asset_id.is_not(None))
    elif source_kind == "text":
        query = query.where(Question.source_image_asset_id.is_(None))
    if question_type:
        query = query.where(Question.question_type == question_type)
    if status:
        query = query.where(func.lower(Question.status) == status.lower())
    if course_id:
        query = query.where(Question.course_id == course_id)
    if keyword:
        query = query.where(Question.stem.ilike(f"%{keyword}%"))
    if difficulty_min is not None:
        query = query.where(Question.difficulty >= difficulty_min)
    if difficulty_max is not None:
        query = query.where(Question.difficulty <= difficulty_max)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.order_by(Question.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    questions = result.scalars().all()
    items = []
    for q in questions:
        items.append(await question_to_out(db, q))
    return success(paginate(items, total, page, page_size))


@router.post("/questions")
async def create_question(
    data: QuestionCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.create"))],
):
    workshop_id = data.workshop_id or user.workshop_id
    if data.workshop_id:
        ensure_workshop_access(user, data.workshop_id)
    q = Question(
        tenant_id=user.tenant_id,
        workshop_id=workshop_id,
        course_id=data.course_id,
        question_type=data.question_type,
        stem=data.stem,
        answer=data.answer,
        accepted_answers=json.dumps(data.accepted_answers, ensure_ascii=False),
        analysis=data.analysis,
        difficulty=data.difficulty,
        cognitive_level=data.cognitive_level,
        score=data.score,
        knowledge_point_ids=json.dumps(data.knowledge_point_ids),
        tags=json.dumps(data.tags),
        source="MANUAL",
        created_by=user.id,
    )
    db.add(q)
    await db.flush()
    # 创建初始版本
    version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=q.id,
        version_number=1,
        question_type=data.question_type,
        stem=data.stem,
        options=json.dumps(data.options),
        answer=data.answer,
        accepted_answers=json.dumps(data.accepted_answers, ensure_ascii=False),
        analysis=data.analysis,
        difficulty=data.difficulty,
        cognitive_level=data.cognitive_level,
        score=data.score,
    )
    db.add(version)
    await db.flush()
    return success(await question_to_out(db, q))


@router.get("/questions/{question_id}")
async def get_question(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    return success(await question_to_out(db, q))


@router.patch("/questions/{question_id}")
async def update_question(
    question_id: str,
    data: QuestionUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.edit"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    existing_options = await get_question_options(db, q)
    # 创建新版本
    q.current_version += 1
    new_version = QuestionVersion(
        tenant_id=user.tenant_id,
        question_id=question_id,
        version_number=q.current_version,
        question_type=q.question_type,
        stem=data.stem or q.stem,
        options=json.dumps(data.options if data.options is not None else existing_options),
        answer=data.answer or q.answer,
        accepted_answers=(
            json.dumps(data.accepted_answers, ensure_ascii=False)
            if data.accepted_answers is not None
            else q.accepted_answers
        ),
        analysis=data.analysis or q.analysis,
        difficulty=data.difficulty if data.difficulty is not None else q.difficulty,
        cognitive_level=data.cognitive_level or q.cognitive_level,
        score=data.score if data.score is not None else q.score,
    )
    db.add(new_version)
    # 更新题目
    if data.stem is not None:
        q.stem = data.stem
    if data.answer is not None:
        q.answer = data.answer
    if data.accepted_answers is not None:
        q.accepted_answers = json.dumps(data.accepted_answers, ensure_ascii=False)
    if data.analysis is not None:
        q.analysis = data.analysis
    if data.difficulty is not None:
        q.difficulty = data.difficulty
    if data.cognitive_level is not None:
        q.cognitive_level = data.cognitive_level
    if data.score is not None:
        q.score = data.score
    if data.knowledge_point_ids is not None:
        q.knowledge_point_ids = json.dumps(data.knowledge_point_ids)
    if data.tags is not None:
        q.tags = json.dumps(data.tags)
    q.manually_modified = True
    q.updated_by = user.id
    await db.flush()
    return success(await question_to_out(db, q))


@router.post("/questions/{question_id}/submit-review")
async def submit_review(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.submit"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    if q.status not in ("draft", "changes_requested"):
        raise HTTPException(status_code=400, detail=f"当前状态 {q.status} 不允许提交审核")
    q.status = "pending_review"
    await db.flush()
    return success(await question_to_out(db, q))


@router.post("/questions/{question_id}/approve")
async def approve_question(
    question_id: str,
    req: ReviewRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    if q.status != "pending_review":
        raise HTTPException(status_code=400, detail="题目不在待审核状态")
    version = await get_current_question_version(db, q)
    if version is None:
        raise HTTPException(status_code=400, detail="题目版本不存在")
    review = QuestionReview(
        tenant_id=user.tenant_id,
        question_id=question_id,
        question_version_id=version.id,
        reviewer_id=user.id,
        decision="approved",
        comment=req.comment,
    )
    db.add(review)
    q.status = "published"
    q.quality_score = 0.85  # Mock 质量评分
    await db.flush()
    return success(await question_to_out(db, q))


@router.post("/questions/{question_id}/reject")
async def reject_question(
    question_id: str,
    req: ReviewRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    if q.status != "pending_review":
        raise HTTPException(status_code=400, detail="题目不在待审核状态")
    version = await get_current_question_version(db, q)
    if version is None:
        raise HTTPException(status_code=400, detail="题目版本不存在")
    review = QuestionReview(
        tenant_id=user.tenant_id,
        question_id=question_id,
        question_version_id=version.id,
        reviewer_id=user.id,
        decision="rejected",
        comment=req.comment,
    )
    db.add(review)
    q.status = "draft"
    await db.flush()
    return success(await question_to_out(db, q))


@router.post("/questions/{question_id}/publish")
async def publish_question(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.publish"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    q.status = "published"
    await db.flush()
    return success(await question_to_out(db, q))


@router.post("/questions/{question_id}/disable")
async def disable_question(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.disable"))],
):
    result = await db.execute(
        select(Question).where(Question.id == question_id, Question.tenant_id == user.tenant_id)
    )
    q = result.scalar_one_or_none()
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    q.status = "disabled"
    await db.flush()
    return success(await question_to_out(db, q))


@router.delete("/questions/{question_id}")
async def delete_question(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.disable"))],
):
    q = await db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.tenant_id == user.tenant_id,
            Question.deleted_at.is_(None),
        )
    )
    if q is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, q.workshop_id)
    if q.status == "published":
        raise HTTPException(status_code=409, detail="已发布题目请先停用，避免影响后续追溯")
    if await db.scalar(
        select(PaperQuestion.id).where(
            PaperQuestion.question_id == q.id,
            PaperQuestion.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="题目已被试卷引用，不能删除")
    if await db.scalar(
        select(QuestionResult.id).where(
            QuestionResult.question_id == q.id,
            QuestionResult.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="题目已有考试结果，不能删除")
    before = await question_to_out(db, q)
    q.status = "archived"
    q.deleted_at = datetime.now(timezone.utc)
    q.updated_by = user.id
    add_audit_log(db, user, "delete", "question", q.id, before=before)
    return success({"deleted": True, "id": q.id, "before": before})


# ===== AI 出题 =====
@router.post("/question-generation-tasks")
async def create_generation_task(
    data: QuestionGenerationTaskCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    workshop_id = data.workshop_id or user.workshop_id
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
    elif not user.is_super_admin and (user.role_code or "").upper() != "SYSTEM_ADMIN":
        raise HTTPException(status_code=403, detail="创建任务必须指定有权限的车间")
    task = QuestionGenerationTask(
        tenant_id=user.tenant_id,
        workshop_id=workshop_id,
        course_id=data.course_id,
        status="PENDING",
        progress=0,
        stage="pending",
        config=json.dumps(
            {
                "difficulty_min": data.difficulty_min,
                "difficulty_max": data.difficulty_max,
                "style_profile_id": data.style_profile_id,
            }
        ),
        knowledge_point_ids=json.dumps(data.knowledge_point_ids),
        question_type=data.question_type,
        count=data.count,
        difficulty_min=data.difficulty_min,
        difficulty_max=data.difficulty_max,
        style_profile_id=data.style_profile_id,
        total_candidate_count=0,
        passed_candidate_count=0,
        failed_candidate_count=0,
        generated_count=0,
        accepted_count=0,
        metadata_json=json.dumps(data.metadata, ensure_ascii=False),
        idempotency_key=f"document-ai-{user.tenant_id}-{user.id}-{datetime.now(timezone.utc).timestamp()}",
        created_by=user.id,
    )
    db.add(task)
    await db.flush()
    add_audit_log(db, user, "create", "question_generation_task", task.id, after=generation_task_to_out(task))
    return success(generation_task_to_out(task))


@router.get("/question-generation-tasks")
async def list_generation_tasks(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    workshop_id: str | None = None,
):
    query = select(QuestionGenerationTask).where(
        QuestionGenerationTask.tenant_id == user.tenant_id,
        QuestionGenerationTask.deleted_at.is_(None),
    )
    query = apply_workshop_scope(query, QuestionGenerationTask.workshop_id, user)
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
        query = query.where(QuestionGenerationTask.workshop_id == workshop_id)
    if status:
        query = query.where(QuestionGenerationTask.status == status.upper())
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.execute(
            query.order_by(QuestionGenerationTask.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()
    return success(paginate([generation_task_to_out(row) for row in rows], total, page, page_size))


@router.get("/question-generation-tasks/{task_id}")
async def get_generation_task(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return success(generation_task_to_out(await get_scoped_generation_task(db, user, task_id)))


@router.post("/question-generation-tasks/{task_id}/generate-candidates")
async def generate_generation_task_candidates(
    task_id: str,
    payload: CandidateGenerationRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    add_audit_log(
        db,
        user,
        "start_candidate_generation",
        "question_generation_task",
        task.id,
        after={"knowledgePointIds": payload.knowledgePointIds, "optionCount": payload.optionCount},
    )
    if settings.APP_ENV == "test":
        created = await QuestionCandidateGenerationService().generate_for_task(
            db,
            task,
            user.id,
            knowledge_point_ids=payload.knowledgePointIds or None,
            option_count=payload.optionCount,
        )
        await db.flush()
        await db.refresh(task)
        return success({"task": generation_task_to_out(task), "created": [candidate_to_out(row) for row in created]})

    task.status = "PROCESSING"
    task.stage = "candidate_generation_queued"
    await db.flush()
    from app.worker.celery_app import generate_question_candidates_task

    generate_question_candidates_task.delay(
        task.id,
        user.tenant_id,
        user.id,
        {"knowledgePointIds": payload.knowledgePointIds, "optionCount": payload.optionCount},
    )
    return success({"task": generation_task_to_out(task), "queued": True})


@router.get("/question-generation-tasks/{task_id}/candidates")
async def list_generation_task_candidates(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    task = await get_scoped_generation_task(db, user, task_id)
    query = select(GeneratedQuestionCandidate).where(
        GeneratedQuestionCandidate.tenant_id == user.tenant_id,
        GeneratedQuestionCandidate.generation_task_id == task.id,
        GeneratedQuestionCandidate.deleted_at.is_(None),
    )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.execute(
            query.order_by(GeneratedQuestionCandidate.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).scalars().all()
    return success(paginate([candidate_to_out(row) for row in rows], total, page, page_size))


@router.post("/question-generation-tasks/{task_id}/candidates")
async def create_generation_task_candidate(
    task_id: str,
    data: GeneratedQuestionCandidateCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = GeneratedQuestionCandidate(
        tenant_id=user.tenant_id,
        generation_task_id=task.id,
        source_document_id=data.source_document_id,
        question_type=data.question_type,
        stem=data.stem,
        options=json.dumps(data.options, ensure_ascii=False),
        correct_answers=json.dumps(data.correct_answers, ensure_ascii=False),
        status="DRAFT",
        validation_status="PENDING",
        validation_result=json.dumps(
            {
                "manualCreate": True,
                "providedValidationStatus": data.validation_status,
                "providedStatus": data.status,
                "providedValidationResult": data.validation_result,
            },
            ensure_ascii=False,
        ),
        generation_attempts=0,
        knowledge_point_ids=json.dumps(data.knowledge_point_ids, ensure_ascii=False),
        source_evidence=json.dumps(data.source_evidence, ensure_ascii=False),
        created_by=user.id,
    )
    db.add(candidate)
    await db.flush()
    await recalculate_generation_task_counts(db, task.id)
    add_audit_log(
        db,
        user,
        "create",
        "generated_question_candidate",
        candidate.id,
        after={"generation_task_id": task.id, "status": candidate.status, "validation_status": candidate.validation_status},
    )
    return success(candidate_to_out(candidate))


@router.get("/question-generation-tasks/{task_id}/candidates/{candidate_id}")
async def get_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    return success(candidate_to_out(candidate))


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/validate")
async def validate_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    before = candidate_to_out(candidate)
    result = await QuestionCandidateValidationOrchestrator().validate_candidate(db, task, candidate)
    await db.flush()
    await db.refresh(candidate)
    await db.refresh(task)
    add_audit_log(
        db,
        user,
        "validate",
        "generated_question_candidate",
        candidate.id,
        before={"status": before["status"], "validation_status": before["validation_status"]},
        after={"status": candidate.status, "validation_status": candidate.validation_status, "issues": result},
    )
    return success(candidate_to_out(candidate))


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/repair")
async def repair_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    before = candidate_to_out(candidate)
    result = await QuestionCandidateValidationOrchestrator().repair_candidate(db, task, candidate)
    await db.flush()
    await db.refresh(candidate)
    await db.refresh(task)
    add_audit_log(
        db,
        user,
        "repair",
        "generated_question_candidate",
        candidate.id,
        before={"status": before["status"], "validation_status": before["validation_status"]},
        after={"status": candidate.status, "validation_status": candidate.validation_status, "issues": result},
    )
    return success(candidate_to_out(candidate))


@router.post("/question-generation-tasks/{task_id}/retry")
async def retry_generation_task(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    result = await db.execute(select(QuestionGenerationTask).where(QuestionGenerationTask.id == task_id))
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=404, detail="出题任务不存在")
    ensure_workshop_access(user, task.workshop_id)
    raise HTTPException(status_code=501, detail="第一阶段不实现重新生成")


# ===== 风格校准 =====
@router.get("/style-profiles")
async def list_style_profiles(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(StyleProfile).where(StyleProfile.tenant_id == user.tenant_id))
    profiles = result.scalars().all()
    return success(
        [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "status": p.status,
                "active_version": p.active_version,
                "sample_count": p.sample_count,
            }
            for p in profiles
        ]
    )


@router.post("/style-profiles")
async def create_style_profile(
    data: dict,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("style.create"))],
):
    profile = StyleProfile(
        tenant_id=user.tenant_id,
        name=data["name"],
        description=data.get("description"),
        course_id=data.get("course_id"),
    )
    db.add(profile)
    await db.flush()
    return success({"id": profile.id, "name": profile.name, "status": profile.status})


@router.post("/style-profiles/{profile_id}/calibrate")
async def calibrate_style(
    profile_id: str,
    data: dict,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("style.calibrate"))],
):
    # Mock: 生成风格特征
    features = {
        "language_style": "formal",
        "difficulty_tendency": "medium",
        "option_pattern": "balanced",
        "stem_length": "medium",
    }
    version = StyleProfileVersion(
        tenant_id=user.tenant_id,
        style_profile_id=profile_id,
        version_number=1,
        features=json.dumps(features),
        prompt_text=f"请按照{features['language_style']}风格出题...",
        model_used="mock-gpt-4",
    )
    db.add(version)
    await db.flush()
    return success({"version_id": version.id, "features": features})


@router.post("/style-profile-versions/{version_id}/activate")
async def activate_style_version(
    version_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("style.activate"))],
):
    result = await db.execute(select(StyleProfileVersion).where(StyleProfileVersion.id == version_id))
    version = result.scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=404, detail="风格版本不存在")
    version.is_active = True
    await db.flush()
    return success({"version_id": version_id, "is_active": True})
