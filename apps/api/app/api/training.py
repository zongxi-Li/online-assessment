"""Training document upload, parsing and source chunk endpoints."""

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Annotated
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import CurrentUser, apply_workshop_scope, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.content import Document, DocumentVersion, ParseJob
from app.models.identity import User
from app.models.platform import FileRecord
from app.models.question import Question
from app.models.training import DocumentChunk
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.content_service import run_parse_job_sync
from app.services.storage_service import put_object

router = APIRouter(prefix="/training-documents", tags=["培训资料"])
ALLOWED_TYPES = {"pdf", "docx", "xlsx", "txt", "md", "png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp", "pptx"}


def _parse_idempotency_key(version_id: str, file_hash: str | None) -> str:
    value = f"parse:{version_id}:{file_hash or ''}"
    return hashlib.sha256(value.encode()).hexdigest()


def _document_out(document: Document) -> dict:
    return {
        "id": document.id,
        "title": document.title,
        "workshop_id": document.workshop_id,
        "file_type": document.file_type,
        "file_size": document.file_size,
        "original_filename": document.original_filename,
        "file_version": document.file_version,
        "position_ids": json.loads(document.position_ids or "[]"),
        "product_models": json.loads(document.product_models or "[]"),
        "status": document.status.upper(),
        "page_count": document.page_count,
        "enabled": document.enabled,
        "created_by": document.created_by,
        "created_at": document.created_at,
    }


def _validate_file_content(content: bytes, extension: str) -> None:
    if extension == "pdf" and not content.startswith(b"%PDF-"):
        raise ValueError("文件内容不是有效的 PDF")
    if extension in {"docx", "xlsx", "pptx"}:
        expected = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}[extension]
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = archive.namelist()
        except BadZipFile as exc:
            raise ValueError("Office 文件损坏或格式与扩展名不一致") from exc
        if not any(name.startswith(expected) for name in names):
            raise ValueError("Office 文件内容与扩展名不一致")
    if extension in {"png", "jpg", "jpeg", "bmp", "tif", "tiff", "webp"}:
        from PIL import Image

        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
        except Exception as exc:
            raise ValueError("图片损坏或格式与扩展名不一致") from exc


@router.get("")
async def list_training_documents(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    query = select(Document).where(
        Document.tenant_id == user.tenant_id, Document.deleted_at.is_(None), Document.enabled.is_(True)
    )
    query = apply_workshop_scope(query, Document.workshop_id, user)
    rows = (await db.execute(query.order_by(Document.created_at.desc()))).scalars().all()
    return success([_document_out(row) for row in rows])


@router.post("/upload")
async def upload_training_document(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    file: UploadFile = File(...),
    workshop_id: str = Form(...),
    title: str | None = Form(None),
    position_ids: str = Form("[]"),
    product_models: str = Form("[]"),
    file_version: str = Form("1.0"),
    parse_immediately: bool = Form(True),
):
    ensure_workshop_access(user, workshop_id)
    extension = Path(file.filename or "").suffix.lower().lstrip(".")
    if extension not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail=f"不支持的文件类型: {extension or '未知'}")
    try:
        positions = json.loads(position_ids)
        products = json.loads(product_models)
        if not isinstance(positions, list) or not isinstance(products, list):
            raise ValueError
    except (json.JSONDecodeError, ValueError):
        raise HTTPException(status_code=422, detail="适用岗位和产品型号必须是 JSON 数组") from None

    content = await file.read(settings.FILE_MAX_SIZE_MB * 1024 * 1024 + 1)
    await file.close()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空")
    if len(content) > settings.FILE_MAX_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"文件不能超过 {settings.FILE_MAX_SIZE_MB} MB")
    try:
        await asyncio.to_thread(_validate_file_content, content, extension)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    digest = hashlib.sha256(content).hexdigest()
    duplicate = await db.scalar(
        select(Document.id).where(
            Document.tenant_id == user.tenant_id,
            Document.workshop_id == workshop_id,
            Document.file_hash == digest,
            Document.deleted_at.is_(None),
        )
    )
    if duplicate:
        raise HTTPException(status_code=409, detail="该车间已上传内容相同的资料")
    storage_key = f"training/{user.tenant_id}/{workshop_id}/{uuid4()}.{extension}"
    await put_object(storage_key, content, file.content_type)

    document = Document(
        tenant_id=user.tenant_id,
        workshop_id=workshop_id,
        title=title or Path(file.filename or "training").stem,
        file_type=extension,
        file_size=len(content),
        file_hash=digest,
        original_filename=file.filename or f"training.{extension}",
        storage_key=storage_key,
        position_ids=json.dumps(positions, ensure_ascii=False),
        product_models=json.dumps(products, ensure_ascii=False),
        file_version=file_version,
        status="UPLOADED",
        created_by=user.id,
    )
    db.add(document)
    await db.flush()
    version = DocumentVersion(
        tenant_id=user.tenant_id,
        document_id=document.id,
        version_number=1,
        storage_key=storage_key,
        file_hash=digest,
        parsed_status="UPLOADED",
    )
    db.add(version)
    db.add(
        FileRecord(
            tenant_id=user.tenant_id,
            original_filename=document.original_filename,
            file_type=extension,
            file_size=len(content),
            file_hash=digest,
            storage_key=storage_key,
            mime_type=file.content_type,
            uploaded_by=user.id,
            purpose="training_document",
        )
    )
    await db.flush()
    job = None
    if parse_immediately:
        job = ParseJob(
            tenant_id=user.tenant_id,
            document_id=document.id,
            document_version_id=version.id,
            status="queued",
            idempotency_key=_parse_idempotency_key(version.id, digest),
        )
        db.add(job)
        await db.flush()
        await run_parse_job_sync(db, job.id, user.tenant_id)
    add_audit_log(db, user, "upload", "training_document", document.id, after=_document_out(document))
    return success({"document": _document_out(document), "parse_job_id": job.id if job else None})


