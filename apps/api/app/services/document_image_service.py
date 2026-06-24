"""Channel A PDF embedded image extraction service."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.content import Document
from app.models.document_image import DocumentImageAsset, DocumentPageExtraction
from app.models.identity import User
from app.services.storage_service import get_object, presigned_get_object, put_object

Image.MAX_IMAGE_PIXELS = settings.DOCUMENT_IMAGE_MAX_PIXELS


@dataclass(frozen=True)
class ImageExtractionLimits:
    min_width: int = 80
    min_height: int = 80
    min_area: int = 10_000
    min_display_area: float = 2_000
    min_short_edge: int = 60
    max_aspect_ratio: float = 12.0
    max_page_coverage: float = 0.92
    min_display_to_raw_ratio: float = 0.02


@dataclass(frozen=True)
class ImageCandidate:
    xref: int
    page_number: int
    bbox: tuple[float, float, float, float]
    raw: bytes
    extension: str
    width: int
    height: int
    sha256: str
    perceptual_hash: str | None
    duplicate_ref_count: int


@dataclass(frozen=True)
class ExtractedContext:
    section_title: str | None
    nearby_text: str | None


@dataclass(frozen=True)
class LayoutBox:
    label: str
    confidence: float
    pixel_bbox: tuple[int, int, int, int]
    pdf_bbox: tuple[float, float, float, float]
    model_name: str = "pil-non-white-layout"
    model_version: str = "1"


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _normalize_extension(extension: str | None) -> str:
    ext = (extension or "bin").lower().lstrip(".")
    if ext == "jpg":
        return "jpeg"
    if ext not in {"jpeg", "png", "webp", "bmp", "tiff"}:
        return "png"
    return ext


def perceptual_hash(content: bytes) -> str | None:
    try:
        with Image.open(BytesIO(content)) as image:
            image = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
            pixels = list(image.getdata())
    except (UnidentifiedImageError, OSError):
        return None
    bits = []
    for row in range(8):
        start = row * 9
        for col in range(8):
            bits.append(1 if pixels[start + col] > pixels[start + col + 1] else 0)
    value = 0
    for bit in bits:
        value = (value << 1) | bit
    return f"{value:016x}"


def _raw_size(content: bytes, fallback_width: int, fallback_height: int) -> tuple[int, int]:
    try:
        with Image.open(BytesIO(content)) as image:
            return image.width, image.height
    except (UnidentifiedImageError, OSError):
        return fallback_width, fallback_height


def filter_image_candidate(
    *,
    width: int,
    height: int,
    bbox: tuple[float, float, float, float],
    page_width: float,
    page_height: float,
    limits: ImageExtractionLimits | None = None,
) -> tuple[bool, str | None]:
    limits = limits or ImageExtractionLimits()
    if width < limits.min_width or height < limits.min_height:
        return False, "raw_dimension_too_small"
    area = width * height
    if area < limits.min_area:
        return False, "raw_area_too_small"
    short_edge = min(width, height)
    if short_edge < limits.min_short_edge:
        return False, "short_edge_too_small"
    aspect_ratio = max(width / max(height, 1), height / max(width, 1))
    if aspect_ratio > limits.max_aspect_ratio:
        return False, "aspect_ratio_too_large"

    x0, y0, x1, y1 = bbox
    display_width = max(0.0, x1 - x0)
    display_height = max(0.0, y1 - y0)
    display_area = display_width * display_height
    if display_area < limits.min_display_area:
        return False, "display_area_too_small"
    page_area = max(page_width * page_height, 1.0)
    if display_area / page_area > limits.max_page_coverage:
        return False, "nearly_whole_page"
    if min(display_width, display_height) <= 8:
        return False, "slim_text_strip"
    if display_area / max(area, 1) < limits.min_display_to_raw_ratio:
        return False, "decorative_or_tiny_display"
    return True, None


def _clean_text(text: str) -> str:
    return " ".join(text.replace("\n", " ").split())


def _is_noise_text(text: str) -> bool:
    cleaned = _clean_text(text)
    if not cleaned:
        return True
    lowered = cleaned.lower()
    if lowered in {"page", "version"}:
        return True
    if len(cleaned) > 120 and any(key in cleaned for key in ("有限公司", "文件编号", "受控状态", "版本")):
        return True
    return False


def associate_nearby_text(page: Any, bbox: tuple[float, float, float, float]) -> ExtractedContext:
    x0, y0, x1, y1 = bbox
    blocks = []
    for block in page.get_text("blocks"):
        if len(block) < 5:
            continue
        bx0, by0, bx1, by1, text = block[:5]
        cleaned = _clean_text(str(text))
        if _is_noise_text(cleaned):
            continue
        blocks.append((float(bx0), float(by0), float(bx1), float(by1), cleaned))

    above = [b for b in blocks if b[3] <= y0 and (b[2] >= x0 - 50 and b[0] <= x1 + 50)]
    above.sort(key=lambda b: (y0 - b[3], abs(((b[0] + b[2]) / 2) - ((x0 + x1) / 2))))
    section_title = above[0][4][:500] if above else None

    vertical_margin = max(24.0, (y1 - y0) * 0.25)
    nearby = []
    for block in blocks:
        bx0, by0, bx1, by1, text = block
        overlaps_vertical = by1 >= y0 - vertical_margin and by0 <= y1 + vertical_margin
        close_below = by0 >= y1 and by0 - y1 <= 90
        close_above = by1 <= y0 and y0 - by1 <= 90
        intersects_horizontal = bx1 >= x0 - 140 and bx0 <= x1 + 140
        if (overlaps_vertical or close_below or close_above) and intersects_horizontal:
            nearby.append((by0, bx0, text))
    nearby.sort(key=lambda item: (item[0], item[1]))
    unique_texts = []
    for _, _, text in nearby:
        if text == section_title:
            continue
        if text not in unique_texts:
            unique_texts.append(text)
    return ExtractedContext(section_title=section_title, nearby_text="\n".join(unique_texts)[:2000] or None)


def _thumbnail_jpeg(raw: bytes) -> bytes:
    with Image.open(BytesIO(raw)) as image:
        image.thumbnail((360, 360), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.convert("RGB").save(output, format="JPEG", quality=85, optimize=True)
        return output.getvalue()


def _thumbnail_jpeg_from_image(image: Image.Image) -> bytes:
    image = image.copy()
    image.thumbnail((360, 360), Image.Resampling.LANCZOS)
    output = BytesIO()
    image.convert("RGB").save(output, format="JPEG", quality=85, optimize=True)
    return output.getvalue()


def _render_context_png(page: Any, bbox: tuple[float, float, float, float]) -> bytes:
    import fitz

    x0, y0, x1, y1 = bbox
    padding_x = max(40.0, (x1 - x0) * 0.35)
    padding_y = max(40.0, (y1 - y0) * 0.45)
    page_rect = page.rect
    clip = fitz.Rect(
        max(page_rect.x0, x0 - padding_x),
        max(page_rect.y0, y0 - padding_y),
        min(page_rect.x1, x1 + padding_x),
        min(page_rect.y1, y1 + padding_y),
    )
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, annots=False, alpha=False)
    return pixmap.tobytes("png")


def validate_normalized_bbox(bbox: dict[str, float]) -> tuple[float, float, float, float]:
    required = ("x", "y", "width", "height")
    values = []
    for key in required:
        value = bbox.get(key)
        if not isinstance(value, int | float):
            raise ValueError(f"{key} 必须是数字")
        values.append(float(value))
    x, y, width, height = values
    if x < 0 or y < 0 or width <= 0 or height <= 0:
        raise ValueError("坐标必须位于 0 到 1 范围内，宽高必须大于 0")
    if x + width > 1 or y + height > 1:
        raise ValueError("裁剪框不能超出页面范围")
    if width * height < 0.0005:
        raise ValueError("裁剪区域过小")
    return x, y, width, height


def normalized_to_pdf_bbox(page: Any, bbox: dict[str, float]) -> tuple[float, float, float, float]:
    x, y, width, height = validate_normalized_bbox(bbox)
    rect = page.rect
    x0 = float(rect.x0 + x * rect.width)
    y0 = float(rect.y0 + y * rect.height)
    x1 = float(x0 + width * rect.width)
    y1 = float(y0 + height * rect.height)
    return x0, y0, x1, y1


def _render_crop_png(page: Any, bbox: tuple[float, float, float, float]) -> tuple[bytes, int, int]:
    import fitz

    clip = fitz.Rect(*bbox)
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=clip, annots=False, alpha=False)
    return pixmap.tobytes("png"), pixmap.width, pixmap.height


def _render_page_image(page: Any, dpi: int | None = None) -> tuple[bytes, Image.Image, tuple[float, float]]:
    import fitz

    dpi = max(180, min(300, dpi or settings.DOCUMENT_IMAGE_RENDER_DPI))
    zoom = dpi / 72
    pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=False, alpha=False)
    if pixmap.width * pixmap.height > settings.DOCUMENT_IMAGE_MAX_PIXELS:
        raise ValueError("页面渲染像素超过限制")
    content = pixmap.tobytes("png")
    image = Image.open(BytesIO(content)).convert("RGB")
    return content, image, (float(page.rect.width) / image.width, float(page.rect.height) / image.height)


def _pixel_bbox_to_pdf(
    pixel_bbox: tuple[int, int, int, int],
    scale: tuple[float, float],
) -> tuple[float, float, float, float]:
    sx, sy = scale
    x0, y0, x1, y1 = pixel_bbox
    return x0 * sx, y0 * sy, x1 * sx, y1 * sy


def _detect_main_layout_box(page_image: Image.Image, scale: tuple[float, float]) -> LayoutBox | None:
    gray = ImageOps.grayscale(page_image)
    mask = gray.point(lambda value: 255 if value < 245 else 0)
    bbox = mask.getbbox()
    if bbox is None:
        return None
    x0, y0, x1, y1 = bbox
    padding = max(8, int(min(page_image.width, page_image.height) * 0.015))
    x0 = max(0, x0 - padding)
    y0 = max(0, y0 - padding)
    x1 = min(page_image.width, x1 + padding)
    y1 = min(page_image.height, y1 + padding)
    width = x1 - x0
    height = y1 - y0
    if width < 80 or height < 80:
        return None
    coverage = (width * height) / max(page_image.width * page_image.height, 1)
    if coverage > 0.96:
        margin_x = int(page_image.width * 0.06)
        margin_y = int(page_image.height * 0.08)
        x0, y0, x1, y1 = margin_x, margin_y, page_image.width - margin_x, page_image.height - margin_y
    pixel_bbox = (x0, y0, x1, y1)
    return LayoutBox(label="IMAGE", confidence=0.72, pixel_bbox=pixel_bbox, pdf_bbox=_pixel_bbox_to_pdf(pixel_bbox, scale))


def _ocr_page_text(page_image: Image.Image, *, enabled: bool = True) -> tuple[str | None, float | None, str | None]:
    if not enabled:
        return None, None, None
    try:
        import pytesseract

        text = pytesseract.image_to_string(page_image, lang="chi_sim+eng", config="--psm 6")
    except Exception as exc:
        return None, None, f"OCR_FAILED: {exc}"
    cleaned = _clean_text(text)
    if not cleaned:
        return None, None, None
    return cleaned[:2000], 0.6, None


def _split_ocr_context(text: str | None) -> ExtractedContext:
    if not text:
        return ExtractedContext(section_title=None, nearby_text=None)
    parts = [part.strip() for part in re_split_context(text) if part.strip()]
    if not parts:
        return ExtractedContext(section_title=None, nearby_text=None)
    title = parts[0][:500]
    nearby = "\n".join(parts[1:])[:2000] if len(parts) > 1 else text[:2000]
    return ExtractedContext(section_title=title, nearby_text=nearby or None)


def re_split_context(text: str) -> list[str]:
    return [part for part in text.replace("。", "\n").replace("；", "\n").splitlines()]


def _candidate_from_pdf(pdf_doc: Any, page: Any, page_number: int, xref: int, rect: Any, ref_count: int) -> ImageCandidate:
    extracted = pdf_doc.extract_image(xref)
    raw = extracted["image"]
    extension = _normalize_extension(extracted.get("ext"))
    width, height = _raw_size(raw, int(extracted.get("width") or 0), int(extracted.get("height") or 0))
    bbox = (float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1))
    return ImageCandidate(
        xref=xref,
        page_number=page_number,
        bbox=bbox,
        raw=raw,
        extension=extension,
        width=width,
        height=height,
        sha256=_sha256(raw),
        perceptual_hash=perceptual_hash(raw),
        duplicate_ref_count=ref_count,
    )


async def _create_layout_detection_asset(
    db: AsyncSession,
    *,
    document: Document,
    page: Any,
    page_number: int,
    image_index: int,
    page_image: Image.Image,
    page_png: bytes,
    layout_box: LayoutBox,
    ocr_context: ExtractedContext,
    ocr_warning: str | None,
) -> DocumentImageAsset:
    from app.models.base import gen_uuid

    asset_id = gen_uuid()
    x0, y0, x1, y1 = layout_box.pixel_bbox
    crop = page_image.crop((x0, y0, x1, y1)).convert("RGB")
    raw_output = BytesIO()
    crop.save(raw_output, format="JPEG", quality=91, optimize=True)
    raw = raw_output.getvalue()
    context = _render_context_png(page, layout_box.pdf_bbox)
    thumbnail = _thumbnail_jpeg_from_image(crop)
    raw_key = f"documents/{document.id}/assets/{asset_id}/raw.jpg"
    context_key = f"documents/{document.id}/assets/{asset_id}/context.png"
    thumbnail_key = f"documents/{document.id}/assets/{asset_id}/thumbnail.jpg"
    page_key = f"documents/{document.id}/pages/page_{page_number}.png"
    await put_object(page_key, page_png, "image/png")
    await put_object(raw_key, raw, "image/jpeg")
    await put_object(context_key, context, "image/png")
    await put_object(thumbnail_key, thumbnail, "image/jpeg")
    metadata = {
        "layout_box": {
            "label": layout_box.label,
            "confidence": layout_box.confidence,
            "pixel_bbox": list(layout_box.pixel_bbox),
            "pdf_bbox": [round(value, 2) for value in layout_box.pdf_bbox],
            "model_name": layout_box.model_name,
            "model_version": layout_box.model_version,
        },
        "page_render_object_key": page_key,
        "ocr_warning": ocr_warning,
        "route": "CHANNEL_B",
    }
    asset = DocumentImageAsset(
        id=asset_id,
        tenant_id=document.tenant_id,
        document_id=document.id,
        page_number=page_number,
        image_index=image_index,
        extraction_method="LAYOUT_DETECTION",
        section_title=ocr_context.section_title,
        nearby_text=ocr_context.nearby_text,
        bbox_pdf=json.dumps([round(v, 2) for v in layout_box.pdf_bbox]),
        raw_object_key=raw_key,
        context_object_key=context_key,
        thumbnail_object_key=thumbnail_key,
        width=crop.width,
        height=crop.height,
        sha256=_sha256(raw),
        perceptual_hash=perceptual_hash(raw),
        detection_confidence=layout_box.confidence,
        review_status="PENDING",
        model_metadata=json.dumps(metadata, ensure_ascii=False),
    )
    db.add(asset)
    await db.flush()
    return asset


async def _page_record(
    db: AsyncSession,
    *,
    tenant_id: str,
    document_id: str,
    page_number: int,
) -> DocumentPageExtraction:
    existing = await db.scalar(
        select(DocumentPageExtraction).where(
            DocumentPageExtraction.document_id == document_id,
            DocumentPageExtraction.page_number == page_number,
        )
    )
    if existing:
        return existing
    record = DocumentPageExtraction(
        tenant_id=tenant_id,
        document_id=document_id,
        page_number=page_number,
        route="CHANNEL_A",
        status="PENDING",
    )
    db.add(record)
    await db.flush()
    return record


async def _existing_assets(db: AsyncSession, document_id: str) -> list[DocumentImageAsset]:
    return (
        await db.scalars(
            select(DocumentImageAsset)
            .where(DocumentImageAsset.document_id == document_id, DocumentImageAsset.deleted_at.is_(None))
            .order_by(DocumentImageAsset.page_number, DocumentImageAsset.image_index)
        )
    ).all()


async def extract_document_images(
    db: AsyncSession,
    *,
    document: Document,
    user: User,
    force: bool = False,
) -> dict[str, Any]:
    if document.file_type.lower() != "pdf":
        raise HTTPException(status_code=400, detail="当前阶段仅支持 PDF 内嵌图片提取")

    existing = await _existing_assets(db, document.id)
    if existing and not force:
        return await document_image_summary(db, document.id)

    if force:
        for asset in existing:
            asset.deleted_at = datetime.now(UTC)

    try:
        import fitz
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="服务端未安装 PyMuPDF，无法提取 PDF 内嵌图片") from exc

    pdf_bytes = await get_object(document.storage_key)
    await put_object(f"documents/{document.id}/source/original.pdf", pdf_bytes, "application/pdf")

    try:
        pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"PDF 无法打开或已损坏: {exc}") from exc
    if pdf_doc.is_encrypted:
        pdf_doc.close()
        raise HTTPException(status_code=422, detail="PDF 已加密，无法提取图片")
    if pdf_doc.page_count > settings.DOCUMENT_IMAGE_MAX_PAGES:
        page_count = pdf_doc.page_count
        pdf_doc.close()
        raise HTTPException(status_code=413, detail=f"PDF 页数 {page_count} 超过限制 {settings.DOCUMENT_IMAGE_MAX_PAGES}")

    accepted_total = 0
    duplicate_hashes: dict[str, str] = {
        asset.sha256: asset.id for asset in await _existing_assets(db, document.id) if asset.deleted_at is None
    }
    try:
        document.page_count = max(document.page_count or 0, pdf_doc.page_count)
        for page_index in range(pdf_doc.page_count):
            page_number = page_index + 1
            page_record = await _page_record(
                db, tenant_id=document.tenant_id, document_id=document.id, page_number=page_number
            )
            page_record.status = "RUNNING"
            page_record.error_message = None
            try:
                page = pdf_doc.load_page(page_index)
                xref_to_rects: dict[int, list[Any]] = {}
                for image in page.get_images(full=True):
                    xref = int(image[0])
                    rects = page.get_image_rects(xref)
                    if rects:
                        xref_to_rects.setdefault(xref, []).extend(rects)
                page_record.embedded_image_count = len(xref_to_rects)
                existing_page_indices = [
                    asset.image_index
                    for asset in existing
                    if asset.page_number == page_number and asset.extraction_method == "EMBEDDED"
                ]
                image_index = max(existing_page_indices, default=0) if force else 0
                accepted_on_page = 0
                has_whole_page_visual = False
                for xref, rects in xref_to_rects.items():
                    rect = rects[0]
                    candidate = _candidate_from_pdf(pdf_doc, page, page_number, xref, rect, len(rects))
                    accepted, reason = filter_image_candidate(
                        width=candidate.width,
                        height=candidate.height,
                        bbox=candidate.bbox,
                        page_width=float(page.rect.width),
                        page_height=float(page.rect.height),
                    )
                    if not accepted:
                        if reason == "nearly_whole_page":
                            has_whole_page_visual = True
                        continue
                    if candidate.sha256 in duplicate_hashes and not force:
                        continue
                    image_index += 1
                    asset_id = None
                    while asset_id is None:
                        from app.models.base import gen_uuid

                        asset_id = gen_uuid()
                    raw_key = f"documents/{document.id}/assets/{asset_id}/raw.{candidate.extension}"
                    context_key = f"documents/{document.id}/assets/{asset_id}/context.png"
                    thumbnail_key = f"documents/{document.id}/assets/{asset_id}/thumbnail.jpg"
                    context = associate_nearby_text(page, candidate.bbox)
                    model_metadata = {
                        "xref": candidate.xref,
                        "duplicate_ref_count": candidate.duplicate_ref_count,
                        "filter_reason": reason,
                    }
                    asset = DocumentImageAsset(
                        id=asset_id,
                        tenant_id=document.tenant_id,
                        document_id=document.id,
                        page_number=page_number,
                        image_index=image_index,
                        extraction_method="EMBEDDED",
                        section_title=context.section_title,
                        nearby_text=context.nearby_text,
                        bbox_pdf=json.dumps([round(v, 2) for v in candidate.bbox]),
                        raw_object_key=raw_key,
                        context_object_key=context_key,
                        thumbnail_object_key=thumbnail_key,
                        width=candidate.width,
                        height=candidate.height,
                        sha256=candidate.sha256,
                        perceptual_hash=candidate.perceptual_hash,
                        detection_confidence=1.0,
                        review_status="PENDING",
                        model_metadata=json.dumps(model_metadata, ensure_ascii=False),
                    )
                    db.add(asset)
                    await put_object(raw_key, candidate.raw, f"image/{candidate.extension}")
                    await put_object(context_key, _render_context_png(page, candidate.bbox), "image/png")
                    await put_object(thumbnail_key, _thumbnail_jpeg(candidate.raw), "image/jpeg")
                    duplicate_hashes[candidate.sha256] = asset_id
                    accepted_on_page += 1
                    accepted_total += 1
                if accepted_on_page:
                    page_record.route = "CHANNEL_A"
                    page_record.accepted_image_count = accepted_on_page
                    page_record.status = "SUCCEEDED"
                else:
                    page_text = _clean_text(page.get_text("text") or "")
                    page_png, page_image, scale = _render_page_image(page)
                    layout_box = _detect_main_layout_box(page_image, scale)
                    if layout_box and (has_whole_page_visual or not page_text):
                        ocr_text, ocr_confidence, ocr_warning = _ocr_page_text(page_image, enabled=not page_text)
                        context = associate_nearby_text(page, layout_box.pdf_bbox) if page_text else _split_ocr_context(ocr_text)
                        image_index += 1
                        asset = await _create_layout_detection_asset(
                            db,
                            document=document,
                            page=page,
                            page_number=page_number,
                            image_index=image_index,
                            page_image=page_image,
                            page_png=page_png,
                            layout_box=layout_box,
                            ocr_context=context,
                            ocr_warning=ocr_warning,
                        )
                        if ocr_confidence is not None:
                            metadata = json.loads(asset.model_metadata or "{}")
                            metadata["ocr_confidence"] = ocr_confidence
                            asset.model_metadata = json.dumps(metadata, ensure_ascii=False)
                        duplicate_hashes[asset.sha256] = asset.id
                        accepted_on_page = 1
                        accepted_total += 1
                        page_record.route = "CHANNEL_B"
                        page_record.accepted_image_count = accepted_on_page
                        page_record.status = "SUCCEEDED"
                    else:
                        page_record.route = "EMPTY"
                        page_record.accepted_image_count = 0
                        page_record.status = "EMPTY"
            except Exception as exc:
                page_record.route = "FAILED"
                page_record.status = "FAILED"
                page_record.error_message = str(exc)[:2000]
        await db.flush()
    finally:
        pdf_doc.close()

    summary = await document_image_summary(db, document.id)
    summary["accepted_total"] = accepted_total
    return summary


async def document_image_summary(db: AsyncSession, document_id: str) -> dict[str, Any]:
    pages = (
        await db.scalars(
            select(DocumentPageExtraction)
            .where(DocumentPageExtraction.document_id == document_id)
            .order_by(DocumentPageExtraction.page_number)
        )
    ).all()
    assets = await _existing_assets(db, document_id)
    route_counts = {
        "CHANNEL_A": sum(1 for page in pages if page.route == "CHANNEL_A" and page.status == "SUCCEEDED"),
        "CHANNEL_B": sum(1 for page in pages if page.route == "CHANNEL_B" and page.status == "SUCCEEDED"),
        "EMPTY": sum(1 for page in pages if page.status == "EMPTY"),
        "FAILED": sum(1 for page in pages if page.status == "FAILED"),
    }
    return {
        "document_id": document_id,
        "page_count": len(pages),
        "embedded_image_count": sum(page.embedded_image_count for page in pages),
        "accepted_image_count": len(assets),
        "approved_image_count": sum(1 for asset in assets if asset.review_status == "APPROVED"),
        "route_counts": route_counts,
        "pages": [page_extraction_out(page) for page in pages],
        "assets": [await image_asset_out(asset) for asset in assets],
    }


async def render_document_page_preview(
    *,
    document: Document,
    page_number: int,
    force: bool = False,
) -> dict[str, Any]:
    if page_number < 1:
        raise HTTPException(status_code=422, detail="页码必须从 1 开始")
    try:
        import fitz
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="服务端未安装 PyMuPDF，无法渲染 PDF 页面") from exc

    pdf_bytes = await get_object(document.storage_key)
    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_number > pdf_doc.page_count:
            raise HTTPException(status_code=404, detail="页面不存在")
        page = pdf_doc.load_page(page_number - 1)
        key = f"documents/{document.id}/pages/{page_number}/preview.png"
        if force:
            await put_object(key, b"", "image/png")
        zoom = max(180, min(300, settings.DOCUMENT_IMAGE_RENDER_DPI)) / 72
        pixmap = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), annots=False, alpha=False)
        if pixmap.width * pixmap.height > settings.DOCUMENT_IMAGE_MAX_PIXELS:
            raise HTTPException(status_code=413, detail="页面预览像素超过限制")
        content = pixmap.tobytes("png")
        await put_object(key, content, "image/png")
        return {
            "document_id": document.id,
            "page_number": page_number,
            "object_key": key,
            "url": await presigned_get_object(key),
            "pdf_width": float(page.rect.width),
            "pdf_height": float(page.rect.height),
            "pixel_width": pixmap.width,
            "pixel_height": pixmap.height,
        }
    finally:
        pdf_doc.close()


async def update_image_asset_metadata(
    db: AsyncSession,
    *,
    asset: DocumentImageAsset,
    section_title: str | None = None,
    nearby_text: str | None = None,
) -> DocumentImageAsset:
    if section_title is not None:
        asset.section_title = section_title.strip()[:500] or None
    if nearby_text is not None:
        asset.nearby_text = nearby_text.strip()[:2000] or None
    await db.flush()
    await db.refresh(asset)
    return asset


async def set_image_asset_review_status(
    db: AsyncSession,
    *,
    asset: DocumentImageAsset,
    status: str,
    user_id: str,
) -> DocumentImageAsset:
    if status not in {"APPROVED", "REJECTED"}:
        raise ValueError("审核状态不合法")
    asset.review_status = status
    asset.reviewed_by = user_id
    asset.reviewed_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(asset)
    return asset


async def delete_image_asset(db: AsyncSession, *, asset: DocumentImageAsset) -> DocumentImageAsset:
    from app.services.storage_service import remove_object

    for key in [asset.raw_object_key, asset.context_object_key, asset.thumbnail_object_key]:
        await remove_object(key)
    asset.review_status = "DELETED"
    asset.deleted_at = datetime.now(UTC)
    await db.flush()
    await db.refresh(asset)
    return asset


async def rebuild_image_asset_derivatives(
    db: AsyncSession,
    *,
    document: Document,
    asset: DocumentImageAsset,
) -> DocumentImageAsset:
    try:
        import fitz
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="服务端未安装 PyMuPDF，无法重建图片资源") from exc
    pdf_bytes = await get_object(document.storage_key)
    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        page = pdf_doc.load_page(asset.page_number - 1)
        bbox = tuple(float(value) for value in json.loads(asset.bbox_pdf))
        await put_object(asset.context_object_key, _render_context_png(page, bbox), "image/png")
        raw = await get_object(asset.raw_object_key)
        await put_object(asset.thumbnail_object_key, _thumbnail_jpeg(raw), "image/jpeg")
        await db.flush()
        await db.refresh(asset)
        return asset
    finally:
        pdf_doc.close()


async def create_manual_crop_asset(
    db: AsyncSession,
    *,
    document: Document,
    page_number: int,
    normalized_bbox: dict[str, float],
    section_title: str | None = None,
    nearby_text: str | None = None,
) -> DocumentImageAsset:
    if page_number < 1:
        raise HTTPException(status_code=422, detail="页码必须从 1 开始")
    try:
        import fitz
    except ImportError as exc:
        raise HTTPException(status_code=500, detail="服务端未安装 PyMuPDF，无法裁剪 PDF 页面") from exc

    pdf_bytes = await get_object(document.storage_key)
    pdf_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        if page_number > pdf_doc.page_count:
            raise HTTPException(status_code=404, detail="页面不存在")
        page = pdf_doc.load_page(page_number - 1)
        bbox = normalized_to_pdf_bbox(page, normalized_bbox)
        raw, width, height = _render_crop_png(page, bbox)
        with Image.open(BytesIO(raw)) as image:
            thumbnail = _thumbnail_jpeg_from_image(image)
        context = _render_context_png(page, bbox)
        image_index = (
            await db.scalar(
                select(DocumentImageAsset.image_index)
                .where(DocumentImageAsset.document_id == document.id, DocumentImageAsset.page_number == page_number)
                .order_by(DocumentImageAsset.image_index.desc())
                .limit(1)
            )
        ) or 0
        from app.models.base import gen_uuid

        asset_id = gen_uuid()
        raw_key = f"documents/{document.id}/assets/{asset_id}/raw.png"
        context_key = f"documents/{document.id}/assets/{asset_id}/context.png"
        thumbnail_key = f"documents/{document.id}/assets/{asset_id}/thumbnail.jpg"
        asset = DocumentImageAsset(
            id=asset_id,
            tenant_id=document.tenant_id,
            document_id=document.id,
            page_number=page_number,
            image_index=image_index + 1,
            extraction_method="MANUAL_CROP",
            section_title=(section_title or "").strip()[:500] or None,
            nearby_text=(nearby_text or "").strip()[:2000] or None,
            bbox_pdf=json.dumps([round(v, 2) for v in bbox]),
            raw_object_key=raw_key,
            context_object_key=context_key,
            thumbnail_object_key=thumbnail_key,
            width=width,
            height=height,
            sha256=_sha256(raw),
            perceptual_hash=perceptual_hash(raw),
            detection_confidence=1.0,
            review_status="PENDING",
            model_metadata=json.dumps({"normalized_bbox": normalized_bbox}, ensure_ascii=False),
        )
        await put_object(raw_key, raw, "image/png")
        await put_object(context_key, context, "image/png")
        await put_object(thumbnail_key, thumbnail, "image/jpeg")
        db.add(asset)
        await db.flush()
        await db.refresh(asset)
        return asset
    finally:
        pdf_doc.close()


def page_extraction_out(page: DocumentPageExtraction) -> dict[str, Any]:
    return {
        "id": page.id,
        "document_id": page.document_id,
        "page_number": page.page_number,
        "route": page.route,
        "status": page.status,
        "embedded_image_count": page.embedded_image_count,
        "accepted_image_count": page.accepted_image_count,
        "error_message": page.error_message,
        "created_at": page.created_at,
        "updated_at": page.updated_at,
    }


async def image_asset_out(asset: DocumentImageAsset) -> dict[str, Any]:
    return {
        "id": asset.id,
        "document_id": asset.document_id,
        "page_number": asset.page_number,
        "image_index": asset.image_index,
        "extraction_method": asset.extraction_method,
        "section_title": asset.section_title,
        "nearby_text": asset.nearby_text,
        "bbox_pdf": json.loads(asset.bbox_pdf or "[]"),
        "width": asset.width,
        "height": asset.height,
        "sha256": asset.sha256,
        "perceptual_hash": asset.perceptual_hash,
        "detection_confidence": asset.detection_confidence,
        "review_status": asset.review_status,
        "raw_object_key": asset.raw_object_key,
        "context_object_key": asset.context_object_key,
        "thumbnail_object_key": asset.thumbnail_object_key,
        "raw_url": await presigned_get_object(asset.raw_object_key),
        "context_url": await presigned_get_object(asset.context_object_key),
        "thumbnail_url": await presigned_get_object(asset.thumbnail_object_key),
        "model_metadata": json.loads(asset.model_metadata or "{}"),
        "created_at": asset.created_at,
        "updated_at": asset.updated_at,
    }
