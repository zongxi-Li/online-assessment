"""PDF visual parsing V2 source document endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_permission, require_roles
from app.database import get_db
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock, SourceDocument
from app.models.identity import User
from app.models.question import QuestionGenerationTask
from app.schemas.common import paginate, success
from app.services.audit_service import add_audit_log
from app.services.document_parse_task_service import (
    DocumentParseTaskService,
    parse_task_out,
    run_visual_parse_v2_task_sync,
)
from app.services.knowledge_block_cleaning_service import KnowledgeBlockCleaningService
from app.services.knowledge_block_point_sync_service import KnowledgeBlockPointSyncService
from app.services.pdf_embedded_image_extraction_service import PdfEmbeddedImageExtractionService
from app.services.pdf_visual_parse_v2_service import (
    knowledge_block_out,
    page_preview_out,
    visual_block_out,
)

router = APIRouter(tags=["PDF 视觉解析 V2"])

VISUAL_BLOCK_TYPES = {"TITLE", "PARAGRAPH", "TABLE", "IMAGE", "STANDARD", "WARNING", "FOOTER", "HEADER", "NOISE", "UNKNOWN"}
KNOWLEDGE_TYPES = {
    "INSPECTION_STANDARD",
    "DEFECT_DEFINITION",
    "OPERATION_REQUIREMENT",
    "VISUAL_REFERENCE",
    "PROCESS_STEP",
    "WARNING",
    "NOISE",
    "UNKNOWN",
}
KNOWLEDGE_BLOCK_STATUSES = {"DRAFT", "PENDING_REVIEW", "CONFIRMED", "DISABLED", "FAILED"}
QUALITY_STATUSES = {"PASS", "WARNING", "FAILED"}


class ParseV2Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: str = "auto"
    enable_visual: bool = True
    force_reparse: bool = False


class BatchConfirmKnowledgeBlocksRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    block_ids: list[str] = Field(min_length=1)


class CleanKnowledgeBlocksRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = True


class ExtractImageAssetsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False


async def _get_source_document(db: AsyncSession, user: User, document_id: str) -> tuple[SourceDocument, QuestionGenerationTask]:
    document = await db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == document_id,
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
    return document, task


@router.post("/source-documents/{document_id}/parse-v2")
async def parse_source_document_v2(
    document_id: str,
    payload: ParseV2Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, task = await _get_source_document(db, user, document_id)
    service = DocumentParseTaskService()
    parse_task = await service.create_parse_task(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
        user_id=user.id,
        metadata={
            "generation_task_id": task.id,
            "mode": payload.mode,
            "enable_visual": payload.enable_visual,
            "force_reparse": payload.force_reparse,
        },
    )
    add_audit_log(db, user, "parse_v2_task_create", "source_document", document.id, after=parse_task_out(parse_task))
    await db.commit()
    background_tasks.add_task(
        run_visual_parse_v2_task_sync,
        parse_task.id,
        enable_visual=payload.enable_visual,
        force_reparse=payload.force_reparse,
    )
    return success(parse_task_out(parse_task))


@router.get("/source-documents/parse-tasks/{task_id}")
async def get_source_document_parse_task(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    parse_task = await DocumentParseTaskService().get_parse_task_for_user(
        db,
        task_id=task_id,
        tenant_id=user.tenant_id,
    )
    document, _ = await _get_source_document(db, user, parse_task.document_id)
    if document.id != parse_task.document_id:
        raise HTTPException(status_code=404, detail="解析任务不存在")
    return success(parse_task_out(parse_task))


@router.post("/source-documents/{document_id}/image-assets/extract")
async def extract_source_document_image_assets(
    document_id: str,
    payload: ExtractImageAssetsRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, task = await _get_source_document(db, user, document_id)
    result = await PdfEmbeddedImageExtractionService().extract_for_document(
        db,
        document,
        task,
        force=payload.force,
    )
    add_audit_log(db, user, "extract_embedded_images", "source_document", document.id, after=result)
    return success(result)


@router.get("/source-documents/{document_id}/image-assets")
async def list_source_document_image_assets(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page_number: int | None = Query(None, ge=1),
):
    document, _ = await _get_source_document(db, user, document_id)
    items = await PdfEmbeddedImageExtractionService().list_assets(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
        page_number=page_number,
    )
    return success({"items": items, "total": len(items)})


@router.get("/source-documents/{document_id}/visual-blocks")
async def list_source_document_visual_blocks(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    page_number: int | None = Query(None, ge=1),
    block_type: str | None = None,
    status: str | None = None,
):
    document, _ = await _get_source_document(db, user, document_id)
    query = select(DocumentVisualBlock).where(
        DocumentVisualBlock.document_id == document.id,
        DocumentVisualBlock.tenant_id == user.tenant_id,
    )
    if page_number:
        query = query.where(DocumentVisualBlock.page_number == page_number)
    if block_type:
        normalized = block_type.upper()
        if normalized not in VISUAL_BLOCK_TYPES:
            raise HTTPException(status_code=422, detail="视觉块类型非法")
        query = query.where(DocumentVisualBlock.block_type == normalized)
    if status:
        query = query.where(DocumentVisualBlock.status == status.upper())
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.scalars(
            query.order_by(DocumentVisualBlock.page_number.asc(), DocumentVisualBlock.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    pages = (
        await db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id, DocumentPage.tenant_id == user.tenant_id)
            .order_by(DocumentPage.page_number.asc())
        )
    ).all()
    return success(
        {
            "pages": [await page_preview_out(item) for item in pages],
            "blocks": paginate([await visual_block_out(row) for row in rows], total, page, page_size),
        }
    )


@router.get("/source-documents/{document_id}/knowledge-blocks")
async def list_source_document_knowledge_blocks(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    page_number: int | None = Query(None, ge=1),
    knowledge_type: str | None = None,
    status: str | None = None,
    confidence_min: float | None = Query(None, ge=0, le=1),
    has_image: bool | None = None,
    quality_status: str | None = None,
    has_warning: bool | None = None,
    missing_standard: bool | None = None,
):
    document, _ = await _get_source_document(db, user, document_id)
    query = select(DocumentKnowledgeBlock).where(
        DocumentKnowledgeBlock.document_id == document.id,
        DocumentKnowledgeBlock.tenant_id == user.tenant_id,
    )
    if page_number:
        query = query.where(DocumentKnowledgeBlock.page_number == page_number)
    if knowledge_type:
        normalized = knowledge_type.upper()
        if normalized not in KNOWLEDGE_TYPES:
            raise HTTPException(status_code=422, detail="知识块类型非法")
        query = query.where(DocumentKnowledgeBlock.knowledge_type == normalized)
    if status:
        normalized_status = status.upper()
        if normalized_status not in KNOWLEDGE_BLOCK_STATUSES:
            raise HTTPException(status_code=422, detail="知识块状态非法")
        query = query.where(DocumentKnowledgeBlock.status == normalized_status)
    if confidence_min is not None:
        query = query.where(DocumentKnowledgeBlock.confidence >= confidence_min)
    if has_image is not None:
        query = query.where(DocumentKnowledgeBlock.related_image_asset_id.is_not(None) if has_image else DocumentKnowledgeBlock.related_image_asset_id.is_(None))
    if quality_status:
        normalized_quality = quality_status.upper()
        if normalized_quality not in QUALITY_STATUSES:
            raise HTTPException(status_code=422, detail="知识块质量状态非法")
        query = query.where(DocumentKnowledgeBlock.quality_status == normalized_quality)
    if has_warning is not None:
        query = query.where(
            DocumentKnowledgeBlock.quality_issues_json != "[]"
            if has_warning
            else DocumentKnowledgeBlock.quality_issues_json == "[]"
        )
    if missing_standard is not None:
        missing_standard_clause = or_(DocumentKnowledgeBlock.standard.is_(None), DocumentKnowledgeBlock.standard == "")
        query = query.where(missing_standard_clause if missing_standard else ~missing_standard_clause)
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.scalars(
            query.order_by(DocumentKnowledgeBlock.page_number.asc(), DocumentKnowledgeBlock.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return success(paginate([await knowledge_block_out(row) for row in rows], total, page, page_size))


@router.post("/source-documents/{document_id}/knowledge-blocks/clean")
async def clean_source_document_knowledge_blocks(
    document_id: str,
    payload: CleanKnowledgeBlocksRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, _ = await _get_source_document(db, user, document_id)
    result = await KnowledgeBlockCleaningService().clean_document(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
        user_id=user.id,
    )
    add_audit_log(db, user, "clean", "document_knowledge_block", document.id, after=result)
    return success(result)


@router.post("/source-documents/{document_id}/knowledge-blocks/batch-confirm")
async def batch_confirm_source_document_knowledge_blocks(
    document_id: str,
    payload: BatchConfirmKnowledgeBlocksRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, _ = await _get_source_document(db, user, document_id)
    rows = (
        await db.scalars(
            select(DocumentKnowledgeBlock).where(
                DocumentKnowledgeBlock.id.in_(payload.block_ids),
                DocumentKnowledgeBlock.document_id == document.id,
                DocumentKnowledgeBlock.tenant_id == user.tenant_id,
            )
        )
    ).all()
    if len(rows) != len(set(payload.block_ids)):
        raise HTTPException(status_code=404, detail="部分知识块不存在")
    for row in rows:
        row.status = "CONFIRMED"
        row.updated_by = user.id
    await db.flush()
    sync_service = KnowledgeBlockPointSyncService()
    for row in rows:
        await sync_service.sync_confirmed_block(db, block=row, document=document, user_id=user.id)
    rows = (
        await db.scalars(
            select(DocumentKnowledgeBlock).where(
                DocumentKnowledgeBlock.id.in_(payload.block_ids),
                DocumentKnowledgeBlock.document_id == document.id,
                DocumentKnowledgeBlock.tenant_id == user.tenant_id,
            )
        )
    ).all()
    items = [await knowledge_block_out(row) for row in rows]
    add_audit_log(db, user, "batch_confirm", "document_knowledge_block", document.id, after={"block_ids": payload.block_ids})
    return success({"confirmed": len(rows), "items": items})


@router.post("/source-documents/{document_id}/knowledge-blocks/batch-disable")
async def batch_disable_source_document_knowledge_blocks(
    document_id: str,
    payload: BatchConfirmKnowledgeBlocksRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, _ = await _get_source_document(db, user, document_id)
    rows = (
        await db.scalars(
            select(DocumentKnowledgeBlock).where(
                DocumentKnowledgeBlock.id.in_(payload.block_ids),
                DocumentKnowledgeBlock.document_id == document.id,
                DocumentKnowledgeBlock.tenant_id == user.tenant_id,
            )
        )
    ).all()
    if len(rows) != len(set(payload.block_ids)):
        raise HTTPException(status_code=404, detail="部分知识块不存在")
    for row in rows:
        row.status = "DISABLED"
        row.updated_by = user.id
    await db.flush()
    sync_service = KnowledgeBlockPointSyncService()
    for row in rows:
        await sync_service.disable_block_point(db, block=row, user_id=user.id)
    rows = (
        await db.scalars(
            select(DocumentKnowledgeBlock).where(
                DocumentKnowledgeBlock.id.in_(payload.block_ids),
                DocumentKnowledgeBlock.document_id == document.id,
                DocumentKnowledgeBlock.tenant_id == user.tenant_id,
            )
        )
    ).all()
    items = [await knowledge_block_out(row) for row in rows]
    add_audit_log(db, user, "batch_disable", "document_knowledge_block", document.id, after={"block_ids": payload.block_ids})
    return success({"disabled": len(rows), "items": items})
