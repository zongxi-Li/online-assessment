"""Image question generation endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.question import question_to_out
from app.core.deps import CurrentUser, ensure_workshop_access, require_admin_role
from app.database import get_db
from app.models.question import Question
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.image_question_service import (
    generate_image_single_choice_question,
    get_approved_image_asset,
)

router = APIRouter(
    prefix="/admin/image-questions",
    tags=["图片题"],
    dependencies=[Depends(require_admin_role)],
)
logger = logging.getLogger(__name__)


class ImageQuestionGenerateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_id: str = Field(..., min_length=1)
    difficulty: str = Field("medium", pattern="^(easy|medium|hard)$")
    score: float = Field(1.0, gt=0, le=100)
    instruction: str | None = Field(None, max_length=1000)
    language: str = Field("zh-CN", max_length=20)


class QuestionStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(None, max_length=500)


def _client_ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def _get_image_question(db: AsyncSession, user: CurrentUser, question_id: str) -> Question:
    question = await db.scalar(
        select(Question).where(
            Question.id == question_id,
            Question.tenant_id == user.tenant_id,
            Question.deleted_at.is_(None),
        )
    )
    if question is None or not question.source_image_asset_id:
        raise HTTPException(status_code=404, detail="图片题不存在")
    ensure_workshop_access(user, question.workshop_id)
    return question


@router.post("/generate")
async def generate_image_question(
    data: ImageQuestionGenerateRequest,
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    logger.warning(
        "LEGACY_DIRECT_QUESTION_GENERATION_DEPRECATED endpoint=/api/admin/image-questions/generate "
        "reason=direct_formal_question_write"
    )
    asset, document = await get_approved_image_asset(db, tenant_id=user.tenant_id, asset_id=data.asset_id)
    ensure_workshop_access(user, document.workshop_id)
    question, task = await generate_image_single_choice_question(
        db,
        user=user,
        asset=asset,
        document=document,
        difficulty=data.difficulty,
        score=data.score,
        instruction=data.instruction,
        language=data.language,
    )
    add_audit_log(
        db,
        user,
        "generate",
        "image_question",
        question.id,
        after={"source_image_asset_id": asset.id, "task_id": task.id},
        request_ip=_client_ip(request),
    )
    return success({"question": await question_to_out(db, question), "task_id": task.id})


@router.post("/{question_id}/publish")
async def publish_image_question(
    question_id: str,
    data: QuestionStatusRequest,
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    question = await _get_image_question(db, user, question_id)
    if question.status == "published":
        return success(await question_to_out(db, question))
    if question.status in {"disabled", "archived"}:
        raise HTTPException(status_code=409, detail="当前题目状态不能发布")
    before = {"status": question.status}
    question.status = "published"
    add_audit_log(
        db,
        user,
        "publish",
        "image_question",
        question.id,
        before=before,
        after={"status": question.status},
        reason=data.reason,
        request_ip=_client_ip(request),
    )
    await db.flush()
    return success(await question_to_out(db, question))


@router.post("/{question_id}/reject")
async def reject_image_question(
    question_id: str,
    data: QuestionStatusRequest,
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    question = await _get_image_question(db, user, question_id)
    before = {"status": question.status}
    question.status = "disabled"
    add_audit_log(
        db,
        user,
        "reject",
        "image_question",
        question.id,
        before=before,
        after={"status": question.status},
        reason=data.reason,
        request_ip=_client_ip(request),
    )
    await db.flush()
    return success(await question_to_out(db, question))
