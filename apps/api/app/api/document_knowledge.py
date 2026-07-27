"""Question generation task document parsing and knowledge point endpoints."""

import hashlib
import json
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_permission, require_roles
from app.database import get_db
from app.models.content import Document
from app.models.document_knowledge import DocumentKnowledgePoint, DocumentPage, DocumentRegion, SourceDocument
from app.models.identity import User
from app.models.question import QuestionGenerationTask
from app.schemas.common import paginate, success
from app.services.audit_service import add_audit_log
from app.services.document_knowledge_service import (
    KNOWLEDGE_POINT_STATUSES,
    create_source_document,
    extract_knowledge_points,
    knowledge_point_out,
    page_out,
    parse_source_document,
    source_document_out,
)
from app.services.document_parse_task_service import DocumentParseTaskService, parse_task_out
from app.services.excel_knowledge_block_import_service import ExcelKnowledgeBlockImportService
from app.services.storage_service import get_object

router = APIRouter(prefix="/question-generation-tasks", tags=["文档解析与原子考点"])


class KnowledgePointUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = None
    inspection_object: str | None = None
    inspection_action: str | None = None
    standard: str | None = None
    knowledge_text: str | None = None
    status: str | None = None

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.upper()
        if normalized not in KNOWLEDGE_POINT_STATUSES:
            raise ValueError("考点状态非法")
        return normalized


class KnowledgePointDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str | None = None
    inspection_object: str | None = None
    inspection_action: str | None = None
    standard: str | None = None
    knowledge_text: str
    source_text: str | None = None


class KnowledgePointSplitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    points: list[KnowledgePointDraft] = Field(min_length=1)


class KnowledgePointMergeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    point_ids: list[str] = Field(min_length=2)
    category: str | None = None
    inspection_object: str | None = None
    inspection_action: str | None = None
    standard: str | None = None
    knowledge_text: str


class AttachExistingDocumentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str


async def _get_task(db: AsyncSession, user: User, task_id: str) -> QuestionGenerationTask:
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


