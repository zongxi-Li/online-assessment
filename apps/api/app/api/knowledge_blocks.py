"""Review endpoints for visual parsing V2 knowledge blocks."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_permission, require_roles
from app.database import get_db
from app.models.document_knowledge import DocumentKnowledgeBlock, SourceDocument
from app.models.identity import User
from app.models.question import QuestionGenerationTask
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.knowledge_block_point_sync_service import KnowledgeBlockPointSyncService
from app.services.pdf_visual_parse_v2_service import knowledge_block_out

router = APIRouter(prefix="/knowledge-blocks", tags=["PDF 视觉解析 V2 知识块"])

KNOWLEDGE_BLOCK_STATUSES = {"DRAFT", "PENDING_REVIEW", "CONFIRMED", "DISABLED", "FAILED"}


class KnowledgeBlockUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    knowledge_type: str | None = None
    inspection_object: str | None = None
    inspection_action: str | None = None
    standard: str | None = None
    defect_type: str | None = None
    acceptance_criteria: str | None = None
    risk_level: str | None = None
    visual_description: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return value
        normalized = value.upper()
        if normalized not in KNOWLEDGE_BLOCK_STATUSES:
            raise ValueError("知识块状态非法")
        return normalized

    @field_validator("knowledge_type")
    @classmethod
    def normalize_type(cls, value: str | None) -> str | None:
        return value.upper() if value else value


async def _get_knowledge_block(
    db: AsyncSession,
    user: User,
    block_id: str,
) -> tuple[DocumentKnowledgeBlock, SourceDocument]:
    block = await db.scalar(
        select(DocumentKnowledgeBlock).where(
            DocumentKnowledgeBlock.id == block_id,
            DocumentKnowledgeBlock.tenant_id == user.tenant_id,
        )
    )
    if block is None:
        raise HTTPException(status_code=404, detail="知识块不存在")
    document = await db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == block.document_id,
            SourceDocument.tenant_id == user.tenant_id,
            SourceDocument.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    task = await db.scalar(
        select(QuestionGenerationTask).where(
            QuestionGenerationTask.id == document.generation_task_id,
            QuestionGenerationTask.tenant_id == user.tenant_id,
            QuestionGenerationTask.deleted_at.is_(None),
        )
    )
    if task is None:
        raise HTTPException(status_code=404, detail="出题任务不存在")
    ensure_workshop_access(user, task.workshop_id)
    return block, document


@router.patch("/{block_id}")
async def update_knowledge_block(
    block_id: str,
    payload: KnowledgeBlockUpdateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    block, document = await _get_knowledge_block(db, user, block_id)
    before = await knowledge_block_out(block)
    fields = {key: value for key, value in payload.model_dump().items() if value is not None}
    if not fields:
        raise HTTPException(status_code=422, detail="没有可更新字段")
    for field, value in fields.items():
        setattr(block, field, value)
    block.updated_by = user.id
    await db.flush()
    if block.status == "CONFIRMED":
        await KnowledgeBlockPointSyncService().sync_confirmed_block(db, block=block, document=document, user_id=user.id)
    elif block.status == "DISABLED":
        await KnowledgeBlockPointSyncService().disable_block_point(db, block=block, user_id=user.id)
    await db.refresh(block)
    after = await knowledge_block_out(block)
    add_audit_log(db, user, "update", "document_knowledge_block", block.id, before=before, after=after)
    return success(after)
