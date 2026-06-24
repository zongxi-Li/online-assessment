"""Document image extraction endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.content import Document, DocumentVersion, ParseJob
from app.models.document_image import DocumentImageAsset
from app.models.identity import User
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.document_image_service import (
    create_manual_crop_asset,
    delete_image_asset,
    document_image_summary,
    extract_document_images,
    image_asset_out,
    rebuild_image_asset_derivatives,
    render_document_page_preview,
    set_image_asset_review_status,
    update_image_asset_metadata,
)

router = APIRouter(prefix="/admin/documents", tags=["资料图片提取"])


class ExtractImagesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    force: bool = False


class AssetMetadataUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_title: str | None = None
    nearby_text: str | None = None


class ManualCropRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_number: int
    bbox: dict[str, float]
    section_title: str | None = None
    nearby_text: str | None = None


@router.get("/layout-worker/health")
async def layout_worker_health(
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    return success(
        {
            "status": "healthy",
            "mode": "cpu-fallback",
            "worker": "shared-worker",
            "render_dpi": settings.DOCUMENT_IMAGE_RENDER_DPI,
            "max_pages": settings.DOCUMENT_IMAGE_MAX_PAGES,
            "max_pixels": settings.DOCUMENT_IMAGE_MAX_PIXELS,
            "ocr_lang": settings.PDF_OCR_LANG,
        }
    )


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


async def _get_asset_and_document(
    db: AsyncSession,
    user: User,
    asset_id: str,
) -> tuple[DocumentImageAsset, Document]:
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
    return asset, document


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


@router.get("/{document_id}/pages/{page_number}/preview")
async def get_page_preview(
    document_id: str,
    page_number: int,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await _get_document(db, user, document_id)
    return success(await render_document_page_preview(document=document, page_number=page_number))


@router.post("/{document_id}/image-assets/manual-crop")
async def create_manual_crop(
    document_id: str,
    payload: ManualCropRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    document = await _get_document(db, user, document_id)
    try:
        asset = await create_manual_crop_asset(
            db,
            document=document,
            page_number=payload.page_number,
            normalized_bbox=payload.bbox,
            section_title=payload.section_title,
            nearby_text=payload.nearby_text,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    add_audit_log(
        db,
        user,
        "manual_crop",
        "document_image_asset",
        asset.id,
        after={"document_id": document.id, "page_number": payload.page_number, "bbox": payload.bbox},
    )
    return success(await image_asset_out(asset))


@router.get("/image-assets/{asset_id}")
async def get_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, _ = await _get_asset_and_document(db, user, asset_id)
    return success(await image_asset_out(asset))


@router.patch("/image-assets/{asset_id}")
async def update_image_asset(
    asset_id: str,
    payload: AssetMetadataUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, _ = await _get_asset_and_document(db, user, asset_id)
    before = await image_asset_out(asset)
    updated = await update_image_asset_metadata(
        db,
        asset=asset,
        section_title=payload.section_title,
        nearby_text=payload.nearby_text,
    )
    add_audit_log(
        db,
        user,
        "update_metadata",
        "document_image_asset",
        asset.id,
        before={"section_title": before["section_title"], "nearby_text": before["nearby_text"]},
        after={"section_title": updated.section_title, "nearby_text": updated.nearby_text},
    )
    return success(await image_asset_out(updated))


@router.post("/image-assets/{asset_id}/approve")
async def approve_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, _ = await _get_asset_and_document(db, user, asset_id)
    updated = await set_image_asset_review_status(db, asset=asset, status="APPROVED", user_id=user.id)
    add_audit_log(db, user, "approve", "document_image_asset", asset.id, after={"review_status": "APPROVED"})
    return success(await image_asset_out(updated))


@router.post("/image-assets/{asset_id}/reject")
async def reject_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, _ = await _get_asset_and_document(db, user, asset_id)
    updated = await set_image_asset_review_status(db, asset=asset, status="REJECTED", user_id=user.id)
    add_audit_log(db, user, "reject", "document_image_asset", asset.id, after={"review_status": "REJECTED"})
    return success(await image_asset_out(updated))


@router.post("/image-assets/{asset_id}/rebuild")
async def rebuild_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, document = await _get_asset_and_document(db, user, asset_id)
    rebuilt = await rebuild_image_asset_derivatives(db, document=document, asset=asset)
    add_audit_log(db, user, "rebuild_derivatives", "document_image_asset", asset.id)
    return success(await image_asset_out(rebuilt))


@router.delete("/image-assets/{asset_id}")
async def remove_image_asset(
    asset_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset, _ = await _get_asset_and_document(db, user, asset_id)
    before = await image_asset_out(asset)
    deleted = await delete_image_asset(db, asset=asset)
    add_audit_log(
        db,
        user,
        "delete",
        "document_image_asset",
        asset.id,
        before={
            "review_status": before["review_status"],
            "raw_object_key": before["raw_object_key"],
            "context_object_key": before["context_object_key"],
            "thumbnail_object_key": before["thumbnail_object_key"],
        },
    )
    return success({"id": deleted.id, "review_status": deleted.review_status})
