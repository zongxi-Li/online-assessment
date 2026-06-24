"""Document image extraction endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.content import Document, DocumentVersion, ParseJob
from app.models.document_image import DocumentImageAsset
from app.models.identity import User
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.document_image_service import (
    document_image_summary,
    extract_document_images,
    image_asset_out,
)

router = APIRouter(prefix="/admin/documents", tags=["资料图片提取"])


class ExtractImagesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False


async def _get_document(db: AsyncSession, user: User, document_id: str) -> Document:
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
    return document


@router.post("/{document_id}/extract-images")
async def extract_images(
    document_id: str,
    payload: ExtractImagesRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await _get_document(db, user, document_id)
    version = await db.scalar(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document.id, DocumentVersion.deleted_at.is_(None))
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )
    if version is None:
        raise HTTPException(status_code=409, detail="资料版本不存在")
    running = await db.scalar(
        select(ParseJob)
        .where(
            ParseJob.document_id == document.id,
            ParseJob.document_version_id == version.id,
            ParseJob.stage == "image_extraction",
            ParseJob.status.in_(["queued", "running"]),
        )
        .order_by(ParseJob.created_at.desc())
        .limit(1)
    )
    if running:
        return success({"job_id": running.id, "status": running.status, "summary": await document_image_summary(db, document.id)})

    job = ParseJob(
        tenant_id=user.tenant_id,
        document_id=document.id,
        document_version_id=version.id,
        status="running",
        progress=5,
        stage="image_extraction",
        message="正在提取 PDF 内嵌图片",
        idempotency_key=f"image-extraction:{version.id}",
    )
    db.add(job)
    await db.flush()
    try:
        summary = await extract_document_images(db, document=document, user=user, force=payload.force)
        job.status = "succeeded"
        job.progress = 100
        job.message = "PDF 内嵌图片提取完成"
        add_audit_log(
            db,
            user,
            "extract_images",
            "training_document",
            document.id,
            after={
                "job_id": job.id,
                "accepted_image_count": summary["accepted_image_count"],
                "embedded_image_count": summary["embedded_image_count"],
            },
        )
        return success({"job_id": job.id, "status": job.status, "summary": summary})
    except Exception as exc:
        job.status = "failed"
        job.progress = 100
        job.error_message = str(exc)[:2000]
        raise


@router.get("/{document_id}/image-extraction")
async def get_image_extraction(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await _get_document(db, user, document_id)
    job = await db.scalar(
        select(ParseJob)
        .where(ParseJob.document_id == document.id, ParseJob.stage == "image_extraction")
        .order_by(ParseJob.created_at.desc())
        .limit(1)
    )
    return success(
        {
            "job": None
            if job is None
            else {
                "id": job.id,
                "status": job.status,
                "progress": job.progress,
                "message": job.message,
                "error": job.error_message,
            },
            "summary": await document_image_summary(db, document.id),
        }
    )


@router.get("/{document_id}/image-assets")
async def list_image_assets(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await _get_document(db, user, document_id)
    return success((await document_image_summary(db, document.id))["assets"])


@router.get("/image-assets/{asset_id}")
async def get_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset = await db.scalar(
        select(DocumentImageAsset).where(
            DocumentImageAsset.id == asset_id,
            DocumentImageAsset.tenant_id == user.tenant_id,
            DocumentImageAsset.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="图片资源不存在")
    document = await _get_document(db, user, asset.document_id)
    ensure_workshop_access(user, document.workshop_id)
    return success(await image_asset_out(asset))