@router.post("/{document_id}/parse")
async def parse_training_document(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await db.scalar(
        select(Document).where(
            Document.id == document_id, Document.tenant_id == user.tenant_id, Document.deleted_at.is_(None)
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    ensure_workshop_access(user, document.workshop_id)
    version = await db.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id, DocumentVersion.deleted_at.is_(None))
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )
    if version is None:
        raise HTTPException(status_code=409, detail="资料版本不存在")
    existing = await db.scalar(
        select(ParseJob).where(
            ParseJob.document_version_id == version.id, ParseJob.status.in_(["queued", "running"])
        )
    )
    if existing:
        return success({"job_id": existing.id, "status": existing.status})
    job = ParseJob(
        tenant_id=user.tenant_id,
        document_id=document.id,
        document_version_id=version.id,
        status="queued",
        idempotency_key=_parse_idempotency_key(version.id, version.file_hash),
    )
    db.add(job)
    await db.flush()
    await run_parse_job_sync(db, job.id, user.tenant_id)
    add_audit_log(db, user, "parse", "training_document", document.id, after={"status": document.status})
    return success({"job_id": job.id, "status": job.status, "message": job.message, "error": job.error_message})


@router.delete("/{document_id}")
async def delete_training_document(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await db.scalar(
        select(Document).where(
            Document.id == document_id,
            Document.tenant_id == user.tenant_id,
            Document.deleted_at.is_(None),
        )
    )
    if document is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    ensure_workshop_access(user, document.workshop_id)
    if document.status == "PARSING":
        raise HTTPException(status_code=409, detail="资料正在解析，不能删除")
    running_job = await db.scalar(
        select(ParseJob.id).where(
            ParseJob.document_id == document.id,
            ParseJob.status.in_(["queued", "running"]),
        ).limit(1)
    )
    if running_job:
        raise HTTPException(status_code=409, detail="资料仍有解析任务运行中，不能删除")
    question_count = await db.scalar(
        select(func.count()).select_from(Question).where(
            Question.source_document_id == document.id,
            Question.deleted_at.is_(None),
        )
    ) or 0
    now = datetime.now(timezone.utc)
    before = _document_out(document)
    document.enabled = False
    document.status = "DISABLED"
    document.deleted_at = now
    document.updated_by = user.id
    versions = (
        await db.scalars(
            select(DocumentVersion).where(
                DocumentVersion.document_id == document.id,
                DocumentVersion.deleted_at.is_(None),
            )
        )
    ).all()
    for version in versions:
        version.deleted_at = now
    chunks = (
        await db.scalars(
            select(DocumentChunk).where(
                DocumentChunk.document_id == document.id,
                DocumentChunk.deleted_at.is_(None),
            )
        )
    ).all()
    for chunk in chunks:
        chunk.deleted_at = now
    add_audit_log(
        db,
        user,
        "delete",
        "training_document",
        document.id,
        before=before,
        after={"question_count": question_count, "version_count": len(versions), "chunk_count": len(chunks)},
    )
    return success({"deleted": True, "id": document.id, "question_count": question_count})


@router.get("/{document_id}/parse-status")
async def get_training_parse_status(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await db.scalar(
        select(Document).where(Document.id == document_id, Document.tenant_id == user.tenant_id)
    )
    if document is None:
        raise HTTPException(status_code=404, detail="资料不存在")
    ensure_workshop_access(user, document.workshop_id)
    job = await db.scalar(
        select(ParseJob).where(ParseJob.document_id == document.id).order_by(ParseJob.created_at.desc()).limit(1)
    )
    chunk_count = len(
        (
            await db.execute(
                select(DocumentChunk.id).where(
                    DocumentChunk.document_id == document.id, DocumentChunk.deleted_at.is_(None)
                )
            )
        ).all()
    )
    return success(
        {
            "document_id": document.id,
            "status": document.status.upper(),
            "page_count": document.page_count,
            "chunk_count": chunk_count,
            "job": None
            if job is None
            else {"id": job.id, "status": job.status, "progress": job.progress, "error": job.error_message},
        }
    )
