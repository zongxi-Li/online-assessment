"""Synchronize V2 knowledge blocks into the legacy knowledge point library."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentKnowledgePoint, SourceDocument


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


class KnowledgeBlockPointSyncService:
    """Keep the task knowledge point library visible after V2 block confirmation."""

    async def sync_confirmed_block(
        self,
        db: AsyncSession,
        *,
        block: DocumentKnowledgeBlock,
        document: SourceDocument,
        user_id: str,
    ) -> DocumentKnowledgePoint:
        existing = await self._find_existing_point(db, block)
        source_locator = {
            "documentId": block.document_id,
            "pageId": block.page_id,
            "pageNumber": block.page_number,
            "knowledgeBlockId": block.id,
            "sourceBlockIds": json_loads(block.source_block_ids_json, []),
            "coordinateSystem": "PDF_PAGE_NORMALIZED",
            "bbox": json_loads(block.bbox_json, []),
        }
        metadata = {
            "source": "document_knowledge_blocks",
            "v2KnowledgeBlockId": block.id,
            "knowledgeBlockQualityStatus": block.quality_status,
            "knowledgeBlockQualityIssues": json_loads(block.quality_issues_json, []),
        }
        knowledge_text = self._knowledge_text(block)
        if existing is None:
            sort_order = await self._next_sort_order(db, document)
            existing = DocumentKnowledgePoint(
                tenant_id=block.tenant_id,
                generation_task_id=document.generation_task_id,
                document_id=block.document_id,
                page_id=block.page_id,
                region_id=None,
                category=block.knowledge_type,
                inspection_object=block.inspection_object,
                inspection_action=block.inspection_action,
                standard=block.standard or block.acceptance_criteria,
                knowledge_text=knowledge_text,
                source_text=block.source_text,
                source_locator=json_dumps(source_locator),
                status="CONFIRMED",
                confidence=block.confidence,
                sort_order=sort_order,
                created_by=user_id,
                updated_by=user_id,
                metadata_json=json_dumps(metadata),
            )
            db.add(existing)
        else:
            existing.category = block.knowledge_type
            existing.inspection_object = block.inspection_object
            existing.inspection_action = block.inspection_action
            existing.standard = block.standard or block.acceptance_criteria
            existing.knowledge_text = knowledge_text
            existing.source_text = block.source_text
            existing.source_locator = json_dumps(source_locator)
            existing.status = "CONFIRMED"
            existing.deleted_at = None
            existing.confidence = block.confidence
            existing.updated_by = user_id
            current_metadata = json_loads(existing.metadata_json, {})
            current_metadata.update(metadata)
            existing.metadata_json = json_dumps(current_metadata)
        await db.flush()
        return existing

    async def disable_block_point(
        self,
        db: AsyncSession,
        *,
        block: DocumentKnowledgeBlock,
        user_id: str,
    ) -> DocumentKnowledgePoint | None:
        existing = await self._find_existing_point(db, block)
        if existing is None:
            return None
        existing.status = "DISABLED"
        existing.updated_by = user_id
        await db.flush()
        return existing

    async def _find_existing_point(self, db: AsyncSession, block: DocumentKnowledgeBlock) -> DocumentKnowledgePoint | None:
        rows = (
            await db.scalars(
                select(DocumentKnowledgePoint).where(
                    DocumentKnowledgePoint.tenant_id == block.tenant_id,
                    DocumentKnowledgePoint.document_id == block.document_id,
                )
            )
        ).all()
        matches: list[DocumentKnowledgePoint] = []
        for row in rows:
            metadata = json_loads(row.metadata_json, {})
            locator = json_loads(row.source_locator, {})
            if metadata.get("v2KnowledgeBlockId") == block.id or locator.get("knowledgeBlockId") == block.id:
                matches.append(row)
        return next((row for row in matches if row.deleted_at is None), None) or (matches[0] if matches else None)

    async def _next_sort_order(self, db: AsyncSession, document: SourceDocument) -> int:
        current = await db.scalar(
            select(func.max(DocumentKnowledgePoint.sort_order)).where(
                DocumentKnowledgePoint.tenant_id == document.tenant_id,
                DocumentKnowledgePoint.generation_task_id == document.generation_task_id,
                DocumentKnowledgePoint.deleted_at.is_(None),
            )
        )
        return int(current or 0) + 1

    def _knowledge_text(self, block: DocumentKnowledgeBlock) -> str:
        parts = [block.inspection_object, block.inspection_action, block.standard or block.acceptance_criteria]
        text = " ".join(str(part).strip() for part in parts if part and str(part).strip())
        return text or block.source_text
