"""Extract raw embedded images from source PDF documents."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentPage, SourceDocument
from app.models.question import QuestionGenerationTask
from app.models.source_document_image import (
    SourceDocumentImageAsset,
    SourceDocumentImageOccurrence,
    SourceDocumentImageReference,
)
from app.services.storage_service import get_object, presigned_get_object, put_object, remove_object


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _normalize_ext(ext: str | None) -> str:
    value = str(ext or "png").lower().lstrip(".")
    if value == "jpeg":
        return "jpg"
    return value or "png"


def _mime_type_for_ext(ext: str) -> str:
    if ext in {"jpg", "jpeg"}:
        return "image/jpeg"
    if ext == "jpx":
        return "image/jp2"
    return f"image/{ext}"


def _bbox_pdf(rect: Any) -> list[float]:
    return [float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1)]


def _bbox_norm(rect: Any, page_width: float, page_height: float) -> list[float]:
    width = max(float(page_width), 1.0)
    height = max(float(page_height), 1.0)
    return [
        max(0.0, min(1.0, float(rect.x0) / width)),
        max(0.0, min(1.0, float(rect.y0) / height)),
        max(0.0, min(1.0, float(rect.x1) / width)),
        max(0.0, min(1.0, float(rect.y1) / height)),
    ]


class PdfEmbeddedImageExtractionService:
    """Extract PDF embedded image objects into V2 source document image assets."""

    async def extract_for_document(
        self,
        db: AsyncSession,
        document: SourceDocument,
        task: QuestionGenerationTask,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        if document.document_type != "PDF":
            raise HTTPException(status_code=422, detail="Embedded image extraction only supports PDF documents")
        if document.tenant_id != task.tenant_id or document.generation_task_id != task.id:
            raise HTTPException(status_code=404, detail="Source document does not belong to the generation task")

        existing_asset_count = await self._asset_count(db, document)
        if existing_asset_count and not force:
            return await self._existing_summary(db, document, status="SKIPPED_EXISTING")
        if force:
            await self._clear_existing(db, document)

        try:
            import fitz
        except ImportError as exc:
            raise HTTPException(status_code=500, detail="PyMuPDF is required for PDF embedded image extraction") from exc

        content = await get_object(document.storage_key)
        pdf_doc = fitz.open(stream=content, filetype="pdf")
        created_assets = 0
        created_occurrences = 0
        skipped_small = 0
        duplicate_images = 0
        asset_by_key: dict[tuple[str, int | None], SourceDocumentImageAsset] = {}
        image_index = 0
        try:
            if pdf_doc.is_encrypted:
                raise HTTPException(status_code=422, detail="Encrypted PDF cannot be parsed")
            pages = await self._pages_by_number(db, document)
            for page_index in range(pdf_doc.page_count):
                page_number = page_index + 1
                page = pdf_doc.load_page(page_index)
                page_row = pages.get(page_number)
                display_order = 0
                seen_page_xrefs: set[int] = set()
                for image_info in page.get_images(full=True):
                    xref = int(image_info[0])
                    if xref in seen_page_xrefs:
                        continue
                    seen_page_xrefs.add(xref)
                    extracted = pdf_doc.extract_image(xref)
                    raw = extracted.get("image")
                    if not raw:
                        continue
                    ext = _normalize_ext(extracted.get("ext"))
                    width = int(extracted.get("width") or image_info[2] or 0)
                    height = int(extracted.get("height") or image_info[3] or 0)
                    file_size = len(raw)
                    rects = page.get_image_rects(xref)
                    if self._is_small_image(width, height, file_size):
                        skipped_small += max(1, len(rects))
                        continue
                    if not rects:
                        continue

                    digest = hashlib.sha256(raw).hexdigest()
                    asset_key = (digest, xref)
                    asset = asset_by_key.get(asset_key)
                    if asset is None:
                        asset = await self._get_asset(db, document, digest, xref)
                    if asset is None:
                        image_index += 1
                        storage_key = (
                            f"question-generation/{document.tenant_id}/{task.id}/documents/{document.id}/"
                            f"embedded-images/{digest}.{ext}"
                        )
                        await put_object(storage_key, raw, _mime_type_for_ext(ext))
                        asset = SourceDocumentImageAsset(
                            tenant_id=document.tenant_id,
                            source_document_id=document.id,
                            generation_task_id=task.id,
                            sha256=digest,
                            storage_key=storage_key,
                            mime_type=_mime_type_for_ext(ext),
                            file_ext=ext,
                            width=width or None,
                            height=height or None,
                            file_size=file_size,
                            source_type="EMBEDDED_IMAGE",
                            source_xref=xref,
                            image_index=image_index,
                            review_status="PENDING_REVIEW",
                            metadata_json=json_dumps(
                                {
                                    "extractor": "pdf-embedded-image-v1",
                                    "source": "PyMuPDF.extract_image",
                                    "pdf_page_count": pdf_doc.page_count,
                                }
                            ),
                        )
                        db.add(asset)
                        await db.flush()
                        created_assets += 1
                    else:
                        duplicate_images += 1
                    asset_by_key[asset_key] = asset

                    for rect in rects:
                        display_order += 1
                        db.add(
                            SourceDocumentImageOccurrence(
                                tenant_id=document.tenant_id,
                                source_document_id=document.id,
                                generation_task_id=task.id,
                                image_asset_id=asset.id,
                                page_id=page_row.id if page_row else None,
                                page_number=page_number,
                                xref=xref,
                                bbox_pdf_json=json_dumps(_bbox_pdf(rect)),
                                bbox_norm_json=json_dumps(_bbox_norm(rect, page.rect.width, page.rect.height)),
                                display_order=display_order,
                                confidence=1.0,
                                metadata_json=json_dumps(
                                    {
                                        "coordinate_system": "PDF_POINTS",
                                        "normalized_coordinate_system": "PDF_PAGE_NORMALIZED",
                                        "page_width": float(page.rect.width),
                                        "page_height": float(page.rect.height),
                                    }
                                ),
                            )
                        )
                        created_occurrences += 1
            await db.flush()
        finally:
            pdf_doc.close()

        return {
            "documentId": document.id,
            "document_id": document.id,
            "imageAssetCount": created_assets,
            "image_asset_count": created_assets,
            "imageOccurrenceCount": created_occurrences,
            "image_occurrence_count": created_occurrences,
            "skippedSmallImageCount": skipped_small,
            "skipped_small_image_count": skipped_small,
            "duplicateImageCount": duplicate_images,
            "duplicate_image_count": duplicate_images,
            "embeddedImageExtractionStatus": "SUCCEEDED",
            "embedded_image_extraction_status": "SUCCEEDED",
        }

    async def list_assets(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        page_number: int | None = None,
    ) -> list[dict[str, Any]]:
        query = select(SourceDocumentImageAsset).where(
            SourceDocumentImageAsset.tenant_id == tenant_id,
            SourceDocumentImageAsset.source_document_id == document_id,
        )
        if page_number is not None:
            query = query.join(
                SourceDocumentImageOccurrence,
                SourceDocumentImageOccurrence.image_asset_id == SourceDocumentImageAsset.id,
            ).where(SourceDocumentImageOccurrence.page_number == page_number)
        assets = (
            await db.scalars(
                query.distinct().order_by(SourceDocumentImageAsset.image_index.asc(), SourceDocumentImageAsset.created_at.asc())
            )
        ).all()
        if not assets:
            return []

        occurrences = (
            await db.scalars(
                select(SourceDocumentImageOccurrence)
                .where(
                    SourceDocumentImageOccurrence.tenant_id == tenant_id,
                    SourceDocumentImageOccurrence.source_document_id == document_id,
                    SourceDocumentImageOccurrence.image_asset_id.in_([asset.id for asset in assets]),
                )
                .order_by(SourceDocumentImageOccurrence.page_number.asc(), SourceDocumentImageOccurrence.display_order.asc())
            )
        ).all()
        occurrences_by_asset: dict[str, list[SourceDocumentImageOccurrence]] = {}
        for occurrence in occurrences:
            if page_number is not None and occurrence.page_number != page_number:
                continue
            occurrences_by_asset.setdefault(occurrence.image_asset_id, []).append(occurrence)

        return [await self._asset_out(asset, occurrences_by_asset.get(asset.id, [])) for asset in assets]

    async def _asset_out(
        self,
        asset: SourceDocumentImageAsset,
        occurrences: list[SourceDocumentImageOccurrence],
    ) -> dict[str, Any]:
        page_numbers = sorted({occurrence.page_number for occurrence in occurrences})
        return {
            "id": asset.id,
            "source_document_id": asset.source_document_id,
            "sourceDocumentId": asset.source_document_id,
            "generation_task_id": asset.generation_task_id,
            "generationTaskId": asset.generation_task_id,
            "page_numbers": page_numbers,
            "pageNumbers": page_numbers,
            "storage_key": asset.storage_key,
            "storageKey": asset.storage_key,
            "image_url": await presigned_get_object(asset.storage_key),
            "imageUrl": await presigned_get_object(asset.storage_key),
            "mime_type": asset.mime_type,
            "mimeType": asset.mime_type,
            "file_ext": asset.file_ext,
            "fileExt": asset.file_ext,
            "width": asset.width,
            "height": asset.height,
            "file_size": asset.file_size,
            "fileSize": asset.file_size,
            "sha256": asset.sha256,
            "source_type": asset.source_type,
            "sourceType": asset.source_type,
            "source_xref": asset.source_xref,
            "sourceXref": asset.source_xref,
            "image_index": asset.image_index,
            "imageIndex": asset.image_index,
            "review_status": asset.review_status,
            "reviewStatus": asset.review_status,
            "metadata": json_loads(asset.metadata_json, {}),
            "occurrences": [
                {
                    "id": occurrence.id,
                    "page_number": occurrence.page_number,
                    "pageNumber": occurrence.page_number,
                    "xref": occurrence.xref,
                    "bbox_pdf": json_loads(occurrence.bbox_pdf_json, []),
                    "bboxPdf": json_loads(occurrence.bbox_pdf_json, []),
                    "bbox_norm": json_loads(occurrence.bbox_norm_json, []),
                    "bboxNorm": json_loads(occurrence.bbox_norm_json, []),
                    "display_order": occurrence.display_order,
                    "displayOrder": occurrence.display_order,
                    "confidence": occurrence.confidence,
                    "metadata": json_loads(occurrence.metadata_json, {}),
                }
                for occurrence in occurrences
            ],
            "created_at": asset.created_at,
            "createdAt": asset.created_at,
            "updated_at": asset.updated_at,
            "updatedAt": asset.updated_at,
        }

    def _is_small_image(self, width: int, height: int, file_size: int) -> bool:
        return (
            width < settings.PDF_EMBEDDED_IMAGE_MIN_WIDTH
            or height < settings.PDF_EMBEDDED_IMAGE_MIN_HEIGHT
            or file_size < settings.PDF_EMBEDDED_IMAGE_MIN_BYTES
        )

    async def _asset_count(self, db: AsyncSession, document: SourceDocument) -> int:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(SourceDocumentImageAsset)
                .where(
                    SourceDocumentImageAsset.tenant_id == document.tenant_id,
                    SourceDocumentImageAsset.source_document_id == document.id,
                )
            )
            or 0
        )

    async def _existing_summary(self, db: AsyncSession, document: SourceDocument, *, status: str) -> dict[str, Any]:
        asset_count = await self._asset_count(db, document)
        occurrence_count = int(
            await db.scalar(
                select(func.count())
                .select_from(SourceDocumentImageOccurrence)
                .where(
                    SourceDocumentImageOccurrence.tenant_id == document.tenant_id,
                    SourceDocumentImageOccurrence.source_document_id == document.id,
                )
            )
            or 0
        )
        return {
            "documentId": document.id,
            "document_id": document.id,
            "imageAssetCount": asset_count,
            "image_asset_count": asset_count,
            "imageOccurrenceCount": occurrence_count,
            "image_occurrence_count": occurrence_count,
            "skippedSmallImageCount": 0,
            "skipped_small_image_count": 0,
            "duplicateImageCount": 0,
            "duplicate_image_count": 0,
            "embeddedImageExtractionStatus": status,
            "embedded_image_extraction_status": status,
        }

    async def _clear_existing(self, db: AsyncSession, document: SourceDocument) -> None:
        assets = (
            await db.scalars(
                select(SourceDocumentImageAsset).where(
                    SourceDocumentImageAsset.tenant_id == document.tenant_id,
                    SourceDocumentImageAsset.source_document_id == document.id,
                )
            )
        ).all()
        await db.execute(
            delete(SourceDocumentImageReference).where(
                SourceDocumentImageReference.tenant_id == document.tenant_id,
                SourceDocumentImageReference.source_document_id == document.id,
            )
        )
        await db.execute(
            delete(SourceDocumentImageOccurrence).where(
                SourceDocumentImageOccurrence.tenant_id == document.tenant_id,
                SourceDocumentImageOccurrence.source_document_id == document.id,
            )
        )
        await db.execute(
            delete(SourceDocumentImageAsset).where(
                SourceDocumentImageAsset.tenant_id == document.tenant_id,
                SourceDocumentImageAsset.source_document_id == document.id,
            )
        )
        await db.flush()
        for asset in assets:
            await remove_object(asset.storage_key)

    async def _get_asset(
        self,
        db: AsyncSession,
        document: SourceDocument,
        sha256: str,
        xref: int | None,
    ) -> SourceDocumentImageAsset | None:
        return await db.scalar(
            select(SourceDocumentImageAsset).where(
                SourceDocumentImageAsset.tenant_id == document.tenant_id,
                SourceDocumentImageAsset.source_document_id == document.id,
                SourceDocumentImageAsset.sha256 == sha256,
                SourceDocumentImageAsset.source_xref == xref,
            )
        )

    async def _pages_by_number(self, db: AsyncSession, document: SourceDocument) -> dict[int, DocumentPage]:
        pages = (
            await db.scalars(
                select(DocumentPage).where(
                    DocumentPage.tenant_id == document.tenant_id,
                    DocumentPage.document_id == document.id,
                )
            )
        ).all()
        return {page.page_number: page for page in pages}