async def _get_document(db: AsyncSession, user: User, task: QuestionGenerationTask, document_id: str) -> SourceDocument:
    document = await db.scalar(
        select(SourceDocument).where(
            SourceDocument.id == document_id,
            SourceDocument.generation_task_id == task.id,
            SourceDocument.tenant_id == user.tenant_id,
            SourceDocument.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    return document


async def _get_page(db: AsyncSession, document: SourceDocument, page_id: str) -> DocumentPage:
    page = await db.scalar(
        select(DocumentPage).where(
            DocumentPage.id == page_id,
            DocumentPage.document_id == document.id,
            DocumentPage.tenant_id == document.tenant_id,
        )
    )
    if page is None:
        raise HTTPException(status_code=404, detail="页面不存在")
    return page


async def _get_point(
    db: AsyncSession, user: User, task: QuestionGenerationTask, point_id: str
) -> DocumentKnowledgePoint:
    point = await db.scalar(
        select(DocumentKnowledgePoint).where(
            DocumentKnowledgePoint.id == point_id,
            DocumentKnowledgePoint.generation_task_id == task.id,
            DocumentKnowledgePoint.tenant_id == user.tenant_id,
            DocumentKnowledgePoint.deleted_at.is_(None),
        )
    )
    if point is None:
        raise HTTPException(status_code=404, detail="考点不存在")
    return point


@router.post("/{task_id}/documents")
async def upload_task_document(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    file: UploadFile = File(...),
):
    task = await _get_task(db, user, task_id)
    content = await file.read()
    await file.close()
    document = await create_source_document(
        db,
        task=task,
        user_id=user.id,
        filename=file.filename,
        content_type=file.content_type,
        content=content,
    )
    payload = await source_document_out(document)
    add_audit_log(db, user, "upload", "source_document", document.id, after=payload)
    return success(payload)


@router.post("/{task_id}/documents/attach-existing")
async def attach_existing_training_document(
    task_id: str,
    data: AttachExistingDocumentRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await db.scalar(
        select(Document).where(
            Document.id == data.document_id,
            Document.tenant_id == user.tenant_id,
            Document.deleted_at.is_(None),
            Document.enabled.is_(True),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="培训资料不存在")
    ensure_workshop_access(user, document.workshop_id)
    if task.workshop_id and document.workshop_id and task.workshop_id != document.workshop_id:
        raise HTTPException(status_code=422, detail="培训资料所属车间与当前出题任务不一致")

    checksum = document.file_hash
    if not checksum:
        content = await get_object(document.storage_key)
        checksum = hashlib.sha256(content).hexdigest()
    duplicate = await db.scalar(
        select(SourceDocument).where(
            SourceDocument.tenant_id == task.tenant_id,
            SourceDocument.generation_task_id == task.id,
            SourceDocument.checksum == checksum,
            SourceDocument.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="该任务已关联内容相同的资料")

    source = SourceDocument(
        tenant_id=task.tenant_id,
        generation_task_id=task.id,
        original_filename=document.original_filename,
        storage_key=document.storage_key,
        mime_type="application/pdf" if document.file_type == "pdf" else None,
        file_size=document.file_size,
        checksum=checksum,
        document_type=document.file_type.upper(),
        status="UPLOADED",
        created_by=user.id,
        metadata_json=json.dumps(
            {
                "attachedFromTrainingDocumentId": document.id,
                "trainingDocumentTitle": document.title,
                "reuseStorageObject": True,
            },
            ensure_ascii=False,
        ),
    )
    db.add(source)
    if task.status == "PENDING":
        task.stage = "uploaded"
    await db.flush()
    payload = await source_document_out(source)
    add_audit_log(
        db,
        user,
        "attach_existing_training_document",
        "source_document",
        source.id,
        after={"source": payload, "training_document_id": document.id},
    )
    return success(payload)


@router.get("/{task_id}/documents")
async def list_task_documents(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    rows = (
        await db.scalars(
            select(SourceDocument)
            .where(
                SourceDocument.generation_task_id == task.id,
                SourceDocument.tenant_id == user.tenant_id,
                SourceDocument.deleted_at.is_(None),
            )
            .order_by(SourceDocument.created_at.desc())
        )
    ).all()
    parse_task_service = DocumentParseTaskService()
    payload = []
    for row in rows:
        item = await source_document_out(row)
        active_parse_task = await parse_task_service.get_active_parse_task(
            db,
            tenant_id=user.tenant_id,
            document_id=row.id,
        )
        if active_parse_task is not None:
            active_payload = parse_task_out(active_parse_task)
            item["active_parse_task"] = active_payload
            item["activeParseTask"] = active_payload
        payload.append(item)
    return success(payload)


@router.get("/{task_id}/documents/{document_id}")
async def get_task_document(
    task_id: str,
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await _get_document(db, user, task, document_id)
    return success(await source_document_out(document))


@router.post("/{task_id}/documents/{document_id}/parse")
async def parse_task_document(
    task_id: str,
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await _get_document(db, user, task, document_id)
    await parse_source_document(db, task=task, document=document)
    payload = await source_document_out(document)
    add_audit_log(
        db,
        user,
        "parse",
        "source_document",
        document.id,
        after={"status": document.status, "page_count": document.page_count, "error": document.error_message},
    )
    return success({"task_status": task.status, "document": payload})


@router.post("/{task_id}/documents/{document_id}/import-excel-blocks")
async def import_excel_knowledge_blocks(
    task_id: str,
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await _get_document(db, user, task, document_id)
    if document.document_type != "EXCEL":
        raise HTTPException(status_code=400, detail="仅支持 EXCEL 类型资料调用此端点")
    service = ExcelKnowledgeBlockImportService()
    try:
        result = await service.import_from_document(db, document=document, user_id=user.id)
    except Exception:
        document.status = "FAILED"
        document.error_message = "Excel 知识块导入失败"
        await db.flush()
        raise
    if task.status == "UPLOADED" or task.stage == "uploaded":
        task.status = "PENDING_REVIEW"
        task.stage = "excel_imported"
    add_audit_log(
        db,
        user,
        "import_excel_blocks",
        "source_document",
        document.id,
        after=result,
    )
    return success(result)


@router.get("/{task_id}/documents/{document_id}/pages")
async def list_document_pages(
    task_id: str,
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await _get_document(db, user, task, document_id)
    pages = (
        await db.scalars(
            select(DocumentPage)
            .where(DocumentPage.document_id == document.id, DocumentPage.tenant_id == user.tenant_id)
            .order_by(DocumentPage.page_number.asc())
        )
    ).all()
    return success([await page_out(page) for page in pages])


@router.get("/{task_id}/documents/{document_id}/pages/{page_id}")
async def get_document_page(
    task_id: str,
    document_id: str,
    page_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    document = await _get_document(db, user, task, document_id)
    page = await _get_page(db, document, page_id)
    regions = (
        await db.scalars(
            select(DocumentRegion)
            .where(DocumentRegion.page_id == page.id, DocumentRegion.tenant_id == user.tenant_id)
            .order_by(DocumentRegion.sort_order.asc())
        )
    ).all()
    return success(await page_out(page, regions))


@router.post("/{task_id}/extract-knowledge-points")
async def extract_task_knowledge_points(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    parsed_count = await db.scalar(
        select(func.count())
        .select_from(SourceDocument)
        .where(
            SourceDocument.generation_task_id == task.id,
            SourceDocument.tenant_id == user.tenant_id,
            SourceDocument.deleted_at.is_(None),
            SourceDocument.status == "PARSED",
        )
    )
    if not parsed_count:
        raise HTTPException(status_code=409, detail="任务下没有已解析资料")
    created = await extract_knowledge_points(db, task=task, user_id=user.id)
    add_audit_log(db, user, "extract_knowledge_points", "question_generation_task", task.id, after={"created": created})
    return success({"task_id": task.id, "task_status": task.status, "created": created})


@router.get("/{task_id}/knowledge-points")
async def list_task_knowledge_points(
    task_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    document_id: str | None = None,
    page_number: int | None = Query(None, ge=1),
    status: str | None = None,
    keyword: str | None = None,
):
    task = await _get_task(db, user, task_id)
    query = select(DocumentKnowledgePoint).where(
        DocumentKnowledgePoint.generation_task_id == task.id,
        DocumentKnowledgePoint.tenant_id == user.tenant_id,
        DocumentKnowledgePoint.deleted_at.is_(None),
    )
    if document_id:
        document = await _get_document(db, user, task, document_id)
        query = query.where(DocumentKnowledgePoint.document_id == document.id)
    if page_number:
        page_ids = (
            await db.scalars(
                select(DocumentPage.id)
                .join(SourceDocument, SourceDocument.id == DocumentPage.document_id)
                .where(
                    SourceDocument.generation_task_id == task.id,
                    DocumentPage.page_number == page_number,
                    DocumentPage.tenant_id == user.tenant_id,
                )
            )
        ).all()
        query = query.where(DocumentKnowledgePoint.page_id.in_(page_ids or [""]))
    if status:
        normalized = status.upper()
        if normalized not in KNOWLEDGE_POINT_STATUSES:
            raise HTTPException(status_code=422, detail="考点状态非法")
        query = query.where(DocumentKnowledgePoint.status == normalized)
    if keyword:
        like = f"%{keyword}%"
        query = query.where(
            or_(
                DocumentKnowledgePoint.knowledge_text.ilike(like),
                DocumentKnowledgePoint.source_text.ilike(like),
                DocumentKnowledgePoint.inspection_object.ilike(like),
                DocumentKnowledgePoint.standard.ilike(like),
            )
        )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (
        await db.scalars(
            query.order_by(DocumentKnowledgePoint.sort_order.asc(), DocumentKnowledgePoint.created_at.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).all()
    return success(paginate([await knowledge_point_out(row) for row in rows], total, page, page_size))


@router.get("/{task_id}/knowledge-points/{point_id}")
async def get_task_knowledge_point(
    task_id: str,
    point_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    return success(await knowledge_point_out(await _get_point(db, user, task, point_id)))


@router.patch("/{task_id}/knowledge-points/{point_id}")
async def update_task_knowledge_point(
    task_id: str,
    point_id: str,
    payload: KnowledgePointUpdateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    point = await _get_point(db, user, task, point_id)
    before = await knowledge_point_out(point)
    for field in ("category", "inspection_object", "inspection_action", "standard", "knowledge_text", "status"):
        value = getattr(payload, field)
        if value is not None:
            setattr(point, field, value)
    point.updated_by = user.id
    await db.flush()
    await db.refresh(point)
    after = await knowledge_point_out(point)
    add_audit_log(db, user, "update", "document_knowledge_point", point.id, before=before, after=after)
    return success(after)


@router.post("/{task_id}/knowledge-points/{point_id}/confirm")
async def confirm_task_knowledge_point(
    task_id: str,
    point_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    point = await _get_point(db, user, task, point_id)
    point.status = "CONFIRMED"
    point.updated_by = user.id
    await db.flush()
    await db.refresh(point)
    payload = await knowledge_point_out(point)
    add_audit_log(db, user, "confirm", "document_knowledge_point", point.id, after={"status": point.status})
    return success(payload)


@router.post("/{task_id}/knowledge-points/{point_id}/disable")
async def disable_task_knowledge_point(
    task_id: str,
    point_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    point = await _get_point(db, user, task, point_id)
    point.status = "DISABLED"
    point.updated_by = user.id
    await db.flush()
    await db.refresh(point)
    payload = await knowledge_point_out(point)
    add_audit_log(db, user, "disable", "document_knowledge_point", point.id, after={"status": point.status})
    return success(payload)


@router.delete("/{task_id}/knowledge-points/{point_id}")
async def delete_task_knowledge_point(
    task_id: str,
    point_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    point = await _get_point(db, user, task, point_id)
    before = await knowledge_point_out(point)
    point.status = "DISABLED"
    point.deleted_at = datetime.now(timezone.utc)
    point.updated_by = user.id
    add_audit_log(db, user, "delete", "document_knowledge_point", point.id, before=before)
    return success({"deleted": True, "id": point.id})


@router.post("/{task_id}/knowledge-points/{point_id}/split")
async def split_task_knowledge_point(
    task_id: str,
    point_id: str,
    payload: KnowledgePointSplitRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    source = await _get_point(db, user, task, point_id)
    source.status = "DISABLED"
    source.updated_by = user.id
    created: list[DocumentKnowledgePoint] = []
    for index, draft in enumerate(payload.points, start=1):
        point = DocumentKnowledgePoint(
            tenant_id=user.tenant_id,
            generation_task_id=task.id,
            document_id=source.document_id,
            page_id=source.page_id,
            region_id=source.region_id,
            category=draft.category if draft.category is not None else source.category,
            inspection_object=draft.inspection_object,
            inspection_action=draft.inspection_action,
            standard=draft.standard,
            knowledge_text=draft.knowledge_text,
            source_text=draft.source_text or source.source_text,
            source_locator=source.source_locator,
            status="AUTO_EXTRACTED",
            confidence=source.confidence,
            sort_order=source.sort_order + index,
            created_by=user.id,
            metadata_json=json.dumps({"split_from": source.id}, ensure_ascii=False),
        )
        db.add(point)
        created.append(point)
    await db.flush()
    await db.refresh(source)
    for point in created:
        await db.refresh(point)
    source_payload = await knowledge_point_out(source)
    created_payload = [await knowledge_point_out(point) for point in created]
    add_audit_log(
        db,
        user,
        "split",
        "document_knowledge_point",
        source.id,
        after={"created_ids": [point.id for point in created]},
    )
    return success({"source": source_payload, "created": created_payload})


@router.post("/{task_id}/knowledge-points/merge")
async def merge_task_knowledge_points(
    task_id: str,
    payload: KnowledgePointMergeRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    task = await _get_task(db, user, task_id)
    points = [await _get_point(db, user, task, point_id) for point_id in payload.point_ids]
    document_ids = {point.document_id for point in points}
    if len(document_ids) != 1:
        raise HTTPException(status_code=422, detail="只能合并同一资料中的考点")
    first = points[0]
    source_locator = {
        "mergedFrom": [point.id for point in points],
        "sources": [await knowledge_point_out(point) for point in points],
    }
    merged = DocumentKnowledgePoint(
        tenant_id=user.tenant_id,
        generation_task_id=task.id,
        document_id=first.document_id,
        page_id=first.page_id,
        region_id=first.region_id,
        category=payload.category,
        inspection_object=payload.inspection_object,
        inspection_action=payload.inspection_action,
        standard=payload.standard,
        knowledge_text=payload.knowledge_text,
        source_text="\n".join(point.source_text for point in points if point.source_text)[:2000],
        source_locator=json.dumps(source_locator, ensure_ascii=False, default=str),
        status="AUTO_EXTRACTED",
        confidence=min((point.confidence or 0.7 for point in points), default=0.7),
        sort_order=min(point.sort_order for point in points),
        created_by=user.id,
        metadata_json=json.dumps({"merge_count": len(points)}, ensure_ascii=False),
    )
    db.add(merged)
    for point in points:
        point.status = "DISABLED"
        point.updated_by = user.id
    await db.flush()
    await db.refresh(merged)
    merged_payload = await knowledge_point_out(merged)
    add_audit_log(
        db,
        user,
        "merge",
        "document_knowledge_point",
        merged.id,
        after={"source_ids": payload.point_ids},
    )
    return success(merged_payload)
