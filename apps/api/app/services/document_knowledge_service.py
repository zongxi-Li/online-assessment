"""Document parsing and atomic knowledge extraction for generation tasks."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Any
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentKnowledgePoint, DocumentPage, DocumentRegion, SourceDocument
from app.models.platform import FileRecord
from app.models.question import QuestionGenerationTask
from app.services.storage_service import get_object, presigned_get_object, put_object

DOCUMENT_TYPES = {"PDF", "DOCX", "IMAGE", "EXCEL"}
DOCUMENT_STATUSES = {"UPLOADED", "PARSING", "PARSED", "FAILED"}
KNOWLEDGE_POINT_STATUSES = {"AUTO_EXTRACTED", "CONFIRMED", "DISABLED"}
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
MAX_SOURCE_DOCUMENT_BYTES = settings.FILE_MAX_SIZE_MB * 1024 * 1024
EXCEL_MAX_SIZE_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class ValidatedUpload:
    content: bytes
    checksum: str
    document_type: str
    extension: str
    mime_type: str


def _json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def _json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _detect_upload_type(content: bytes, filename: str | None, content_type: str | None) -> tuple[str, str, str]:
    extension = Path(filename or "").suffix.lower().lstrip(".")
    mime_type = (content_type or "application/octet-stream").lower()
    if extension == "xls":
        raise ValueError("旧版 .xls 暂不支持，请另存为 .xlsx")
    if content.startswith(b"%PDF-"):
        detected = ("PDF", "pdf", "application/pdf")
    elif content.startswith(b"PK\x03\x04"):
        try:
            with ZipFile(BytesIO(content)) as archive:
                names = archive.namelist()
        except BadZipFile as exc:
            raise ValueError("Office 文件损坏或格式与扩展名不一致") from exc
        if any(name.startswith("word/") for name in names):
            detected = ("DOCX", "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        elif any(name == "xl/workbook.xml" or name.startswith("xl/") for name in names):
            detected = ("EXCEL", "xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        else:
            raise ValueError("仅支持 DOCX 和 XLSX 文档")
    elif content.startswith(b"\x89PNG\r\n\x1a\n"):
        detected = ("IMAGE", "png", "image/png")
    elif content.startswith(b"\xff\xd8\xff"):
        detected = ("IMAGE", "jpg", "image/jpeg")
    elif content.startswith(b"RIFF") and content[8:12] == b"WEBP":
        detected = ("IMAGE", "webp", "image/webp")
    else:
        raise ValueError("不支持或无法识别的文件内容")

    document_type, detected_extension, detected_mime = detected
    compatible_extensions = {detected_extension}
    if detected_extension == "jpg":
        compatible_extensions.add("jpeg")
    if extension and extension not in compatible_extensions:
        raise ValueError("文件扩展名与内容类型不一致")
    if (
        mime_type
        and mime_type not in {"application/octet-stream", detected_mime}
        and not (document_type == "IMAGE" and mime_type.startswith("image/") and extension in compatible_extensions)
    ):
        raise ValueError("文件 MIME 与内容类型不一致")
    return document_type, detected_extension, detected_mime


def validate_upload_content(content: bytes, filename: str | None, content_type: str | None) -> ValidatedUpload:
    if not content:
        raise ValueError("文件内容为空")
    if len(content) > MAX_SOURCE_DOCUMENT_BYTES:
        raise ValueError(f"文件不能超过 {settings.FILE_MAX_SIZE_MB} MB")
    document_type, extension, detected_mime = _detect_upload_type(content, filename, content_type)
    if document_type == "EXCEL" and len(content) > EXCEL_MAX_SIZE_BYTES:
        raise ValueError("Excel 文件不能超过 10 MB")
    if document_type == "IMAGE":
        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("图片损坏或格式与扩展名不一致") from exc
    return ValidatedUpload(
        content=content,
        checksum=hashlib.sha256(content).hexdigest(),
        document_type=document_type,
        extension=extension,
        mime_type=detected_mime,
    )


async def create_source_document(
    db: AsyncSession,
    *,
    task: QuestionGenerationTask,
    user_id: str,
    filename: str | None,
    content_type: str | None,
    content: bytes,
) -> SourceDocument:
    try:
        upload = await asyncio.to_thread(validate_upload_content, content, filename, content_type)
    except ValueError as exc:
        raise HTTPException(status_code=422 if "超过" not in str(exc) else 413, detail=str(exc)) from exc

    duplicate = await db.scalar(
        select(SourceDocument).where(
            SourceDocument.tenant_id == task.tenant_id,
            SourceDocument.generation_task_id == task.id,
            SourceDocument.checksum == upload.checksum,
            SourceDocument.deleted_at.is_(None),
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="该任务已上传内容相同的资料")

    storage_key = f"question-generation/{task.tenant_id}/{task.id}/sources/{uuid4()}.{upload.extension}"
    await put_object(storage_key, upload.content, upload.mime_type)
    document = SourceDocument(
        tenant_id=task.tenant_id,
        generation_task_id=task.id,
        original_filename=filename or f"source.{upload.extension}",
        storage_key=storage_key,
        mime_type=upload.mime_type,
        file_size=len(upload.content),
        checksum=upload.checksum,
        document_type=upload.document_type,
        status="UPLOADED",
        created_by=user_id,
        metadata_json=_json_dumps({"upload": {"extension": upload.extension}}),
    )
    db.add(document)
    db.add(
        FileRecord(
            tenant_id=task.tenant_id,
            original_filename=document.original_filename,
            file_type=upload.extension,
            file_size=document.file_size,
            file_hash=document.checksum,
            storage_key=storage_key,
            mime_type=upload.mime_type,
            uploaded_by=user_id,
            purpose="question_generation_source",
        )
    )
    if task.status == "PENDING":
        task.stage = "uploaded"
    await db.flush()
    return document


async def _clear_parse_outputs(db: AsyncSession, document_id: str) -> None:
    await db.execute(delete(DocumentKnowledgePoint).where(DocumentKnowledgePoint.document_id == document_id))
    await db.execute(delete(DocumentRegion).where(DocumentRegion.document_id == document_id))
    await db.execute(delete(DocumentPage).where(DocumentPage.document_id == document_id))


def _normalized_bbox(
    bbox: tuple[float, float, float, float], page_width: float, page_height: float
) -> tuple[float, float, float, float]:
    x0, y0, x1, y1 = bbox
    return (
        max(0.0, min(1.0, x0 / max(page_width, 1.0))),
        max(0.0, min(1.0, y0 / max(page_height, 1.0))),
        max(0.0, min(1.0, (x1 - x0) / max(page_width, 1.0))),
        max(0.0, min(1.0, (y1 - y0) / max(page_height, 1.0))),
    )


async def _parse_pdf(db: AsyncSession, document: SourceDocument, content: bytes) -> int:
    try:
        import fitz
    except ImportError as exc:
        raise RuntimeError("服务端未安装 PyMuPDF，无法解析 PDF") from exc

    pdf_doc = fitz.open(stream=content, filetype="pdf")
    try:
        if pdf_doc.is_encrypted:
            raise RuntimeError("PDF 已加密，无法解析")
        if pdf_doc.page_count > settings.DOCUMENT_IMAGE_MAX_PAGES:
            raise RuntimeError(f"PDF 页数 {pdf_doc.page_count} 超过限制 {settings.DOCUMENT_IMAGE_MAX_PAGES}")
        for page_index in range(pdf_doc.page_count):
            page_number = page_index + 1
            page = pdf_doc.load_page(page_index)
            width = float(page.rect.width)
            height = float(page.rect.height)
            text_blocks = []
            for block in page.get_text("blocks"):
                if len(block) < 5:
                    continue
                x0, y0, x1, y1, text = block[:5]
                normalized = _normalize_text(str(text))
                if normalized:
                    text_blocks.append((float(x0), float(y0), float(x1), float(y1), normalized))
            raw_text = "\n".join(block[4] for block in text_blocks)
            images = []
            for image_index, image in enumerate(page.get_images(full=True), start=1):
                xref = int(image[0])
                rects = page.get_image_rects(xref)
                if not rects:
                    continue
                extracted = pdf_doc.extract_image(xref)
                raw = extracted.get("image")
                if not raw:
                    continue
                ext = (extracted.get("ext") or "png").lower()
                image_key = f"question-generation/{document.tenant_id}/{document.generation_task_id}/documents/{document.id}/images/p{page_number}-{image_index}.{ext}"
                await put_object(image_key, raw, f"image/{ext}")
                rect = rects[0]
                images.append((float(rect.x0), float(rect.y0), float(rect.x1), float(rect.y1), image_key, xref))

            rendered_key = None
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), annots=False, alpha=False)
            if pixmap.width * pixmap.height > settings.DOCUMENT_IMAGE_MAX_PIXELS:
                raise RuntimeError("页面渲染像素超过限制")
            rendered_key = (
                f"question-generation/{document.tenant_id}/{document.generation_task_id}/documents/{document.id}/pages/{page_number}.png"
            )
            await put_object(rendered_key, pixmap.tobytes("png"), "image/png")
            compact_text = "".join(raw_text.split())
            direct_usable = len(compact_text) >= 30 and len(text_blocks) >= 2
            parse_channel = "DIRECT" if direct_usable or images else "RENDERED"
            page_row = DocumentPage(
                tenant_id=document.tenant_id,
                document_id=document.id,
                page_number=page_number,
                width=width,
                height=height,
                rendered_image_key=rendered_key,
                raw_text=raw_text,
                normalized_text=_normalize_text(raw_text),
                parse_status="PARSED",
                parse_channel=parse_channel,
                metadata_json=_json_dumps(
                    {
                        "parser_name": "PyMuPDF",
                        "parse_channel": parse_channel,
                        "text_block_count": len(text_blocks),
                        "image_count": len(images),
                        "channel_reason": "text_blocks_or_images" if parse_channel == "DIRECT" else "low_text_density",
                    }
                ),
            )
            db.add(page_row)
            await db.flush()
            for sort_order, block in enumerate(text_blocks, start=1):
                x, y, w, h = _normalized_bbox(block[:4], width, height)
                db.add(
                    DocumentRegion(
                        tenant_id=document.tenant_id,
                        document_id=document.id,
                        page_id=page_row.id,
                        region_type="TEXT",
                        x=x,
                        y=y,
                        width=w,
                        height=h,
                        coordinate_system="PDF_NORMALIZED",
                        extracted_text=block[4],
                        sort_order=sort_order,
                    )
                )
            for image_order, item in enumerate(images, start=len(text_blocks) + 1):
                x, y, w, h = _normalized_bbox(item[:4], width, height)
                db.add(
                    DocumentRegion(
                        tenant_id=document.tenant_id,
                        document_id=document.id,
                        page_id=page_row.id,
                        region_type="IMAGE",
                        x=x,
                        y=y,
                        width=w,
                        height=h,
                        coordinate_system="PDF_NORMALIZED",
                        image_key=item[4],
                        sort_order=image_order,
                        metadata_json=_json_dumps({"xref": item[5]}),
                    )
                )
        return pdf_doc.page_count
    finally:
        pdf_doc.close()


async def _parse_docx(db: AsyncSession, document: SourceDocument, content: bytes) -> int:
    from docx import Document

    word_doc = Document(BytesIO(content))
    page_row = DocumentPage(
        tenant_id=document.tenant_id,
        document_id=document.id,
        page_number=1,
        raw_text="",
        normalized_text="",
        parse_status="PARSED",
        parse_channel="DIRECT",
        metadata_json=_json_dumps({"parser_name": "python-docx", "locatorType": "DOCX_DOCUMENT"}),
    )
    db.add(page_row)
    await db.flush()

    texts = []
    sort_order = 1
    for index, paragraph in enumerate(word_doc.paragraphs, start=1):
        text = _normalize_text(paragraph.text)
        if not text:
            continue
        texts.append(text)
        db.add(
            DocumentRegion(
                tenant_id=document.tenant_id,
                document_id=document.id,
                page_id=page_row.id,
                region_type="TEXT",
                x=0,
                y=0,
                width=1,
                height=1,
                coordinate_system="DOCX_LOGICAL",
                extracted_text=text,
                sort_order=sort_order,
                metadata_json=_json_dumps({"locatorType": "DOCX_PARAGRAPH", "paragraphIndex": index}),
            )
        )
        sort_order += 1
    for table_index, table in enumerate(word_doc.tables, start=1):
        rows = ["\t".join(_normalize_text(cell.text) for cell in row.cells) for row in table.rows]
        text = _normalize_text("\n".join(row for row in rows if row.strip()))
        if not text:
            continue
        texts.append(text)
        db.add(
            DocumentRegion(
                tenant_id=document.tenant_id,
                document_id=document.id,
                page_id=page_row.id,
                region_type="TABLE",
                x=0,
                y=0,
                width=1,
                height=1,
                coordinate_system="DOCX_LOGICAL",
                extracted_text=text,
                sort_order=sort_order,
                metadata_json=_json_dumps({"locatorType": "DOCX_TABLE", "tableIndex": table_index}),
            )
        )
        sort_order += 1
    image_index = 1
    for rel in word_doc.part.rels.values():
        if "image" not in rel.reltype:
            continue
        blob = rel.target_part.blob
        ext = Path(rel.target_part.partname).suffix.lower().lstrip(".") or "png"
        image_key = f"question-generation/{document.tenant_id}/{document.generation_task_id}/documents/{document.id}/docx-images/{image_index}.{ext}"
        await put_object(image_key, blob, f"image/{ext}")
        db.add(
            DocumentRegion(
                tenant_id=document.tenant_id,
                document_id=document.id,
                page_id=page_row.id,
                region_type="IMAGE",
                x=0,
                y=0,
                width=1,
                height=1,
                coordinate_system="DOCX_LOGICAL",
                image_key=image_key,
                sort_order=sort_order,
                metadata_json=_json_dumps({"locatorType": "DOCX_IMAGE", "imageIndex": image_index}),
            )
        )
        image_index += 1
        sort_order += 1
    page_row.raw_text = "\n".join(texts)
    page_row.normalized_text = _normalize_text(page_row.raw_text)
    return 1


async def _parse_image(db: AsyncSession, document: SourceDocument, content: bytes) -> int:
    with Image.open(BytesIO(content)) as image:
        width, height = image.width, image.height
    page_row = DocumentPage(
        tenant_id=document.tenant_id,
        document_id=document.id,
        page_number=1,
        width=float(width),
        height=float(height),
        rendered_image_key=document.storage_key,
        raw_text="",
        normalized_text="",
        parse_status="PARSED",
        parse_channel="RENDERED",
        metadata_json=_json_dumps(
            {
                "parser_name": "Pillow",
                "parse_channel": "RENDERED",
                "ocr": "not_available",
                "note": "图片资料本阶段不伪造 OCR 文本",
            }
        ),
    )
    db.add(page_row)
    await db.flush()
    db.add(
        DocumentRegion(
            tenant_id=document.tenant_id,
            document_id=document.id,
            page_id=page_row.id,
            region_type="IMAGE",
            x=0,
            y=0,
            width=1,
            height=1,
            coordinate_system="IMAGE_NORMALIZED",
            image_key=document.storage_key,
            sort_order=1,
            metadata_json=_json_dumps({"precision": "WHOLE_IMAGE"}),
        )
    )
    return 1


async def parse_source_document(db: AsyncSession, *, task: QuestionGenerationTask, document: SourceDocument) -> None:
    started_at = datetime.now(UTC)
    task.status = "PARSING"
    task.stage = "parsing"
    task.progress = 20
    document.status = "PARSING"
    document.error_message = None
    await db.flush()
    try:
        await _clear_parse_outputs(db, document.id)
        content = await get_object(document.storage_key)
        if document.document_type == "PDF":
            page_count = await _parse_pdf(db, document, content)
        elif document.document_type == "DOCX":
            page_count = await _parse_docx(db, document, content)
        elif document.document_type == "IMAGE":
            page_count = await _parse_image(db, document, content)
        elif document.document_type == "EXCEL":
            raise RuntimeError("Excel 资料请使用导入知识块端点")
        else:
            raise RuntimeError(f"不支持的资料类型: {document.document_type}")
        document.page_count = page_count
        document.status = "PARSED"
        metadata = _json_loads(document.metadata_json, {})
        metadata["last_parse"] = {
            "parser_version": "phase2-1",
            "started_at": started_at.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "status": "PARSED",
        }
        document.metadata_json = _json_dumps(metadata)
        task.status = "PENDING_REVIEW"
        task.progress = 60
        task.stage = "parsed"
        task.error_message = None
    except Exception as exc:
        document.status = "FAILED"
        document.error_message = str(exc)[:2000]
        task.status = "FAILED"
        task.stage = "parsing_failed"
        task.error_message = document.error_message
    finally:
        await db.flush()
        await db.refresh(document)
        await db.refresh(task)


_SPLIT_PATTERN = re.compile(r"[。；;\n]+|(?:，|,)(?=[^，,。；;\n]{2,30}(?:正确|顺畅|无|不得|禁止|应|需|必须|检查|确认|保持|达到))")
_NUMBER_REQUIREMENT = re.compile(
    r"(\d+(?:\.\d+)?\s*(?:次|times?|mm|cm|m|%|度|分钟|秒|小时|个|PCS|pcs))",
    re.IGNORECASE,
)


def _make_knowledge_item(text: str, *, category: str | None = None) -> dict[str, Any] | None:
    cleaned = _normalize_text(text).strip(" ，,。；;")
    if len(cleaned) < 4:
        return None
    match = _NUMBER_REQUIREMENT.search(cleaned)
    standard = match.group(1).replace(" ", "") if match else None
    status_words = [
        "正确",
        "顺畅",
        "无",
        "不得",
        "禁止",
        "应",
        "需",
        "必须",
        "合格",
        "完整",
        "一致",
        "平整",
        "correct",
        "smooth",
        "no ",
        "must",
        "should",
        "required",
    ]
    lowered = cleaned.lower()
    if not standard and not any(word in lowered if word.isascii() else word in cleaned for word in status_words):
        return None
    action_match = re.search(
        r"(检查|确认|开关|目视|测量|核对|保持|达到|不得|禁止|应|需|必须|check|confirm|switch|measure|verify)",
        cleaned,
        flags=re.IGNORECASE,
    )
    action = action_match.group(1) if action_match else None
    object_text = cleaned
    if action_match:
        object_text = cleaned[: action_match.start()].strip(" ：:，,")
    object_text = object_text[-40:] if object_text else None
    if standard:
        standard_text = standard
    else:
        found = next((word for word in status_words if (word in lowered if word.isascii() else word in cleaned)), None)
        standard_text = found
    return {
        "category": category,
        "inspection_object": object_text or None,
        "inspection_action": action,
        "standard": standard_text,
        "knowledge_text": cleaned,
        "confidence": 0.82 if standard else 0.74,
    }


def _extract_atomic_items(text: str, category: str | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for sentence in _SPLIT_PATTERN.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        if "、" in sentence:
            parts = [part.strip() for part in sentence.split("、") if part.strip()]
        else:
            parts = [sentence]
        for part in parts:
            item = _make_knowledge_item(part, category=category)
            if item:
                items.append(item)
            if _NUMBER_REQUIREMENT.search(part) and any(
                word in part.lower() if word.isascii() else word in part
                for word in ("顺畅", "正确", "合格", "smooth", "correct")
            ):
                status_part = _NUMBER_REQUIREMENT.sub("", part).replace("很", "").strip(" ，,")
                status_item = _make_knowledge_item(status_part, category=category)
                if status_item and (item is None or status_item["knowledge_text"] != item["knowledge_text"]):
                    items.append(status_item)
    seen = set()
    unique = []
    for item in items:
        key = item["knowledge_text"]
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


async def extract_knowledge_points(db: AsyncSession, *, task: QuestionGenerationTask, user_id: str) -> int:
    task.status = "EXTRACTING_KNOWLEDGE"
    task.stage = "extracting_knowledge"
    task.progress = 75
    await db.flush()
    now = datetime.now(UTC)
    existing = (
        await db.scalars(
            select(DocumentKnowledgePoint).where(
                DocumentKnowledgePoint.generation_task_id == task.id,
                DocumentKnowledgePoint.deleted_at.is_(None),
            )
        )
    ).all()
    for point in existing:
        metadata = _json_loads(point.metadata_json, {})
        locator = _json_loads(point.source_locator, {})
        if metadata.get("source") == "document_knowledge_blocks" or locator.get("knowledgeBlockId"):
            continue
        point.status = "DISABLED"
        point.deleted_at = now
        point.updated_by = user_id

    regions = (
        await db.execute(
            select(DocumentRegion, DocumentPage, SourceDocument)
            .join(DocumentPage, DocumentPage.id == DocumentRegion.page_id)
            .join(SourceDocument, SourceDocument.id == DocumentRegion.document_id)
            .where(
                SourceDocument.generation_task_id == task.id,
                SourceDocument.tenant_id == task.tenant_id,
                SourceDocument.deleted_at.is_(None),
                SourceDocument.status == "PARSED",
                DocumentRegion.extracted_text.is_not(None),
            )
            .order_by(SourceDocument.created_at.asc(), DocumentPage.page_number.asc(), DocumentRegion.sort_order.asc())
        )
    ).all()

    created = 0
    for region, page, document in regions:
        source_text = _normalize_text(region.extracted_text)
        if not source_text:
            continue
        category = None
        for line in source_text.splitlines():
            if "检验" in line or "检查" in line:
                category = line[:80]
                break
        for item in _extract_atomic_items(source_text, category=category):
            created += 1
            locator = {
                "documentId": document.id,
                "pageId": page.id,
                "pageNumber": page.page_number,
                "regionId": region.id,
                "coordinateSystem": region.coordinate_system,
                "bbox": {"x": region.x, "y": region.y, "width": region.width, "height": region.height},
            }
            db.add(
                DocumentKnowledgePoint(
                    tenant_id=task.tenant_id,
                    generation_task_id=task.id,
                    document_id=document.id,
                    page_id=page.id,
                    region_id=region.id,
                    category=item["category"],
                    inspection_object=item["inspection_object"],
                    inspection_action=item["inspection_action"],
                    standard=item["standard"],
                    knowledge_text=item["knowledge_text"],
                    source_text=source_text[:2000],
                    source_locator=_json_dumps(locator),
                    status="AUTO_EXTRACTED",
                    confidence=item["confidence"],
                    sort_order=created,
                    created_by=user_id,
                    metadata_json=_json_dumps({"extractor": "phase2-rule-structured", "schema_version": 1}),
                )
            )
    task.status = "COMPLETED"
    task.stage = "completed"
    task.progress = 100
    task.error_message = None
    await db.flush()
    return created


async def source_document_out(document: SourceDocument) -> dict[str, Any]:
    return {
        "id": document.id,
        "generation_task_id": document.generation_task_id,
        "original_filename": document.original_filename,
        "storage_key": document.storage_key,
        "mime_type": document.mime_type,
        "file_size": document.file_size,
        "checksum": document.checksum,
        "document_type": document.document_type,
        "status": document.status,
        "page_count": document.page_count,
        "error_message": document.error_message,
        "created_by": document.created_by,
        "created_at": document.created_at,
        "updated_at": document.updated_at,
        "metadata": _json_loads(document.metadata_json, {}),
    }


async def page_out(page: DocumentPage, regions: list[DocumentRegion] | None = None) -> dict[str, Any]:
    return {
        "id": page.id,
        "document_id": page.document_id,
        "page_number": page.page_number,
        "width": page.width,
        "height": page.height,
        "rendered_image_key": page.rendered_image_key,
        "rendered_image_url": await presigned_get_object(page.rendered_image_key) if page.rendered_image_key else None,
        "raw_text": page.raw_text,
        "normalized_text": page.normalized_text,
        "parse_status": page.parse_status,
        "parse_channel": page.parse_channel,
        "metadata": _json_loads(page.metadata_json, {}),
        "regions": [] if regions is None else [await region_out(region) for region in regions],
    }


async def region_out(region: DocumentRegion) -> dict[str, Any]:
    return {
        "id": region.id,
        "document_id": region.document_id,
        "page_id": region.page_id,
        "region_type": region.region_type,
        "x": region.x,
        "y": region.y,
        "width": region.width,
        "height": region.height,
        "coordinate_system": region.coordinate_system,
        "extracted_text": region.extracted_text,
        "image_key": region.image_key,
        "image_url": await presigned_get_object(region.image_key) if region.image_key else None,
        "sort_order": region.sort_order,
        "metadata": _json_loads(region.metadata_json, {}),
    }


async def knowledge_point_out(point: DocumentKnowledgePoint) -> dict[str, Any]:
    return {
        "id": point.id,
        "generation_task_id": point.generation_task_id,
        "document_id": point.document_id,
        "page_id": point.page_id,
        "region_id": point.region_id,
        "category": point.category,
        "inspection_object": point.inspection_object,
        "inspection_action": point.inspection_action,
        "standard": point.standard,
        "knowledge_text": point.knowledge_text,
        "source_text": point.source_text,
        "source_locator": _json_loads(point.source_locator, {}),
        "status": point.status,
        "confidence": point.confidence,
        "sort_order": point.sort_order,
        "created_by": point.created_by,
        "created_at": point.created_at,
        "updated_at": point.updated_at,
        "metadata": _json_loads(point.metadata_json, {}),
    }
