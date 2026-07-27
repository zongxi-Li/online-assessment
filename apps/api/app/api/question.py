"""Question 路由 - 题库、出题、审核"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator, model_validator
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
from app.core.image_generation_modes import get_image_generation_mode_spec, normalize_image_generation_mode
from app.core.text_generation_modes import (
    QuestionGenerationDifficulty,
    get_text_generation_mode_spec,
    normalize_question_generation_difficulty,
    normalize_text_generation_mode,
    resolve_required_selection_count,
)
from app.database import get_db
from app.models.document_knowledge import DocumentKnowledgePoint, SourceDocument
from app.models.operations import PaperQuestion, QuestionResult
from app.models.question import (
    GeneratedQuestionCandidate,
    Question,
    QuestionDocumentAiSource,
    QuestionGenerationTask,
    QuestionReview,
    QuestionSourceTrace,
    QuestionVersion,
    StyleProfile,
    StyleProfileVersion,
)
from app.models.question_detail import QuestionOption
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
from app.services.candidate_review_publish_service import (
    CandidatePublishService,
    CandidateReviewService,
    KnowledgePointCoverageService,
    QuestionDuplicateDetectionService,
    batch_result,
    candidate_out,
    candidate_out_with_media,
    compute_candidate_content_hash,
    ensure_candidate_hash,
    json_loads,
)
from app.services.image_knowledge_candidate_generation_service import ImageKnowledgeCandidateGenerationService
from app.services.knowledge_block_candidate_generation_service import KnowledgeBlockCandidateGenerationService
from app.services.question_image_evidence_service import question_image_evidence_service
from app.services.question_service import (
    get_current_question_version,
    get_question_options,
    parse_json_value,
)
from app.services.question_stem_maintenance_service import QuestionStemMaintenanceService

router = APIRouter(tags=["题库与出题"], dependencies=[Depends(require_admin_role)])
logger = logging.getLogger(__name__)


class CandidateGenerationRequest(BaseModel):
    knowledgePointIds: list[str] = Field(default_factory=list)
    optionCount: int = 4

    @field_validator("optionCount")
    @classmethod
    def validate_option_count(cls, value: int) -> int:
        if value != 4:
            raise ValueError("旧二选一生成链路已清理，optionCount 仅支持 4")
        return value


class CoverageGenerateMissingRequest(BaseModel):
    knowledgePointIds: list[str] = Field(default_factory=list)
    optionCount: int = 4
    force: bool = False

    @field_validator("optionCount")
    @classmethod
    def validate_option_count(cls, value: int) -> int:
        if value != 4:
            raise ValueError("旧二选一生成链路已清理，optionCount 仅支持 4")
        return value


class KnowledgeBlockCandidateGenerationRequest(BaseModel):
    knowledge_block_ids: list[str] = Field(min_length=1)
    question_types: list[str] = Field(default_factory=lambda: ["single_choice"])
    option_count: int = 4
    generation_mode: str | None = None
    difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD
    max_candidates: int = Field(default=20, ge=1, le=100)

    @field_validator("option_count")
    @classmethod
    def validate_option_count(cls, value: int) -> int:
        if value not in {2, 4}:
            raise ValueError("option_count 仅支持 2 或 4，且 2 必须显式使用 TEXT_BINARY_SINGLE")
        return value

    @field_validator("question_types")
    @classmethod
    def validate_question_types(cls, value: list[str]) -> list[str]:
        if not value or any(item not in {"single_choice", "multiple_choice"} for item in value):
            raise ValueError("知识块候选题当前仅支持 single_choice 或 multiple_choice")
        return value


    @model_validator(mode="after")
    def validate_generation_mode_compatibility(self):
        normalized = normalize_text_generation_mode(self.generation_mode)
        fields_set = self.model_fields_set
        difficulty = normalize_question_generation_difficulty(self.difficulty)
        if normalized is not None:
            spec = get_text_generation_mode_spec(normalized)
            if "option_count" in fields_set and self.option_count != spec.option_count:
                raise ValueError("option_count 与 generation_mode 不一致")
            if "question_types" in fields_set and self.question_types != [spec.question_type]:
                raise ValueError("question_types 与 generation_mode 不一致")
            self.generation_mode = spec.generation_mode
            self.question_types = [spec.question_type]
            self.option_count = spec.option_count
            if difficulty == QuestionGenerationDifficulty.EASY and spec.generation_mode != "TEXT_BINARY_SINGLE":
                raise ValueError("EASY 难度当前仅支持 TEXT_BINARY_SINGLE")
            return self
        if self.option_count != 4:
            raise ValueError("旧二选一生成链路已清理，option_count=2 必须显式使用 TEXT_BINARY_SINGLE")
        if self.question_types != ["single_choice"]:
            raise ValueError("generation_mode 缺失时仅兼容 single_choice 四选一请求")
        if difficulty == QuestionGenerationDifficulty.EASY:
            raise ValueError("EASY 难度当前仅支持 TEXT_BINARY_SINGLE")
        return self


class ImageKnowledgeCandidateGenerationRequest(BaseModel):
    document_id: str | None = None
    knowledge_block_ids: list[str] | None = None
    image_reference_ids: list[str] | None = None
    option_count: int = 4
    generation_mode: str | None = None
    difficulty: QuestionGenerationDifficulty = QuestionGenerationDifficulty.STANDARD
    max_candidates: int = Field(default=20, ge=1, le=100)

    @field_validator("option_count")
    @classmethod
    def validate_option_count(cls, value: int) -> int:
        if value not in {2, 4}:
            raise ValueError("option_count 仅支持 2 或 4，且 2 必须显式使用 IMAGE_BINARY_SINGLE")
        return value

    @model_validator(mode="after")
    def validate_generation_mode_compatibility(self):
        normalized = normalize_image_generation_mode(self.generation_mode)
        fields_set = self.model_fields_set
        difficulty = normalize_question_generation_difficulty(self.difficulty)
        if normalized is not None:
            spec = get_image_generation_mode_spec(normalized)
            if "option_count" in fields_set and self.option_count != spec.option_count:
                raise ValueError("option_count 与 generation_mode 不一致")
            self.generation_mode = spec.generation_mode
            self.option_count = spec.option_count
            if difficulty == QuestionGenerationDifficulty.EASY and spec.generation_mode != "IMAGE_BINARY_SINGLE":
                raise ValueError("EASY 难度当前仅支持 IMAGE_BINARY_SINGLE")
            return self
        if self.option_count != 4:
            raise ValueError("旧二选一生成链路已清理，option_count=2 必须显式使用 IMAGE_BINARY_SINGLE")
        if difficulty == QuestionGenerationDifficulty.EASY:
            raise ValueError("EASY 难度当前仅支持 IMAGE_BINARY_SINGLE")
        return self


class CandidateEditRequest(BaseModel):
    question_type: str | None = None
    stem: str | None = None
    options: list[dict] | None = None
    correct_answers: list[str] | None = None
    generation_mode: str | None = None
    required_selection_count: int | None = Field(default=None, ge=1)
    knowledge_point_ids: list[str] | None = None
    source_evidence: list[dict] | None = None


class CandidateApproveRequest(BaseModel):
    comment: str | None = None
    allowPossibleDuplicate: bool = True


class CandidateRejectRequest(BaseModel):
    rejectionCode: str = "OTHER"
    rejectionReason: str


class CandidateRegenerateRequest(BaseModel):
    reason: str | None = None


class BatchCandidateIdsRequest(BaseModel):
    candidateIds: list[str] = Field(min_length=1)
    comment: str | None = None
    allowPossibleDuplicate: bool = True


class BatchRejectRequest(BaseModel):
    candidateIds: list[str] = Field(min_length=1)
    rejectionCode: str = "OTHER"
    rejectionReason: str


async def question_to_out(db: AsyncSession, q: Question) -> dict:
    d = QuestionOut.model_validate(q).model_dump()
    d["status"] = q.status.lower()
    d["required_selection_count"] = resolve_required_selection_count(q.question_type, q.required_selection_count)
    d["knowledge_point_ids"] = parse_json_value(q.knowledge_point_ids, [])
    d["tags"] = parse_json_value(q.tags, [])
    d["options"] = await get_question_options(db, q)
    return await question_image_evidence_service.add_preview_to_question_payload(db, d, tenant_id=q.tenant_id)


def generation_task_to_out(task: QuestionGenerationTask) -> dict:
    data = QuestionGenerationTaskOut.model_validate(task).model_dump()
    data["metadata"] = parse_json_value(task.metadata_json, {})
    return data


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


async def ensure_published_candidate_not_in_paper_or_results(
    db: AsyncSession,
    candidate: GeneratedQuestionCandidate,
    *,
    tenant_id: str,
) -> None:
    question_id = candidate.published_question_id
    if not question_id:
        return
    paper_ref = await db.scalar(
        select(PaperQuestion.id).where(
            PaperQuestion.tenant_id == tenant_id,
            PaperQuestion.question_id == question_id,
            PaperQuestion.deleted_at.is_(None),
        )
    )
    if paper_ref:
        raise HTTPException(status_code=409, detail="候选题已进入试卷，不能删除")
    result_ref = await db.scalar(
        select(QuestionResult.id).where(
            QuestionResult.tenant_id == tenant_id,
            QuestionResult.question_id == question_id,
            QuestionResult.deleted_at.is_(None),
        )
    )
    if result_ref:
        raise HTTPException(status_code=409, detail="候选题已有作答结果，不能删除")


async def soft_delete_candidate_and_unreferenced_question(
    db: AsyncSession,
    candidate: GeneratedQuestionCandidate,
    *,
    user_id: str,
    tenant_id: str,
    now: datetime,
) -> dict:
    await ensure_published_candidate_not_in_paper_or_results(db, candidate, tenant_id=tenant_id)
    question_id = candidate.published_question_id
    question_version_id = candidate.published_question_version_id
    candidate.deleted_at = now
    candidate.updated_at = now
    candidate.updated_by = user_id
    deleted_question = False
    if question_id:
        question = await db.scalar(
            select(Question).where(
                Question.id == question_id,
                Question.tenant_id == tenant_id,
                Question.deleted_at.is_(None),
            )
        )
        if question:
            question.deleted_at = now
            question.updated_at = now
            question.updated_by = user_id
            deleted_question = True
        for version in (
            await db.scalars(
                select(QuestionVersion).where(
                    QuestionVersion.tenant_id == tenant_id,
                    QuestionVersion.question_id == question_id,
                    QuestionVersion.deleted_at.is_(None),
                )
            )
        ).all():
            version.deleted_at = now
            version.updated_at = now
            version.updated_by = user_id
        for option in (
            await db.scalars(
                select(QuestionOption).where(
                    QuestionOption.tenant_id == tenant_id,
                    QuestionOption.question_id == question_id,
                    QuestionOption.deleted_at.is_(None),
                )
            )
        ).all():
            option.deleted_at = now
            option.updated_at = now
            option.updated_by = user_id
    return {
        "candidateId": candidate.id,
        "deleted": True,
        "questionId": question_id,
        "questionVersionId": question_version_id,
        "deletedQuestion": deleted_question,
    }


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
    source_kind: str | None = Query(None, pattern="^text$"),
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
        required_selection_count=data.required_selection_count,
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
        required_selection_count=data.required_selection_count,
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
        required_selection_count=(
            data.required_selection_count if data.required_selection_count is not None else q.required_selection_count
        ),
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
    if data.required_selection_count is not None:
        q.required_selection_count = data.required_selection_count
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
        idempotency_key=f"document-ai-{uuid.uuid4().hex}",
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
        QuestionGenerationTask.status != "DELETED",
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


@router.post("/question-generation-tasks/{task_id}/normalize-question-stems")
async def normalize_generation_task_question_stems(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.edit"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    return success(await QuestionStemMaintenanceService().normalize_task_stems(db, task, user))


@router.delete("/question-generation-tasks/{task_id}")
async def delete_generation_task(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    if task.status in {"PROCESSING", "VALIDATING"}:
        raise HTTPException(status_code=409, detail="出题任务正在运行，不能删除")
    now = datetime.now(timezone.utc)
    documents = (
        await db.scalars(
            select(SourceDocument).where(
                SourceDocument.generation_task_id == task.id,
                SourceDocument.tenant_id == user.tenant_id,
                SourceDocument.deleted_at.is_(None),
            )
        )
    ).all()
    knowledge_points = (
        await db.scalars(
            select(DocumentKnowledgePoint).where(
                DocumentKnowledgePoint.generation_task_id == task.id,
                DocumentKnowledgePoint.tenant_id == user.tenant_id,
                DocumentKnowledgePoint.deleted_at.is_(None),
            )
        )
    ).all()
    candidates = (
        await db.scalars(
            select(GeneratedQuestionCandidate).where(
                GeneratedQuestionCandidate.generation_task_id == task.id,
                GeneratedQuestionCandidate.tenant_id == user.tenant_id,
                GeneratedQuestionCandidate.deleted_at.is_(None),
                GeneratedQuestionCandidate.status != "PUBLISHED",
                GeneratedQuestionCandidate.published_question_id.is_(None),
            )
        )
    ).all()
    for row in [*documents, *knowledge_points, *candidates]:
        row.deleted_at = now
        row.updated_by = user.id
    before = generation_task_to_out(task)
    task.status = "DELETED"
    task.deleted_at = now
    task.updated_by = user.id
    add_audit_log(
        db,
        user,
        "delete",
        "question_generation_task",
        task.id,
        before=before,
        after={"document_count": len(documents), "knowledge_point_count": len(knowledge_points), "candidate_count": len(candidates)},
    )
    return success({"deleted": True, "id": task.id})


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
        for row in created:
            ensure_candidate_hash(row)
            if row.validation_status == "PASSED":
                row.validated_content_hash = row.content_hash
            await QuestionDuplicateDetectionService().check(db, row)
        return success({"task": generation_task_to_out(task), "created": [await candidate_out_with_media(db, row) for row in created]})

    task.status = "PROCESSING"
    task.stage = "candidate_generation_queued"
    await db.flush()
    await db.refresh(task)
    from app.worker.celery_app import generate_question_candidates_task

    generate_question_candidates_task.delay(
        task.id,
        user.tenant_id,
        user.id,
        {"knowledgePointIds": payload.knowledgePointIds, "optionCount": payload.optionCount},
    )
    return success({"task": generation_task_to_out(task), "queued": True})


@router.post("/question-generation-tasks/{task_id}/generate-from-knowledge-blocks")
async def generate_generation_task_candidates_from_knowledge_blocks(
    task_id: str,
    payload: KnowledgeBlockCandidateGenerationRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    add_audit_log(
        db,
        user,
        "start_knowledge_block_candidate_generation",
        "question_generation_task",
        task.id,
        after=payload.model_dump(),
    )
    before_questions = await db.scalar(select(func.count()).select_from(Question).where(Question.tenant_id == user.tenant_id)) or 0
    generation_service = KnowledgeBlockCandidateGenerationService()
    created = await generation_service.generate_for_task(
        db,
        task,
        user.id,
        knowledge_block_ids=payload.knowledge_block_ids,
        question_types=payload.question_types,
        option_count=payload.option_count,
        generation_mode=payload.generation_mode,
        difficulty=payload.difficulty,
        max_candidates=payload.max_candidates,
    )
    after_questions = await db.scalar(select(func.count()).select_from(Question).where(Question.tenant_id == user.tenant_id)) or 0
    if after_questions != before_questions:
        raise HTTPException(status_code=500, detail="知识块候选题生成不得写入正式题库")
    for row in created:
        ensure_candidate_hash(row)
        await QuestionDuplicateDetectionService().check(db, row)
    await db.flush()
    await db.refresh(task)
    return success(
        {
            "task": generation_task_to_out(task),
            "created": [await candidate_out_with_media(db, row) for row in created],
            **generation_service.last_stats,
        }
    )


@router.post("/question-generation-tasks/{task_id}/generate-image-candidates-from-assets")
async def generate_generation_task_image_candidates_from_assets(
    task_id: str,
    payload: ImageKnowledgeCandidateGenerationRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    add_audit_log(
        db,
        user,
        "start_image_knowledge_candidate_generation",
        "question_generation_task",
        task.id,
        after=payload.model_dump(),
    )
    before_questions = await db.scalar(select(func.count()).select_from(Question).where(Question.tenant_id == user.tenant_id)) or 0
    before_versions = await db.scalar(select(func.count()).select_from(QuestionVersion).where(QuestionVersion.tenant_id == user.tenant_id)) or 0
    before_paper_questions = await db.scalar(select(func.count()).select_from(PaperQuestion).where(PaperQuestion.tenant_id == user.tenant_id)) or 0
    result = await ImageKnowledgeCandidateGenerationService().generate_for_task(
        db,
        task,
        document_id=payload.document_id,
        knowledge_block_ids=payload.knowledge_block_ids,
        image_reference_ids=payload.image_reference_ids,
        option_count=payload.option_count,
        generation_mode=payload.generation_mode,
        difficulty=payload.difficulty,
        max_candidates=payload.max_candidates,
        created_by=user.id,
    )
    after_questions = await db.scalar(select(func.count()).select_from(Question).where(Question.tenant_id == user.tenant_id)) or 0
    after_versions = await db.scalar(select(func.count()).select_from(QuestionVersion).where(QuestionVersion.tenant_id == user.tenant_id)) or 0
    after_paper_questions = await db.scalar(select(func.count()).select_from(PaperQuestion).where(PaperQuestion.tenant_id == user.tenant_id)) or 0
    if (
        after_questions != before_questions
        or after_versions != before_versions
        or after_paper_questions != before_paper_questions
    ):
        raise HTTPException(status_code=500, detail="图片单选候选题生成不得写入正式题库或试卷题目")
    candidate_ids = result.get("candidateIds") or []
    if candidate_ids:
        rows = (
            await db.scalars(
                select(GeneratedQuestionCandidate).where(
                    GeneratedQuestionCandidate.id.in_(candidate_ids),
                    GeneratedQuestionCandidate.tenant_id == user.tenant_id,
                    GeneratedQuestionCandidate.generation_task_id == task.id,
                )
            )
        ).all()
        for row in rows:
            ensure_candidate_hash(row)
            await QuestionDuplicateDetectionService().check(db, row)
    await db.flush()
    await db.refresh(task)
    result["task"] = generation_task_to_out(task)
    return success(result)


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
    for row in rows:
        ensure_candidate_hash(row)
    return success(paginate([await candidate_out_with_media(db, row) for row in rows], total, page, page_size))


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
        generation_mode=data.generation_mode,
        required_selection_count=data.required_selection_count,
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
    candidate.content_hash = compute_candidate_content_hash(candidate)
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
    return success(await candidate_out_with_media(db, candidate))


@router.get("/question-generation-tasks/{task_id}/candidates/{candidate_id}")
async def get_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    ensure_candidate_hash(candidate)
    await QuestionDuplicateDetectionService().check(db, candidate)
    return success(await candidate_out_with_media(db, candidate))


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
    candidate = await CandidateReviewService().validate(db, task, candidate, user)
    await db.flush()
    await db.refresh(candidate)
    await db.refresh(task)
    return success(await candidate_out_with_media(db, candidate))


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
    before = candidate_out(candidate)
    image_service = ImageKnowledgeCandidateGenerationService()
    knowledge_block_service = KnowledgeBlockCandidateGenerationService()
    if image_service.is_image_candidate(candidate):
        result = await image_service.revalidate_candidate(db, task, candidate)
    elif knowledge_block_service.is_knowledge_block_candidate(candidate):
        result = await knowledge_block_service.revalidate_candidate(db, task, candidate)
    else:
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
    ensure_candidate_hash(candidate)
    if candidate.validation_status == "PASSED":
        candidate.validated_content_hash = candidate.content_hash
    await QuestionDuplicateDetectionService().check(db, candidate)
    return success(candidate_out(candidate))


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


# ===== 第四阶段：覆盖、审核和入库 =====
@router.get("/question-generation-tasks/{task_id}/coverage")
async def get_generation_task_coverage(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    task = await get_scoped_generation_task(db, user, task_id)
    result = await KnowledgePointCoverageService().summary(db, task)
    add_audit_log(db, user, "query_coverage", "question_generation_task", task.id, after=result)
    return success(result)


@router.get("/question-generation-tasks/{task_id}/coverage/knowledge-points")
async def list_generation_task_coverage_knowledge_points(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    coverage_status: str | None = None,
    document_id: str | None = None,
    page_id: str | None = None,
    category: str | None = None,
    inspection_object: str | None = None,
    keyword: str | None = None,
):
    task = await get_scoped_generation_task(db, user, task_id)
    rows = await KnowledgePointCoverageService().matrix(db, task)
    if coverage_status:
        rows = [row for row in rows if row["coverageStatus"] == coverage_status.upper()]
    if document_id:
        rows = [row for row in rows if row["knowledgePoint"]["document_id"] == document_id]
    if page_id:
        rows = [row for row in rows if row["knowledgePoint"]["page_id"] == page_id]
    if category:
        rows = [row for row in rows if row["knowledgePoint"]["category"] == category]
    if inspection_object:
        rows = [row for row in rows if row["knowledgePoint"]["inspection_object"] == inspection_object]
    if keyword:
        rows = [
            row
            for row in rows
            if keyword in (row["knowledgePoint"].get("knowledge_text") or "")
            or keyword in (row["knowledgePoint"].get("source_text") or "")
            or keyword in (row["knowledgePoint"].get("standard") or "")
        ]
    total = len(rows)
    start = (page - 1) * page_size
    return success(paginate(rows[start : start + page_size], total, page, page_size))


@router.post("/question-generation-tasks/{task_id}/coverage/generate-missing")
async def generate_missing_generation_task_candidates(
    task_id: str,
    payload: CoverageGenerateMissingRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    result = await KnowledgePointCoverageService().generate_missing(
        db,
        task,
        user.id,
        knowledge_point_ids=payload.knowledgePointIds or None,
        option_count=payload.optionCount,
        force=payload.force,
    )
    add_audit_log(db, user, "generate_missing_candidates", "question_generation_task", task.id, after=result)
    return success(result)


@router.patch("/question-generation-tasks/{task_id}/candidates/{candidate_id}")
async def edit_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    payload: CandidateEditRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.edit"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    fields = {key: value for key, value in payload.model_dump().items() if value is not None}
    if not fields:
        raise HTTPException(status_code=422, detail="没有可更新字段")
    candidate = await CandidateReviewService().edit(db, task, candidate, user, fields)
    await db.flush()
    return success(candidate_out(candidate))


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/approve")
async def approve_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    payload: CandidateApproveRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    candidate = await CandidateReviewService().approve(
        db,
        task,
        candidate,
        user,
        payload.comment,
        allow_possible_duplicate=payload.allowPossibleDuplicate,
    )
    await db.flush()
    return success(candidate_out(candidate))


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/reject")
async def reject_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    payload: CandidateRejectRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    candidate = await CandidateReviewService().reject(
        db,
        task,
        candidate,
        user,
        rejection_code=payload.rejectionCode,
        rejection_reason=payload.rejectionReason,
    )
    await db.flush()
    return success(candidate_out(candidate))


@router.delete("/question-generation-tasks/{task_id}/candidates/{candidate_id}")
async def delete_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    now = datetime.now(timezone.utc)
    result = await soft_delete_candidate_and_unreferenced_question(
        db,
        candidate,
        user_id=user.id,
        tenant_id=user.tenant_id,
        now=now,
    )
    await recalculate_generation_task_counts(db, task.id)
    add_audit_log(db, user, "delete_candidate", "generated_question_candidate", candidate.id)
    await db.flush()
    return success(result)


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/regenerate")
async def regenerate_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    payload: CandidateRegenerateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    created = await CandidateReviewService().regenerate(db, task, candidate, user, reason=payload.reason)
    await db.flush()
    return success({"created": [candidate_out(row) for row in created]})


@router.post("/question-generation-tasks/{task_id}/candidates/{candidate_id}/publish")
async def publish_generation_task_candidate(
    task_id: str,
    candidate_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.publish"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
    result = await CandidatePublishService().publish(db, task, candidate, user)
    await db.flush()
    return success(result)


@router.post("/question-generation-tasks/{task_id}/candidates/batch-approve")
async def batch_approve_generation_task_candidates(
    task_id: str,
    payload: BatchCandidateIdsRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)

    async def handle(candidate_id: str):
        candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
        approved = await CandidateReviewService().approve(
            db,
            task,
            candidate,
            user,
            payload.comment,
            allow_possible_duplicate=payload.allowPossibleDuplicate,
        )
        await db.flush()
        return candidate_out(approved)

    result = await batch_result(payload.candidateIds, handle)
    add_audit_log(db, user, "batch_approve", "question_generation_task", task.id, after=result)
    return success(result)


@router.post("/question-generation-tasks/{task_id}/candidates/batch-reject")
async def batch_reject_generation_task_candidates(
    task_id: str,
    payload: BatchRejectRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)

    async def handle(candidate_id: str):
        candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
        rejected = await CandidateReviewService().reject(
            db,
            task,
            candidate,
            user,
            rejection_code=payload.rejectionCode,
            rejection_reason=payload.rejectionReason,
        )
        await db.flush()
        return candidate_out(rejected)

    result = await batch_result(payload.candidateIds, handle)
    add_audit_log(db, user, "batch_reject", "question_generation_task", task.id, after=result)
    return success(result)


@router.post("/question-generation-tasks/{task_id}/candidates/batch-delete")
async def batch_delete_generation_task_candidates(
    task_id: str,
    payload: BatchCandidateIdsRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.review"))],
):
    task = await get_scoped_generation_task(db, user, task_id)
    now = datetime.now(timezone.utc)

    async def handle(candidate_id: str):
        candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
        result = await soft_delete_candidate_and_unreferenced_question(
            db,
            candidate,
            user_id=user.id,
            tenant_id=user.tenant_id,
            now=now,
        )
        await db.flush()
        return result

    result = await batch_result(payload.candidateIds, handle)
    await recalculate_generation_task_counts(db, task.id)
    add_audit_log(db, user, "batch_delete", "question_generation_task", task.id, after=result)
    return success(result)


@router.post("/question-generation-tasks/{task_id}/candidates/batch-publish")
async def batch_publish_generation_task_candidates(
    task_id: str,
    payload: BatchCandidateIdsRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.publish"))],
):
    task = await get_scoped_generation_task(db, user, task_id)

    async def handle(candidate_id: str):
        candidate = await get_scoped_generation_task_candidate(db, user, task, candidate_id)
        result = await CandidatePublishService().publish(db, task, candidate, user)
        await db.flush()
        return result

    result = await batch_result(payload.candidateIds, handle)
    add_audit_log(db, user, "batch_publish", "question_generation_task", task.id, after=result)
    return success(result)


@router.get("/questions/{question_id}/document-ai-source")
async def get_question_document_ai_source(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    question = await db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.tenant_id == user.tenant_id,
            Question.deleted_at.is_(None),
        )
    )
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, question.workshop_id)
    rows = (
        await db.scalars(
            select(QuestionDocumentAiSource).where(
                QuestionDocumentAiSource.question_id == question.id,
                QuestionDocumentAiSource.tenant_id == user.tenant_id,
            )
        )
    ).all()
    result = {
        "question": {"id": question.id, "source": question.source, "source_task_id": question.source_task_id},
        "sources": [
            {
                "id": row.id,
                "candidate_id": row.candidate_id,
                "generation_task_id": row.generation_task_id,
                "knowledge_point_id": row.knowledge_point_id,
                "document_id": row.document_id,
                "page_id": row.page_id,
                "region_id": row.region_id,
                "source_text_snapshot": row.source_text_snapshot,
                "source_locator_snapshot": json_loads(row.source_locator_snapshot, {}),
                "knowledge_point_snapshot": json_loads(row.knowledge_point_snapshot, {}),
                "candidate_snapshot": json_loads(row.candidate_snapshot, {}),
                "created_at": row.created_at,
            }
            for row in rows
        ],
    }
    add_audit_log(db, user, "view_document_ai_source", "question", question.id, after={"source_count": len(rows)})
    return success(result)


@router.get("/questions/{question_id}/source-traces")
async def get_question_source_traces(
    question_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    question = await db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.tenant_id == user.tenant_id,
            Question.deleted_at.is_(None),
        )
    )
    if question is None:
        raise HTTPException(status_code=404, detail="题目不存在")
    ensure_workshop_access(user, question.workshop_id)
    rows = (
        await db.scalars(
            select(QuestionSourceTrace)
            .where(QuestionSourceTrace.question_id == question.id, QuestionSourceTrace.tenant_id == user.tenant_id)
            .order_by(QuestionSourceTrace.created_at.asc())
        )
    ).all()
    traces = [
        {
            "id": row.id,
            "source_kind": row.source_kind,
            "candidate_id": row.candidate_id,
            "question_id": row.question_id,
            "question_version_id": row.question_version_id,
            "source_document_id": row.source_document_id,
            "source_page": row.source_page,
            "knowledge_block_id": row.knowledge_block_id,
            "visual_block_ids": json_loads(row.visual_block_ids_json, []),
            "source_text": row.source_text,
            "source_locator": json_loads(row.source_locator_json, {}),
            "evidence_snapshot": json_loads(row.evidence_snapshot_json, {}),
            "created_at": row.created_at,
        }
        for row in rows
    ]
    add_audit_log(db, user, "view_source_traces", "question", question.id, after={"trace_count": len(traces)})
    return success({"question_id": question.id, "traces": traces})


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
