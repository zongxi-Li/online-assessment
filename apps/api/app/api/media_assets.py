"""Media asset upload and image candidate generation endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_permission, require_roles
from app.database import get_db
from app.models.document_image import DocumentImageAsset
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.candidate_review_publish_service import candidate_out_with_media
from app.services.choice_question_pipeline_service import ChoiceQuestionPipelineService
from app.services.image_candidate_service import ImageQuestionCandidateService, image_asset_out

router = APIRouter(tags=["图片候选题资产"])


class VisualSummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    visualSummary: str = Field(..., min_length=6, max_length=4000)


class GenerateImageCandidateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mediaAssetId: str = Field(..., min_length=1)
    mediaRegionId: str | None = None
    sourceDocumentId: str | None = None
    standardText: str = Field(..., min_length=4, max_length=4000)
    visualSummary: str | None = Field(None, max_length=4000)
    count: int = Field(1, ge=1, le=5)
    difficulty: str = Field("MEDIUM", pattern="^(EASY|MEDIUM|HARD|easy|medium|hard)$")
    optionCount: int = Field(2, ge=2, le=2)
    workshopId: str | None = None


async def _get_asset(db: AsyncSession, user: CurrentUser, asset_id: str) -> DocumentImageAsset:
    asset = await db.scalar(
        select(DocumentImageAsset).where(
            DocumentImageAsset.id == asset_id,
            DocumentImageAsset.tenant_id == user.tenant_id,
            DocumentImageAsset.deleted_at.is_(None),
        )
    )
    if asset is None:
        raise HTTPException(status_code=404, detail="图片资源不存在")
    return asset


@router.post("/media-assets/upload")
async def upload_media_asset(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[CurrentUser, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    file: UploadFile = File(...),
    workshop_id: str | None = Form(None),
    source_document_id: str | None = Form(None),
    source_page_index: int = Form(1),
    visual_summary: str | None = Form(None),
):
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
    content = await file.read()
    await file.close()
    asset = await ImageQuestionCandidateService().create_upload_asset(
        db,
        user=user,
        content=content,
        filename=file.filename,
        content_type=file.content_type,
        workshop_id=workshop_id,
        document_id=source_document_id,
        source_page_index=source_page_index,
        visual_summary=visual_summary,
    )
    payload = await image_asset_out(asset)
    add_audit_log(db, user, "upload", "media_asset", asset.id, after=payload)
    return success(payload)


@router.put("/media-assets/{asset_id}/visual-summary")
async def update_media_asset_visual_summary(
    asset_id: str,
    payload: VisualSummaryRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[CurrentUser, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    asset = await _get_asset(db, user, asset_id)
    before = {"visualSummary": asset.visual_summary}
    asset = await ImageQuestionCandidateService().update_visual_summary(
        db, asset=asset, visual_summary=payload.visualSummary
    )
    result = await image_asset_out(asset)
    add_audit_log(db, user, "update_visual_summary", "media_asset", asset.id, before=before, after=result)
    return success(result)


@router.post("/question-candidates/generate/image")
async def generate_image_question_candidates(
    payload: GenerateImageCandidateRequest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("question.generate"))],
    __: Annotated[CurrentUser, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    if payload.workshopId:
        ensure_workshop_access(user, payload.workshopId)
    created = await ChoiceQuestionPipelineService().generate_image_choice_candidates(
        db,
        user=user,
        media_asset_id=payload.mediaAssetId,
        media_region_id=payload.mediaRegionId,
        source_document_id=payload.sourceDocumentId,
        standard_text=payload.standardText,
        visual_summary=payload.visualSummary,
        count=payload.count,
        difficulty=payload.difficulty.upper(),
        workshop_id=payload.workshopId,
        option_count=payload.optionCount,
    )
    result = [await candidate_out_with_media(db, candidate) for candidate in created]
    add_audit_log(
        db,
        user,
        "generate_image_candidates",
        "media_asset",
        payload.mediaAssetId,
        after={"candidateIds": [item["id"] for item in result]},
    )
    return success({"candidates": result})
