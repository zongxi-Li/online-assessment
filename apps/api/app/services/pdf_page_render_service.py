"""PDF page rendering for visual parsing V2."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import HTTPException
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentPage, SourceDocument
from app.services.storage_service import get_object, put_object
from app.services.visual_image_utils import normalize_image_format, prepare_visual_image


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


class PdfPageRenderService:
    """Render PDF pages into compressed page images without generating questions."""

    def __init__(
        self,
        *,
        render_dpi: int | None = None,
        image_max_side: int | None = None,
        image_format: str | None = None,
        image_quality: int | None = None,
    ) -> None:
        self.render_dpi = render_dpi or settings.PDF_VISUAL_RENDER_DPI
        self.image_max_side = image_max_side or settings.PDF_VISUAL_IMAGE_MAX_SIDE
        self.image_format = normalize_image_format(image_format or settings.PDF_VISUAL_IMAGE_FORMAT)
        self.image_quality = image_quality or settings.PDF_VISUAL_IMAGE_QUALITY

    async def render_document_pages(
        self,
        db: AsyncSession,
        document: SourceDocument,
        *,
        force_reparse: bool = False,
        progress_callback: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> list[DocumentPage]:
        if document.document_type != "PDF":
            raise HTTPException(status_code=422, detail="PDF Visual Parse V2 only supports PDF documents")
        existing = (
            await db.scalars(
                select(DocumentPage)
                .where(DocumentPage.document_id == document.id, DocumentPage.tenant_id == document.tenant_id)
                .order_by(DocumentPage.page_number.asc())
            )
        ).all()
        if existing and not force_reparse and all(page.rendered_image_key for page in existing):
            if progress_callback:
                await progress_callback(len(existing), len(existing))
            return list(existing)

        try:
            import fitz
        except ImportError as exc:
            raise HTTPException(status_code=500, detail="PyMuPDF is required for PDF Visual Parse V2") from exc

        content = await get_object(document.storage_key)
        pdf_doc = fitz.open(stream=content, filetype="pdf")
        try:
            if pdf_doc.is_encrypted:
                raise HTTPException(status_code=422, detail="Encrypted PDF cannot be parsed")
            if pdf_doc.page_count > settings.DOCUMENT_IMAGE_MAX_PAGES:
                raise HTTPException(status_code=422, detail=f"PDF page count exceeds limit {settings.DOCUMENT_IMAGE_MAX_PAGES}")
            pages_by_number = {page.page_number: page for page in existing}
            matrix = fitz.Matrix(self.render_dpi / 72, self.render_dpi / 72)
            rendered: list[DocumentPage] = []
            for page_index in range(pdf_doc.page_count):
                page_number = page_index + 1
                pdf_page = pdf_doc.load_page(page_index)
                pixmap = pdf_page.get_pixmap(matrix=matrix, annots=False, alpha=False)
                if pixmap.width * pixmap.height > settings.DOCUMENT_IMAGE_MAX_PIXELS:
                    raise HTTPException(status_code=422, detail=f"Page {page_number} render pixels exceed limit")

                prepared = prepare_visual_image(
                    Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples),
                    max_side=self.image_max_side,
                    quality=self.image_quality,
                    image_format=self.image_format,
                )
                extension = "jpg" if prepared.format == "jpeg" else prepared.format
                image_key = (
                    f"question-generation/{document.tenant_id}/{document.generation_task_id}/documents/"
                    f"{document.id}/visual-v2/pages/page_{page_number:03d}.{extension}"
                )
                await put_object(image_key, prepared.content, prepared.content_type)

                text_layer = pdf_page.get_text("text") or ""
                page = pages_by_number.get(page_number)
                if page is None:
                    page = DocumentPage(
                        tenant_id=document.tenant_id,
                        document_id=document.id,
                        page_number=page_number,
                    )
                    db.add(page)
                page.width = float(prepared.width)
                page.height = float(prepared.height)
                page.rendered_image_key = image_key
                page.raw_text = text_layer
                page.normalized_text = "\n".join(line.strip() for line in text_layer.splitlines() if line.strip())
                page.parse_status = "PARSED"
                page.parse_channel = "VISUAL_V2_RENDERED"
                metadata = _json_loads(page.metadata_json, {})
                metadata["visual_parse_v2_render"] = {
                    "image_object_key": image_key,
                    "width": prepared.width,
                    "height": prepared.height,
                    "image_width": prepared.width,
                    "image_height": prepared.height,
                    "image_bytes": prepared.image_bytes,
                    "format": prepared.format,
                    "quality": prepared.quality,
                    "dpi": self.render_dpi,
                    "render_dpi": self.render_dpi,
                    "max_side": prepared.max_side,
                    "source_pixmap_width": pixmap.width,
                    "source_pixmap_height": pixmap.height,
                    "bbox_coordinate_system": "NORMALIZED",
                }
                page.metadata_json = _json_dumps(metadata)
                rendered.append(page)
                await db.flush()
                if progress_callback:
                    await progress_callback(page_number, pdf_doc.page_count)
            document.page_count = pdf_doc.page_count
            await db.flush()
            return rendered
        finally:
            pdf_doc.close()
