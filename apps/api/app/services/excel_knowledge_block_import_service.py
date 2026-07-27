"""Lightweight Excel knowledge block import service — first version, two-column only."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from io import BytesIO
from typing import Any

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, SourceDocument
from app.services.storage_service import get_object

MAX_SHEETS = 20
MAX_ROWS_PER_SHEET = 5000
MAX_COLUMNS = 20

HEADER_KEYWORDS = {
    "检查项目", "检验项目", "项目", "知识点",
    "检查标准", "检验标准", "标准", "要求",
    "序号", "编号", "备注", "说明", "注",
}

WHITESPACE_RE = re.compile(r"\s+")
SOURCE_TAG = "excel_import"


def _normalize(value: str | None) -> str:
    if value is None:
        return ""
    return WHITESPACE_RE.sub(" ", str(value)).strip()


def _is_header_row(col_a: str, col_b: str) -> bool:
    lowered = f"{col_a} {col_b}".lower().replace(" ", "")
    if not lowered:
        return True
    for keyword in HEADER_KEYWORDS:
        if keyword.lower() in lowered:
            return True
    return False


def _is_empty_row(col_a: str, col_b: str) -> bool:
    return not col_a and not col_b


async def _make_xlsx(
    content: bytes, document: SourceDocument, user_id: str
) -> dict[str, Any]:
    from openpyxl import load_workbook

    workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    try:
        sheet_names = workbook.sheetnames
        if len(sheet_names) > MAX_SHEETS:
            workbook.close()
            raise ValueError(f"Excel 工作表数量 {len(sheet_names)} 超过限制 {MAX_SHEETS}")

        sheets_processed = 0
        rows_read = 0
        blocks_created = 0
        rows_skipped = 0
        duplicate_rows = 0
        pages: list[tuple[DocumentPage, list[DocumentKnowledgeBlock]]] = []

        for sheet_index, sheet_name in enumerate(sheet_names, start=1):
            sheet = workbook[sheet_name]
            rows = list(sheet.iter_rows(min_row=1, max_col=MAX_COLUMNS, max_row=MAX_ROWS_PER_SHEET, values_only=True))

            actual_count = 0
            for _ in rows:
                actual_count += 1
            if actual_count >= MAX_ROWS_PER_SHEET:
                workbook.close()
                raise ValueError(f"工作表“{sheet_name}”行数达到上限 {MAX_ROWS_PER_SHEET}，请拆分数据")

            # Determine header row index: first row that looks like a header
            # We skip until we find a row that is NOT a header and has content
            data_start = 0
            for idx, row in enumerate(rows):
                col_a = _normalize(str(row[0]) if len(row) > 0 and row[0] is not None else "")
                col_b = _normalize(str(row[1]) if len(row) > 1 and row[1] is not None else "")
                if _is_empty_row(col_a, col_b):
                    data_start = idx + 1
                    continue
                if _is_header_row(col_a, col_b):
                    data_start = idx + 1
                    continue
                break
            if data_start >= len(rows):
                # Entire sheet is headers/empty — skip
                continue

            sheets_processed += 1

            # Create synthetic DocumentPage for this sheet
            page = DocumentPage(
                tenant_id=document.tenant_id,
                document_id=document.id,
                page_number=sheet_index,
                raw_text=sheet_name,
                normalized_text=sheet_name,
                parse_status="PARSED",
                parse_channel="EXCEL_IMPORT",
                metadata_json=_json_dumps(
                    {
                        "source": SOURCE_TAG,
                        "sheet_name": sheet_name,
                        "sheet_index": sheet_index,
                    }
                ),
            )

            # Dedup set for this document (we'll check across all sheets)
            seen_keys: set[str] = set()
            sheet_blocks: list[DocumentKnowledgeBlock] = []

            for row_index in range(data_start, len(rows)):
                row = rows[row_index]
                excel_row_number = row_index + 1  # 1-based
                col_a = _normalize(str(row[0]) if len(row) > 0 and row[0] is not None else "")
                col_b = _normalize(str(row[1]) if len(row) > 1 and row[1] is not None else "")
                rows_read += 1

                if _is_empty_row(col_a, col_b):
                    rows_skipped += 1
                    continue

                if not col_a:
                    # A empty, B has content → skip
                    rows_skipped += 1
                    continue

                quality_issues: list[str] = []
                if not col_b:
                    quality_issues.append("CONTENT_EMPTY")

                source_text = f"{col_a}：{col_b}" if col_b else col_a

                # Dedup key: normalized A + B
                dedup_key = f"{col_a}\t{col_b}"
                if dedup_key in seen_keys:
                    duplicate_rows += 1
                    continue
                seen_keys.add(dedup_key)

                metadata: dict[str, Any] = {
                    "source": SOURCE_TAG,
                    "sheet_name": sheet_name,
                    "sheet_index": sheet_index,
                    "row_number": excel_row_number,
                }
                if quality_issues:
                    metadata["quality_issues"] = quality_issues

                block = DocumentKnowledgeBlock(
                    tenant_id=document.tenant_id,
                    document_id=document.id,
                    page_id=page.id,
                    page_number=sheet_index,
                    source_block_ids_json="[]",
                    knowledge_type="INSPECTION_STANDARD",
                    inspection_object=col_a,
                    inspection_action=None,
                    standard=col_b or None,
                    defect_type=None,
                    acceptance_criteria=col_b or None,
                    risk_level=None,
                    source_text=source_text,
                    visual_description=None,
                    bbox_json="[]",
                    confidence=None,
                    status="PENDING_REVIEW",
                    quality_status="WARNING" if quality_issues else None,
                    quality_issues_json=_json_dumps(
                        [{"code": code, "field": "standard", "reason": "B 列内容为空"} for code in quality_issues]
                    ),
                    metadata_json=_json_dumps(metadata),
                    created_by=user_id,
                )
                sheet_blocks.append(block)
                blocks_created += 1

            if sheet_blocks:
                pages.append((page, sheet_blocks))

        return {
            "sheets_processed": sheets_processed,
            "rows_read": rows_read,
            "blocks_created": blocks_created,
            "rows_skipped": rows_skipped,
            "duplicate_rows": duplicate_rows,
            "pages": pages,
        }
    finally:
        workbook.close()


def _json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def _json_loads(value: str | None, default: Any) -> Any:
    import json

    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


class ExcelKnowledgeBlockImportService:
    """Import two-column XLSX files as DocumentKnowledgeBlock records.

    Idempotent per document: re-running replaces all previously imported
    blocks for the same document within a single transaction.
    """

    async def import_from_document(
        self,
        db: AsyncSession,
        *,
        document: SourceDocument,
        user_id: str,
    ) -> dict[str, Any]:
        if document.document_type != "EXCEL":
            raise HTTPException(status_code=400, detail="仅支持 EXCEL 类型资料调用此端点")

        content = await get_object(document.storage_key)
        try:
            result = await _make_xlsx(content, document, user_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        pages = result["pages"]

        # Idempotent replacement: delete existing excel_import blocks for this document
        await self._purge_excel_imports(db, document.id)

        # Persist new pages and blocks
        for page, blocks in pages:
            db.add(page)
            await db.flush()
            for block in blocks:
                block.page_id = page.id
                db.add(block)

        document.status = "PARSED"
        document.error_message = None
        document.page_count = result["sheets_processed"]
        metadata = _json_loads(document.metadata_json, {})
        metadata["excel_import"] = {
            "sheets_processed": result["sheets_processed"],
            "rows_read": result["rows_read"],
            "blocks_created": result["blocks_created"],
            "rows_skipped": result["rows_skipped"],
            "duplicate_rows": result["duplicate_rows"],
            "imported_at": datetime.now(UTC).isoformat(),
        }
        document.metadata_json = _json_dumps(metadata)
        await db.flush()
        await db.refresh(document)

        return {
            "document_id": document.id,
            "document_type": "EXCEL",
            "sheets_processed": result["sheets_processed"],
            "rows_read": result["rows_read"],
            "blocks_created": result["blocks_created"],
            "rows_skipped": result["rows_skipped"],
            "duplicate_rows": result["duplicate_rows"],
            "status": document.status,
        }

    async def _purge_excel_imports(self, db: AsyncSession, document_id: str) -> None:
        """Delete all excel_import knowledge blocks and synthetic pages for a document.

        Uses a safe strategy: delete knowledge blocks first (which reference pages),
        then delete the synthetic pages.  This avoids FK violations.
        """
        existing_blocks = (
            await db.scalars(
                select(DocumentKnowledgeBlock).where(
                    DocumentKnowledgeBlock.document_id == document_id,
                )
            )
        ).all()

        # Identify blocks that came from excel_import
        excel_block_ids: list[str] = []
        excel_page_ids: set[str] = set()
        for block in existing_blocks:
            metadata = _json_loads(block.metadata_json, {})
            if metadata.get("source") == SOURCE_TAG:
                excel_block_ids.append(block.id)
                excel_page_ids.add(block.page_id)

        if excel_block_ids:
            # Delete excel_import knowledge blocks
            await db.execute(
                delete(DocumentKnowledgeBlock).where(
                    DocumentKnowledgeBlock.id.in_(excel_block_ids)
                )
            )

        if excel_page_ids:
            # Delete synthetic pages that belong to this document AND
            # were created by excel_import (parse_channel == "EXCEL_IMPORT")
            await db.execute(
                delete(DocumentPage).where(
                    DocumentPage.id.in_(list(excel_page_ids)),
                    DocumentPage.document_id == document_id,
                    DocumentPage.parse_channel == "EXCEL_IMPORT",
                )
            )
