"""PDF visual parsing V2 source document endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import CurrentUser, ensure_workshop_access, require_permission, require_roles
from app.database import get_db
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock, SourceDocument
from app.models.identity import User
from app.models.question import QuestionGenerationTask
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.schemas.common import paginate, success
from app.services.audit_service import add_audit_log
from app.services.document_parse_task_service import (
    DocumentParseTaskService,
    parse_task_out,
    run_visual_parse_v2_task_sync,
)
from app.services.image_knowledge_binding_service import ImageKnowledgeBindingService, json_dumps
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
IMAGE_BINDING_REVIEW_STATUSES = {"PENDING_REVIEW", "CONFIRMED", "REJECTED"}
IMAGE_BINDING_RELATION_TYPES = {"INSPECTION_OBJECT_IMAGE", "VISUAL_STANDARD_REFERENCE", "CONTEXT_IMAGE"}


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


class RunImageKnowledgeBindingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False
    mode: str | None = "VISUAL_MODEL_ANNOTATED_PAGE"


class ManualImageReferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    image_asset_id: str
    image_occurrence_id: str
    relation_type: str = "INSPECTION_OBJECT_IMAGE"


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


async def _get_image_reference(
    db: AsyncSession,
    user: User,
    document_id: str,
    reference_id: str,
) -> SourceDocumentImageReference:
    reference = await db.scalar(
        select(SourceDocumentImageReference).where(
            SourceDocumentImageReference.id == reference_id,
            SourceDocumentImageReference.tenant_id == user.tenant_id,
            SourceDocumentImageReference.source_document_id == document_id,
        )
    )
    if reference is None:
        raise HTTPException(status_code=404, detail="图片知识块绑定不存在")
    return reference


async def _image_reference_payload(db: AsyncSession, reference: SourceDocumentImageReference) -> dict:
    row = (
        await db.execute(
            select(SourceDocumentImageReference, SourceDocumentImageAsset, SourceDocumentImageOccurrence, DocumentKnowledgeBlock)
            .join(SourceDocumentImageAsset, SourceDocumentImageAsset.id == SourceDocumentImageReference.image_asset_id)
            .join(SourceDocumentImageOccurrence, SourceDocumentImageOccurrence.id == SourceDocumentImageReference.image_occurrence_id)
            .join(DocumentKnowledgeBlock, DocumentKnowledgeBlock.id == SourceDocumentImageReference.knowledge_block_id)
            .where(SourceDocumentImageReference.id == reference.id)
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=404, detail="图片知识块绑定不存在")
    return await ImageKnowledgeBindingService().reference_out(*row)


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
    active_parse_task = await service.get_active_parse_task(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
    )
    if active_parse_task is not None:
        response_payload = parse_task_out(active_parse_task)
        response_payload["reused_active_task"] = True
        response_payload["reusedActiveTask"] = True
        return success(response_payload)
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
    executor = settings.PDF_VISUAL_PARSE_EXECUTOR.strip().lower()
    task_metadata = {
        "parse_executor": executor,
        "layout_worker_mode": settings.LAYOUT_WORKER_MODE,
    }
    if executor == "celery":
        from app.worker.celery_app import parse_visual_document_v2_task

        task_metadata.update({"layout_queue": settings.CELERY_LAYOUT_QUEUE})
        current_metadata = {**(parse_task_out(parse_task)["metadata"] or {}), **task_metadata}
        queued_message = "解析任务准备提交至 layout-worker 队列"
        parse_task.message = queued_message
        parse_task.metadata_json = json_dumps(current_metadata)
        response_payload = parse_task_out(parse_task)
        add_audit_log(db, user, "parse_v2_task_create", "source_document", document.id, after=response_payload)
        await db.commit()
        celery_result = parse_visual_document_v2_task.apply_async(
            args=[parse_task.id],
            kwargs={
                "enable_visual": payload.enable_visual,
                "force_reparse": payload.force_reparse,
            },
            queue=settings.CELERY_LAYOUT_QUEUE,
        )
        current_metadata["celery_task_id"] = celery_result.id
        submitted_message = "解析任务已提交至 layout-worker 队列"
        parse_task.message = submitted_message
        parse_task.metadata_json = json_dumps(current_metadata)
        response_payload = {**response_payload, "message": submitted_message, "metadata": current_metadata}
        await db.commit()
    elif executor == "background":
        background_tasks.add_task(
            run_visual_parse_v2_task_sync,
            parse_task.id,
            enable_visual=payload.enable_visual,
            force_reparse=payload.force_reparse,
        )
        parse_task.message = "解析任务已提交至 Web 后台任务"
        parse_task.metadata_json = json_dumps({**(parse_task_out(parse_task)["metadata"] or {}), **task_metadata})
        add_audit_log(db, user, "parse_v2_task_create", "source_document", document.id, after=parse_task_out(parse_task))
        response_payload = parse_task_out(parse_task)
        await db.commit()
    else:
        raise HTTPException(status_code=500, detail="PDF_VISUAL_PARSE_EXECUTOR 配置非法")
    return success(response_payload)


@router.get("/admin/documents/layout-worker/health")
async def get_layout_worker_health(
    user: CurrentUser,
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    executor = settings.PDF_VISUAL_PARSE_EXECUTOR.strip().lower()
    queue = settings.CELERY_LAYOUT_QUEUE
    worker_name = "layout-worker"
    mode = settings.LAYOUT_WORKER_MODE
    response = {
        "status": "healthy" if executor == "background" else "degraded",
        "mode": mode,
        "worker": "web-background" if executor == "background" else worker_name,
        "executor": executor,
        "queue": queue,
        "concurrency": settings.LAYOUT_WORKER_CONCURRENCY,
        "tenant_id": user.tenant_id,
        "celery": {
            "reachable_workers": [],
            "queue_bound_workers": [],
        },
    }
    if executor != "celery":
        return success(response)

    try:
        from app.worker.celery_app import celery_app

        inspector = celery_app.control.inspect(timeout=1.0)
        active_queues = inspector.active_queues() or {}
        reachable_workers = sorted(active_queues.keys())
        queue_bound_workers = sorted(
            worker
            for worker, queues in active_queues.items()
            if any(item.get("name") == queue for item in queues)
        )
        response["celery"] = {
            "reachable_workers": reachable_workers,
            "queue_bound_workers": queue_bound_workers,
        }
        response["status"] = "healthy" if queue_bound_workers else "degraded"
    except Exception as exc:  # noqa: BLE001 - health endpoint must report diagnostics
        response["celery"]["error"] = str(exc)[:300]
    return success(response)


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


@router.post("/source-documents/parse-tasks/{task_id}/cancel")
async def cancel_source_document_parse_task(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    service = DocumentParseTaskService()
    parse_task = await service.get_parse_task_for_user(
        db,
        task_id=task_id,
        tenant_id=user.tenant_id,
    )
    document, task = await _get_source_document(db, user, parse_task.document_id)
    if document.id != parse_task.document_id:
        raise HTTPException(status_code=404, detail="解析任务不存在")
    await service.cancel_parse_task(
        db,
        parse_task,
        document=document,
        generation_task=task,
        user_id=user.id,
    )
    await db.refresh(parse_task)
    payload = parse_task_out(parse_task)
    add_audit_log(db, user, "parse_v2_task_cancel", "document_parse_task", parse_task.id, after=payload)
    await db.commit()
    return success(payload)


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


@router.post("/source-documents/{document_id}/image-knowledge-bindings/run")
async def run_source_document_image_knowledge_binding(
    document_id: str,
    payload: RunImageKnowledgeBindingRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, task = await _get_source_document(db, user, document_id)
    result = await ImageKnowledgeBindingService().bind_for_document(
        db,
        document,
        task,
        force=payload.force,
        mode=payload.mode,
    )
    add_audit_log(db, user, "bind_images_to_knowledge_blocks", "source_document", document.id, after=result)
    return success(result)


@router.get("/source-documents/{document_id}/image-knowledge-bindings")
async def list_source_document_image_knowledge_bindings(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page_number: int | None = Query(None, ge=1),
    review_status: str | None = None,
    knowledge_block_id: str | None = None,
    image_asset_id: str | None = None,
):
    document, _ = await _get_source_document(db, user, document_id)
    normalized_status = review_status.upper() if review_status else None
    if normalized_status and normalized_status not in IMAGE_BINDING_REVIEW_STATUSES:
        raise HTTPException(status_code=422, detail="图片知识块绑定状态非法")
    items = await ImageKnowledgeBindingService().list_references(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
        page_number=page_number,
        review_status=normalized_status,
        knowledge_block_id=knowledge_block_id,
        image_asset_id=image_asset_id,
    )
    return success({"items": items, "total": len(items)})


@router.post("/source-documents/{document_id}/image-knowledge-bindings/{reference_id}/confirm")
async def confirm_source_document_image_knowledge_binding(
    document_id: str,
    reference_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, _ = await _get_source_document(db, user, document_id)
    reference = await _get_image_reference(db, user, document.id, reference_id)
    reference.review_status = "CONFIRMED"
    await db.flush()
    payload = await _image_reference_payload(db, reference)
    add_audit_log(db, user, "confirm_image_knowledge_binding", "source_document_image_reference", reference.id, after=payload)
    return success(payload)


@router.post("/source-documents/{document_id}/image-knowledge-bindings/{reference_id}/reject")
async def reject_source_document_image_knowledge_binding(
    document_id: str,
    reference_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, _ = await _get_source_document(db, user, document_id)
    reference = await _get_image_reference(db, user, document.id, reference_id)
    reference.review_status = "REJECTED"
    await db.flush()
    payload = await _image_reference_payload(db, reference)
    add_audit_log(db, user, "reject_image_knowledge_binding", "source_document_image_reference", reference.id, after=payload)
    return success(payload)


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
        image_reference_exists = (
            select(SourceDocumentImageReference.id)
            .where(
                SourceDocumentImageReference.tenant_id == user.tenant_id,
                SourceDocumentImageReference.source_document_id == document.id,
                SourceDocumentImageReference.knowledge_block_id == DocumentKnowledgeBlock.id,
                SourceDocumentImageReference.review_status != "REJECTED",
            )
            .exists()
        )
        query = query.where(image_reference_exists if has_image else ~image_reference_exists)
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
    related_images = await ImageKnowledgeBindingService().related_images_by_knowledge_block(
        db,
        tenant_id=user.tenant_id,
        document_id=document.id,
        knowledge_block_ids=[row.id for row in rows],
    )
    return success(paginate([await knowledge_block_out(row, related_images.get(row.id, [])) for row in rows], total, page, page_size))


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


@router.post("/source-documents/{document_id}/knowledge-blocks/{knowledge_block_id}/image-references")
async def create_knowledge_block_image_reference(
    document_id: str,
    knowledge_block_id: str,
    payload: ManualImageReferenceRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document, task = await _get_source_document(db, user, document_id)
    relation_type = payload.relation_type.upper()
    if relation_type not in IMAGE_BINDING_RELATION_TYPES:
        raise HTTPException(status_code=422, detail="图片知识块关系类型非法")
    block = await db.scalar(
        select(DocumentKnowledgeBlock).where(
            DocumentKnowledgeBlock.id == knowledge_block_id,
            DocumentKnowledgeBlock.tenant_id == user.tenant_id,
            DocumentKnowledgeBlock.document_id == document.id,
        )
    )
    if block is None:
        raise HTTPException(status_code=404, detail="知识块不存在")
    asset = await db.scalar(
        select(SourceDocumentImageAsset).where(
            SourceDocumentImageAsset.id == payload.image_asset_id,
            SourceDocumentImageAsset.tenant_id == user.tenant_id,
            SourceDocumentImageAsset.source_document_id == document.id,
            SourceDocumentImageAsset.generation_task_id == task.id,
        )
    )
    occurrence = await db.scalar(
        select(SourceDocumentImageOccurrence).where(
            SourceDocumentImageOccurrence.id == payload.image_occurrence_id,
            SourceDocumentImageOccurrence.tenant_id == user.tenant_id,
            SourceDocumentImageOccurrence.source_document_id == document.id,
            SourceDocumentImageOccurrence.generation_task_id == task.id,
            SourceDocumentImageOccurrence.image_asset_id == payload.image_asset_id,
        )
    )
    if asset is None or occurrence is None:
        raise HTTPException(status_code=404, detail="图片资产或图片位置不存在")
    existing = await db.scalar(
        select(SourceDocumentImageReference).where(
            SourceDocumentImageReference.tenant_id == user.tenant_id,
            SourceDocumentImageReference.knowledge_block_id == block.id,
            SourceDocumentImageReference.image_asset_id == asset.id,
            SourceDocumentImageReference.image_occurrence_id == occurrence.id,
        )
    )
    if existing is not None:
        existing.relation_type = relation_type
        existing.binding_method = "MANUAL"
        existing.review_status = "CONFIRMED"
        existing.confidence = 1.0
        existing.reason = "manual binding"
        existing.metadata_json = json_dumps({"source": "manual"})
        reference = existing
    else:
        reference = SourceDocumentImageReference(
            tenant_id=user.tenant_id,
            source_document_id=document.id,
            generation_task_id=task.id,
            image_asset_id=asset.id,
            image_occurrence_id=occurrence.id,
            knowledge_block_id=block.id,
            relation_type=relation_type,
            confidence=1.0,
            binding_method="MANUAL",
            review_status="CONFIRMED",
            reason="manual binding",
            metadata_json=json_dumps({"source": "manual"}),
        )
        db.add(reference)
    await db.flush()
    payload_out = await _image_reference_payload(db, reference)
    add_audit_log(db, user, "manual_image_knowledge_binding", "source_document_image_reference", reference.id, after=payload_out)
    return success(payload_out)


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
