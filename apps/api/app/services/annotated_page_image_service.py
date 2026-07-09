"""Build annotated page images for image-to-knowledge binding."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage
from app.models.question import QuestionGenerationTask
from app.models.source_document_image import SourceDocumentImageOccurrence
from app.services.image_binding_candidate_service import ImageBindingCandidate, json_loads
from app.services.storage_service import get_object, put_object


@dataclass(slots=True)
class AnnotatedPageImage:
    content: bytes
    content_type: str
    width: int
    height: int
    image_label_map: dict[str, dict[str, Any]]
    knowledge_block_label_map: dict[str, dict[str, Any]]
    debug_storage_key: str | None = None


class AnnotatedPageImageService:
    """Draw visible IMG_x and KB_x labels on rendered PDF page images."""

    async def build_for_page(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        task: QuestionGenerationTask,
        page: DocumentPage,
        occurrences: dict[str, SourceDocumentImageOccurrence],
        knowledge_blocks: dict[str, DocumentKnowledgeBlock],
        candidates: list[ImageBindingCandidate],
    ) -> AnnotatedPageImage:
        if not page.rendered_image_key:
            raise ValueError(f"rendered page image missing for page {page.page_number}")
        original = await get_object(page.rendered_image_key)
        image = Image.open(io.BytesIO(original)).convert("RGB")
        draw = ImageDraw.Draw(image)
        font = self._font()
        width, height = image.size

        unique_occurrences: list[SourceDocumentImageOccurrence] = []
        seen_occurrence_ids: set[str] = set()
        for candidate in candidates:
            occurrence = occurrences.get(candidate.image_occurrence_id)
            if occurrence and occurrence.id not in seen_occurrence_ids:
                unique_occurrences.append(occurrence)
                seen_occurrence_ids.add(occurrence.id)

        unique_blocks: list[DocumentKnowledgeBlock] = []
        seen_block_ids: set[str] = set()
        for candidate in candidates:
            block = knowledge_blocks.get(candidate.knowledge_block_id)
            if block and block.id not in seen_block_ids:
                unique_blocks.append(block)
                seen_block_ids.add(block.id)

        image_label_map: dict[str, dict[str, Any]] = {}
        for index, occurrence in enumerate(unique_occurrences, start=1):
            label = f"IMG_{index}"
            bbox_norm = json_loads(occurrence.bbox_norm_json, [])
            pixel_bbox = self._to_pixel_bbox(bbox_norm, width, height)
            self._draw_box(draw, pixel_bbox, label, outline=(220, 70, 50), fill=(220, 70, 50), font=font)
            image_label_map[label] = {
                "image_asset_id": occurrence.image_asset_id,
                "image_occurrence_id": occurrence.id,
                "page_number": occurrence.page_number,
                "bbox_norm": bbox_norm,
            }

        knowledge_block_label_map: dict[str, dict[str, Any]] = {}
        for index, block in enumerate(unique_blocks, start=1):
            label = f"KB_{index}"
            bbox_norm = json_loads(block.bbox_json, [])
            pixel_bbox = self._to_pixel_bbox(bbox_norm, width, height)
            self._draw_box(draw, pixel_bbox, label, outline=(45, 110, 220), fill=(45, 110, 220), font=font)
            knowledge_block_label_map[label] = {
                "knowledge_block_id": block.id,
                "page_number": block.page_number,
                "bbox": bbox_norm,
                "text": block.source_text,
                "inspection_object": block.inspection_object,
                "inspection_action": block.inspection_action,
                "standard": block.standard,
            }

        buffer = io.BytesIO()
        image_format = str(settings.IMAGE_BINDING_DEBUG_IMAGE_FORMAT or "jpeg").lower()
        pil_format = "JPEG" if image_format in {"jpg", "jpeg"} else "PNG"
        if pil_format == "JPEG":
            image.save(buffer, format=pil_format, quality=88)
        else:
            image.save(buffer, format=pil_format)
        content = buffer.getvalue()
        content_type = "image/jpeg" if pil_format == "JPEG" else "image/png"
        debug_key = None
        if settings.IMAGE_BINDING_SAVE_DEBUG_IMAGES:
            ext = "jpg" if pil_format == "JPEG" else "png"
            debug_key = (
                f"question-generation/{tenant_id}/{task.id}/documents/{page.document_id}/"
                f"image-bindings/debug/page_{page.page_number:03d}.{ext}"
            )
            await put_object(debug_key, content, content_type)
        return AnnotatedPageImage(
            content=content,
            content_type=content_type,
            width=width,
            height=height,
            image_label_map=image_label_map,
            knowledge_block_label_map=knowledge_block_label_map,
            debug_storage_key=debug_key,
        )

    def _font(self) -> ImageFont.ImageFont:
        try:
            return ImageFont.truetype("arial.ttf", size=18)
        except OSError:
            return ImageFont.load_default()

    def _to_pixel_bbox(self, bbox: Any, width: int, height: int) -> tuple[int, int, int, int]:
        if not isinstance(bbox, list) or len(bbox) != 4:
            return (1, 1, max(2, width - 2), max(2, height - 2))
        x1, y1, x2, y2 = [float(item) for item in bbox]
        return (
            int(max(0, min(1, x1)) * width),
            int(max(0, min(1, y1)) * height),
            int(max(0, min(1, x2)) * width),
            int(max(0, min(1, y2)) * height),
        )

    def _draw_box(
        self,
        draw: ImageDraw.ImageDraw,
        bbox: tuple[int, int, int, int],
        label: str,
        *,
        outline: tuple[int, int, int],
        fill: tuple[int, int, int],
        font: ImageFont.ImageFont,
    ) -> None:
        x1, y1, x2, y2 = bbox
        draw.rectangle((x1, y1, x2, y2), outline=outline, width=4)
        text_bbox = draw.textbbox((0, 0), label, font=font)
        text_width = text_bbox[2] - text_bbox[0] + 10
        text_height = text_bbox[3] - text_bbox[1] + 8
        label_y = max(0, y1 - text_height)
        draw.rectangle((x1, label_y, x1 + text_width, label_y + text_height), fill=fill)
        draw.text((x1 + 5, label_y + 4), label, fill=(255, 255, 255), font=font)
