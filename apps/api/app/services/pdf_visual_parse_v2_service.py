"""Orchestration for PDF visual parsing V2."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask
from app.services.knowledge_block_assembler_service import KnowledgeBlockAssemblerService
from app.services.pdf_page_render_service import PdfPageRenderService
from app.services.storage_service import presigned_get_object
from app.services.visual_page_understanding_service import VisualPageUnderstandingService


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return default


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class PdfVisualParseV2Service:
    def __init__(self) -> None:
        self.renderer = PdfPageRenderService()
        self.understanding = VisualPageUnderstandingService()
        self.assembler = KnowledgeBlockAssemblerService()

    async def parse_document(
        self,
        db: AsyncSession,
        *,
        task: QuestionGenerationTask,
        document: SourceDocument,
        user_id: str,
        enable_visual: bool = True,
        force_reparse: bool = False,
    ) -> dict[str, Any]:
        started_at = datetime.now(UTC)
        task.status = "PARSING"
        task.stage = "visual_v2_rendering"
        task.progress = 35
        await db.flush()
        if force_reparse:
            await self.clear_v2_outputs(db, document.id)

        pages = await self.renderer.render_document_pages(db, document, force_reparse=force_reparse)
        visual_blocks: list[DocumentVisualBlock] = []
        knowledge_blocks: list[DocumentKnowledgeBlock] = []
        if enable_visual:
            task.stage = "visual_v2_understanding"
            task.progress = 55
            await db.flush()
            for page in pages:
                existing_page_blocks = (
                    await db.scalars(
                        select(DocumentVisualBlock).where(
                            DocumentVisualBlock.document_id == document.id,
                            DocumentVisualBlock.page_id == page.id,
                            DocumentVisualBlock.tenant_id == document.tenant_id,
                        )
                    )
                ).all()
                if existing_page_blocks and not force_reparse:
                    page_blocks = list(existing_page_blocks)
                else:
                    try:
                        page_blocks = await self.understanding.understand_page(page)
                    except ValueError as exc:
                        page_blocks = [self.understanding.failure_block(page, "", str(exc))]
                    db.add_all(page_blocks)
                    await db.flush()
                visual_blocks.extend(page_blocks)

            task.stage = "visual_v2_knowledge_assembly"
            task.progress = 75
            await db.flush()
            pages_by_id = {page.id: page for page in pages}
            blocks_by_page: dict[str, list[DocumentVisualBlock]] = {}
            for block in visual_blocks:
                blocks_by_page.setdefault(block.page_id, []).append(block)
            for page_blocks in blocks_by_page.values():
                page = pages_by_id.get(page_blocks[0].page_id)
                existing_knowledge = (
                    await db.scalars(
                        select(DocumentKnowledgeBlock).where(
                            DocumentKnowledgeBlock.document_id == document.id,
                            DocumentKnowledgeBlock.page_id == page_blocks[0].page_id,
                            DocumentKnowledgeBlock.tenant_id == document.tenant_id,
                        )
                    )
                ).all()
                if existing_knowledge and not force_reparse:
                    knowledge_blocks.extend(existing_knowledge)
                    continue
                provider_assembled = self.understanding.knowledge_blocks_from_last_result(
                    page,
                    page_blocks,
                    user_id=user_id,
                ) if page is not None else []
                assembled = provider_assembled or self.assembler.assemble_page_blocks(page_blocks, user_id=user_id)
                db.add_all(assembled)
                knowledge_blocks.extend(assembled)
                await db.flush()

        metadata = json_loads(document.metadata_json, {})
        metadata["last_visual_parse_v2"] = {
            "started_at": started_at.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "enable_visual": enable_visual,
            "force_reparse": force_reparse,
            "page_count": len(pages),
            "visual_block_count": len(visual_blocks),
            "knowledge_block_count": len(knowledge_blocks),
        }
        document.metadata_json = json_dumps(metadata)
        document.status = "PARSED"
        task.status = "PENDING_REVIEW"
        task.stage = "visual_v2_pending_review"
        task.progress = 85
        task.error_message = None
        await db.flush()
        return {
            "document_id": document.id,
            "parse_task_id": task.id,
            "status": "COMPLETED",
            "page_count": len(pages),
            "visual_block_count": len(visual_blocks),
            "knowledge_block_count": len(knowledge_blocks),
        }

    async def clear_v2_outputs(self, db: AsyncSession, document_id: str) -> None:
        await db.execute(delete(DocumentKnowledgeBlock).where(DocumentKnowledgeBlock.document_id == document_id))
        await db.execute(delete(DocumentVisualBlock).where(DocumentVisualBlock.document_id == document_id))


async def visual_block_out(block: DocumentVisualBlock) -> dict[str, Any]:
    return {
        "id": block.id,
        "document_id": block.document_id,
        "page_id": block.page_id,
        "page_number": block.page_number,
        "block_type": block.block_type,
        "text": block.text,
        "summary": block.summary,
        "bbox": json_loads(block.bbox_json, []),
        "confidence": block.confidence,
        "related_block_ids": json_loads(block.related_block_ids_json, []),
        "visual_tags": json_loads(block.visual_tags_json, []),
        "raw_model_output": json_loads(block.raw_model_output_json, block.raw_model_output_json),
        "status": block.status,
        "created_at": block.created_at,
        "updated_at": block.updated_at,
    }


async def knowledge_block_out(block: DocumentKnowledgeBlock) -> dict[str, Any]:
    return {
        "id": block.id,
        "document_id": block.document_id,
        "page_id": block.page_id,
        "page_number": block.page_number,
        "source_block_ids": json_loads(block.source_block_ids_json, []),
        "knowledge_type": block.knowledge_type,
        "inspection_object": block.inspection_object,
        "inspection_action": block.inspection_action,
        "standard": block.standard,
        "defect_type": block.defect_type,
        "acceptance_criteria": block.acceptance_criteria,
        "risk_level": block.risk_level,
        "source_text": block.source_text,
        "visual_description": block.visual_description,
        "bbox": json_loads(block.bbox_json, []),
        "related_image_asset_id": block.related_image_asset_id,
        "confidence": block.confidence,
        "status": block.status,
        "quality_status": block.quality_status,
        "quality_issues": json_loads(block.quality_issues_json, []),
        "normalized_key": block.normalized_key,
        "cleaned_at": block.cleaned_at,
        "metadata": json_loads(block.metadata_json, {}),
        "created_by": block.created_by,
        "updated_by": block.updated_by,
        "created_at": block.created_at,
        "updated_at": block.updated_at,
    }


async def page_preview_out(page: DocumentPage) -> dict[str, Any]:
    return {
        "id": page.id,
        "page_number": page.page_number,
        "rendered_image_key": page.rendered_image_key,
        "rendered_image_url": await presigned_get_object(page.rendered_image_key) if page.rendered_image_key else None,
        "width": page.width,
        "height": page.height,
    }


async def assert_visual_parse_does_not_write_questions(db: AsyncSession, tenant_id: str) -> dict[str, int]:
    candidate_count = await db.scalar(
        select(func.count()).select_from(GeneratedQuestionCandidate).where(GeneratedQuestionCandidate.tenant_id == tenant_id)
    ) or 0
    question_count = await db.scalar(select(func.count()).select_from(Question).where(Question.tenant_id == tenant_id)) or 0
    return {"generated_question_candidates": int(candidate_count), "questions": int(question_count)}
