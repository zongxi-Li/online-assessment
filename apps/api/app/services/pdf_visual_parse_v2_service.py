"""Orchestration for PDF visual parsing V2."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.document_knowledge import DocumentKnowledgeBlock, DocumentPage, DocumentVisualBlock, SourceDocument
from app.models.question import GeneratedQuestionCandidate, Question, QuestionGenerationTask
from app.models.source_document_image import SourceDocumentImageReference
from app.services.image_knowledge_binding_service import ImageKnowledgeBindingService
from app.services.knowledge_block_assembler_service import KnowledgeBlockAssemblerService
from app.services.model_providers.base import ProviderResponseError
from app.services.pdf_embedded_image_extraction_service import PdfEmbeddedImageExtractionService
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


def _error_text(exc: BaseException) -> str:
    message = str(exc).strip()
    if message:
        return message[:2000]
    return type(exc).__name__


class VisualParseCancelled(RuntimeError):
    """Raised when a PDF Visual Parse V2 task has been cancelled by the user."""


class PdfVisualParseV2Service:
    def __init__(self) -> None:
        self.renderer = PdfPageRenderService()
        self.understanding = VisualPageUnderstandingService()
        self.assembler = KnowledgeBlockAssemblerService()
        self._page_attempts: dict[str, int] = {}
        self._page_attempt_history: dict[str, list[dict[str, Any]]] = {}

    async def parse_document(
        self,
        db: AsyncSession,
        *,
        task: QuestionGenerationTask,
        document: SourceDocument,
        user_id: str,
        enable_visual: bool = True,
        force_reparse: bool = False,
        parse_task: Any | None = None,
        parse_task_service: Any | None = None,
    ) -> dict[str, Any]:
        started_at = datetime.now(UTC)
        await self._ensure_not_cancelled(db, parse_task, parse_task_service)
        await self._update_parse_task(
            db,
            parse_task,
            parse_task_service,
            stage="LOADING_DOCUMENT",
            progress_percent=5,
            status="RUNNING",
            message="正在加载 PDF 资料",
            commit=True,
        )
        task.status = "PARSING"
        task.stage = "visual_v2_rendering"
        task.progress = 35
        document.status = "PARSING"
        document.error_message = None
        task.error_message = None
        await db.flush()
        if force_reparse:
            await self.clear_v2_outputs(db, document.id)

        await self._ensure_not_cancelled(db, parse_task, parse_task_service)
        embedded_image_stats = await self._extract_embedded_images(
            db,
            task=task,
            document=document,
            force_reparse=force_reparse,
        )

        await self._update_parse_task(
            db,
            parse_task,
            parse_task_service,
            stage="RENDERING_PAGES",
            progress_percent=5,
            message="正在渲染 PDF 页面",
            commit=True,
        )

        async def on_render_progress(processed_pages: int, total_pages: int) -> None:
            await self._update_parse_task(
                db,
                parse_task,
                parse_task_service,
                stage="RENDERING_PAGES",
                progress_percent=self._page_weighted_progress(5, 25, processed_pages, total_pages),
                total_pages=total_pages,
                processed_pages=processed_pages,
                message=f"已渲染 {processed_pages}/{total_pages} 页",
                commit=True,
            )

        pages = await self.renderer.render_document_pages(
            db,
            document,
            force_reparse=force_reparse,
            progress_callback=on_render_progress,
        )
        # Real provider calls can be slow. Commit render progress before model IO
        # so task/document rows are not locked while waiting on an external API.
        await db.commit()
        visual_blocks: list[DocumentVisualBlock] = []
        knowledge_blocks: list[DocumentKnowledgeBlock] = []
        if enable_visual:
            await self._ensure_not_cancelled(db, parse_task, parse_task_service)
            task = await self._get_task(db, task.id, task.tenant_id)
            document = await self._get_document(db, document.id, document.tenant_id)
            if parse_task is not None:
                parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
            task.stage = "visual_v2_understanding"
            task.progress = 55
            await db.flush()
            await self._update_parse_task(
                db,
                parse_task,
                parse_task_service,
                stage="VISUAL_UNDERSTANDING",
                progress_percent=25,
                total_pages=len(pages),
                processed_pages=0,
                message="正在执行视觉理解",
            )
            await db.commit()
            # V2 intentionally retains one Celery task and one in-flight page
            # request. Provider backoff is therefore visible and cannot create a
            # burst from parallel PDF pages.
            succeeded_pages: list[int] = []
            failed_pages: list[int] = []
            for page_index, page in enumerate(pages, start=1):
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                page = await self._get_page(db, page.id, page.tenant_id)
                if parse_task is not None:
                    parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                await self._update_page_status(
                    db,
                    parse_task,
                    parse_task_service,
                    page_index=page_index,
                    total_pages=len(pages),
                    processed_pages=page_index - 1,
                    succeeded_pages=succeeded_pages,
                    failed_pages=failed_pages,
                    stage="VISUAL_MODEL_REQUEST",
                    message=f"正在解析第 {page_index}/{len(pages)} 页",
                    attempt=1,
                    commit=True,
                )
                existing_page_blocks = (
                    await db.scalars(
                        select(DocumentVisualBlock).where(
                            DocumentVisualBlock.document_id == document.id,
                            DocumentVisualBlock.page_id == page.id,
                            DocumentVisualBlock.tenant_id == document.tenant_id,
                        )
                    )
                ).all()
                existing_page_failed = bool(existing_page_blocks) and all(block.status == "FAILED" for block in existing_page_blocks)
                if existing_page_blocks and not force_reparse and not existing_page_failed:
                    page_blocks = list(existing_page_blocks)
                    succeeded_pages.append(page_index)
                else:
                    if existing_page_failed and not force_reparse:
                        await db.execute(
                            delete(DocumentVisualBlock).where(
                                DocumentVisualBlock.document_id == document.id,
                                DocumentVisualBlock.page_id == page.id,
                                DocumentVisualBlock.tenant_id == document.tenant_id,
                            )
                        )
                        failed_page_knowledge_ids = select(DocumentKnowledgeBlock.id).where(
                            DocumentKnowledgeBlock.document_id == document.id,
                            DocumentKnowledgeBlock.page_id == page.id,
                            DocumentKnowledgeBlock.tenant_id == document.tenant_id,
                        )
                        await db.execute(
                            delete(SourceDocumentImageReference).where(
                                SourceDocumentImageReference.knowledge_block_id.in_(failed_page_knowledge_ids)
                            )
                        )
                        await db.execute(
                            delete(DocumentKnowledgeBlock).where(
                                DocumentKnowledgeBlock.document_id == document.id,
                                DocumentKnowledgeBlock.page_id == page.id,
                                DocumentKnowledgeBlock.tenant_id == document.tenant_id,
                            )
                        )
                        await db.flush()
                    await db.commit()
                    try:
                        page_blocks = await self.parse_page_with_retry(
                            db,
                            page=page,
                            page_index=page_index,
                            total_pages=len(pages),
                            processed_pages=page_index - 1,
                            succeeded_pages=succeeded_pages,
                            failed_pages=failed_pages,
                            parse_task=parse_task,
                            parse_task_service=parse_task_service,
                        )
                    except VisualParseCancelled:
                        raise
                    except (ProviderResponseError, ValueError) as exc:
                        page_blocks = [
                            self.understanding.failure_block(
                                page,
                                "",
                                _error_text(exc),
                                getattr(exc, "metadata", None),
                            )
                        ]
                    except Exception as exc:  # noqa: BLE001 - provider boundary must not leak locks
                        page_blocks = [self.understanding.failure_block(page, "", _error_text(exc))]
                    task = await self._get_task(db, task.id, task.tenant_id)
                    document = await self._get_document(db, document.id, document.tenant_id)
                    if parse_task is not None:
                        parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                    await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                    db.add_all(page_blocks)
                    await db.flush()
                    await db.commit()
                    if all(block.status == "FAILED" for block in page_blocks):
                        failed_pages.append(page_index)
                    else:
                        succeeded_pages.append(page_index)
                visual_blocks.extend(page_blocks)
                if parse_task is not None:
                    parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                page_failed = all(block.status == "FAILED" for block in page_blocks)
                await self._update_page_status(
                    db,
                    parse_task,
                    parse_task_service,
                    page_index=page_index,
                    total_pages=len(pages),
                    processed_pages=page_index,
                    succeeded_pages=succeeded_pages,
                    failed_pages=failed_pages,
                    stage="PAGE_FAILED" if page_failed else "PAGE_SUCCEEDED",
                    message=(
                        f"第 {page_index} 页解析失败，已继续处理下一页"
                        if page_failed and page_index < len(pages)
                        else f"第 {page_index} 页解析失败"
                        if page_failed
                        else f"第 {page_index}/{len(pages)} 页解析成功"
                    ),
                    attempt=settings.VISUAL_MODEL_MAX_ATTEMPTS if page_failed else self._page_attempts.pop(page.id, 1),
                    extra_metadata=self._attempt_history_metadata(self._page_attempt_history.pop(page.id, [])),
                    commit=True,
                )

            task = await self._get_task(db, task.id, task.tenant_id)
            document = await self._get_document(db, document.id, document.tenant_id)
            if parse_task is not None:
                parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
            await self._ensure_not_cancelled(db, parse_task, parse_task_service)
            await self._update_parse_task(
                db,
                parse_task,
                parse_task_service,
                stage="SAVING_VISUAL_BLOCKS",
                progress_percent=80,
                total_pages=len(pages),
                processed_pages=len(pages),
                message=f"页面视觉理解完成：成功 {len(succeeded_pages)} 页，失败 {len(failed_pages)} 页",
                metadata={
                    "succeeded_pages": len(succeeded_pages),
                    "failed_pages": len(failed_pages),
                    "failed_page_numbers": failed_pages,
                    "processed_pages": len(pages),
                },
                commit=True,
            )
            task = await self._get_task(db, task.id, task.tenant_id)
            document = await self._get_document(db, document.id, document.tenant_id)
            if parse_task is not None:
                parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
            await self._ensure_not_cancelled(db, parse_task, parse_task_service)
            task.stage = "visual_v2_knowledge_assembly"
            task.progress = 75
            await self._update_parse_task(
                db,
                parse_task,
                parse_task_service,
                stage="ASSEMBLING_KNOWLEDGE_BLOCKS",
                progress_percent=80,
                total_pages=len(pages),
                processed_pages=0,
                message="正在组装知识块",
            )
            await db.flush()
            current_pages = (
                await db.scalars(
                    select(DocumentPage).where(
                        DocumentPage.document_id == document.id,
                        DocumentPage.tenant_id == document.tenant_id,
                    )
                )
            ).all()
            pages_by_id = {page.id: page for page in current_pages}
            blocks_by_page: dict[str, list[DocumentVisualBlock]] = {}
            for block in visual_blocks:
                blocks_by_page.setdefault(block.page_id, []).append(block)
            page_block_groups = list(blocks_by_page.values())
            for group_index, page_blocks in enumerate(page_block_groups, start=1):
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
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
                if parse_task is not None:
                    parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                await self._update_parse_task(
                    db,
                    parse_task,
                    parse_task_service,
                    stage="ASSEMBLING_KNOWLEDGE_BLOCKS",
                    progress_percent=self._page_weighted_progress(80, 95, group_index, len(page_block_groups)),
                    total_pages=len(pages),
                    processed_pages=min(group_index, len(pages)),
                    message=f"已组装 {group_index}/{len(page_block_groups)} 页知识块",
                    commit=True,
                )

        parse_stats = self._visual_parse_stats(visual_blocks)
        if parse_task is not None:
            parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
        await self._ensure_not_cancelled(db, parse_task, parse_task_service)
        await self._update_parse_task(
            db,
            parse_task,
            parse_task_service,
            stage="VALIDATING_BLOCKS",
            progress_percent=99,
            total_pages=len(pages),
            processed_pages=len(pages),
            message="正在校验解析结果",
        )

        if parse_task is not None:
            parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
        await self._ensure_not_cancelled(db, parse_task, parse_task_service)
        await self._update_parse_task(
            db,
            parse_task,
            parse_task_service,
            stage="BINDING_IMAGES",
            progress_percent=99,
            total_pages=len(pages),
            processed_pages=len(pages),
            message=f"正在关联 PDF 原图与知识块，单次模型请求最长 {settings.IMAGE_BINDING_MODEL_TIMEOUT_SECONDS} 秒",
            metadata={
                "stage": "BINDING_IMAGES",
                "status_message": "正在关联 PDF 原图与知识块",
                "succeeded_pages": parse_stats["success_page_count"],
                "failed_pages": parse_stats["failed_page_count"],
            },
            commit=True,
        )

        image_binding_stats = await self._bind_images_to_knowledge_blocks(
            db,
            task=task,
            document=document,
            embedded_image_stats=embedded_image_stats,
            knowledge_block_count=len(knowledge_blocks),
            force_reparse=force_reparse,
        )
        metadata = json_loads(document.metadata_json, {})
        metadata["last_visual_parse_v2"] = {
            "started_at": started_at.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "enable_visual": enable_visual,
            "force_reparse": force_reparse,
            "page_count": len(pages),
            "visual_block_count": len(visual_blocks),
            "knowledge_block_count": len(knowledge_blocks),
            **embedded_image_stats,
            **image_binding_stats,
            **parse_stats,
        }
        document.metadata_json = json_dumps(metadata)
        all_pages_failed = bool(pages) and parse_stats["failed_page_count"] == len(pages)
        document.status = "FAILED" if all_pages_failed else "PARSED"
        partial_success = parse_stats["failed_page_count"] > 0
        task.status = "FAILED" if all_pages_failed else "PENDING_REVIEW"
        task.stage = "visual_v2_failed" if all_pages_failed else "visual_v2_pending_review"
        task.progress = 85
        task.error_message = (
            f"PDF Visual Parse V2 partially succeeded: {parse_stats['failed_page_count']} page(s) failed"
            if partial_success and not all_pages_failed
            else f"PDF Visual Parse V2 failed: all {len(pages)} page(s) failed"
            if all_pages_failed
            else None
        )
        parse_task_status = "FAILED" if all_pages_failed else "PARTIAL_SUCCEEDED" if partial_success else "SUCCEEDED"
        parse_message = (
            f"解析失败：全部 {len(pages)} 页视觉理解失败"
            if all_pages_failed
            else
            f"解析完成，存在失败页面：成功 {parse_stats['success_page_count']} 页，失败 {parse_stats['failed_page_count']} 页；"
            f"失败页：{', '.join(map(str, parse_stats['failed_page_numbers']))}"
            if partial_success
            else f"任务成功，已完成 {parse_stats['success_page_count']}/{len(pages)} 页视觉理解"
        )
        await self._update_parse_task(
            db,
            parse_task,
            parse_task_service,
            stage="COMPLETED",
            progress_percent=100,
            status=parse_task_status,
            total_pages=len(pages),
            processed_pages=len(pages),
            message=parse_message,
            metadata={
                "visual_block_count": len(visual_blocks),
                "knowledge_block_count": len(knowledge_blocks),
                "page_count": len(pages),
                "partial_success": partial_success,
                **embedded_image_stats,
                **image_binding_stats,
                **parse_stats,
            },
        )
        await db.flush()
        return {
            "document_id": document.id,
            "parse_task_id": parse_task.id if parse_task is not None else task.id,
            "generation_task_id": task.id,
            "status": "PARTIAL_SUCCEEDED" if partial_success else "COMPLETED",
            "page_count": len(pages),
            "visual_block_count": len(visual_blocks),
            "knowledge_block_count": len(knowledge_blocks),
            **embedded_image_stats,
            **image_binding_stats,
            **parse_stats,
        }

    async def clear_v2_outputs(self, db: AsyncSession, document_id: str) -> None:
        await db.execute(delete(SourceDocumentImageReference).where(SourceDocumentImageReference.source_document_id == document_id))
        await db.execute(delete(DocumentKnowledgeBlock).where(DocumentKnowledgeBlock.document_id == document_id))
        await db.execute(delete(DocumentVisualBlock).where(DocumentVisualBlock.document_id == document_id))

    async def _extract_embedded_images(
        self,
        db: AsyncSession,
        *,
        task: QuestionGenerationTask,
        document: SourceDocument,
        force_reparse: bool,
    ) -> dict[str, Any]:
        try:
            result = await PdfEmbeddedImageExtractionService().extract_for_document(
                db,
                document,
                task,
                force=force_reparse,
            )
            image_asset_count = int(result.get("image_asset_count") or result.get("imageAssetCount") or 0)
            image_occurrence_count = int(result.get("image_occurrence_count") or result.get("imageOccurrenceCount") or 0)
            return {
                "image_asset_count": image_asset_count,
                "imageAssetCount": image_asset_count,
                "image_occurrence_count": image_occurrence_count,
                "imageOccurrenceCount": image_occurrence_count,
                "skipped_small_image_count": int(result.get("skipped_small_image_count") or 0),
                "duplicate_image_count": int(result.get("duplicate_image_count") or 0),
                "embedded_image_extraction_status": result.get("embedded_image_extraction_status") or "SUCCEEDED",
                "embeddedImageExtractionStatus": result.get("embeddedImageExtractionStatus") or "SUCCEEDED",
            }
        except Exception as exc:  # noqa: BLE001 - embedded assets are auxiliary to V2 parsing
            error = _error_text(exc)
            return {
                "image_asset_count": 0,
                "imageAssetCount": 0,
                "image_occurrence_count": 0,
                "imageOccurrenceCount": 0,
                "embedded_image_extraction_status": "FAILED",
                "embeddedImageExtractionStatus": "FAILED",
                "embedded_image_extraction_error": error,
                "embeddedImageExtractionError": error,
            }

    async def _bind_images_to_knowledge_blocks(
        self,
        db: AsyncSession,
        *,
        task: QuestionGenerationTask,
        document: SourceDocument,
        embedded_image_stats: dict[str, Any],
        knowledge_block_count: int,
        force_reparse: bool,
    ) -> dict[str, Any]:
        image_asset_count = int(embedded_image_stats.get("image_asset_count") or 0)
        image_occurrence_count = int(embedded_image_stats.get("image_occurrence_count") or 0)
        if image_asset_count <= 0 or image_occurrence_count <= 0:
            return {
                "image_reference_count": 0,
                "imageReferenceCount": 0,
                "image_binding_status": "SKIPPED_NO_IMAGES",
                "imageBindingStatus": "SKIPPED_NO_IMAGES",
                "image_binding_mode": settings.IMAGE_BINDING_MODE,
                "imageBindingMode": settings.IMAGE_BINDING_MODE,
                "image_binding_invalid_count": 0,
                "imageBindingInvalidCount": 0,
            }

        if knowledge_block_count <= 0:
            return {
                "image_reference_count": 0,
                "imageReferenceCount": 0,
                "image_binding_status": "SKIPPED_NO_KNOWLEDGE_BLOCKS",
                "imageBindingStatus": "SKIPPED_NO_KNOWLEDGE_BLOCKS",
                "image_binding_mode": settings.IMAGE_BINDING_MODE,
                "imageBindingMode": settings.IMAGE_BINDING_MODE,
                "image_binding_invalid_count": 0,
                "imageBindingInvalidCount": 0,
            }
        try:
            result = await ImageKnowledgeBindingService().bind_for_document(
                db,
                document,
                task,
                force=force_reparse,
                mode=settings.IMAGE_BINDING_MODE,
            )
            reference_count = int(result.get("reference_count") or result.get("referenceCount") or 0)
            invalid_count = int(result.get("invalid_model_binding_count") or result.get("invalidModelBindingCount") or 0)
            status = result.get("image_binding_status") or result.get("imageBindingStatus") or "SUCCEEDED"
            mode = result.get("image_binding_mode") or result.get("imageBindingMode") or settings.IMAGE_BINDING_MODE
            return {
                **result,
                "image_reference_count": reference_count,
                "imageReferenceCount": reference_count,
                "image_binding_status": status,
                "imageBindingStatus": status,
                "image_binding_mode": mode,
                "imageBindingMode": mode,
                "image_binding_invalid_count": invalid_count,
                "imageBindingInvalidCount": invalid_count,
            }
        except Exception as exc:  # noqa: BLE001 - image binding must not fail parse-v2
            error = _error_text(exc)
            return {
                "image_reference_count": 0,
                "imageReferenceCount": 0,
                "image_binding_status": "FAILED",
                "imageBindingStatus": "FAILED",
                "image_binding_error": error,
                "imageBindingError": error,
                "image_binding_mode": settings.IMAGE_BINDING_MODE,
                "imageBindingMode": settings.IMAGE_BINDING_MODE,
                "image_binding_invalid_count": 0,
                "imageBindingInvalidCount": 0,
            }

    async def parse_page_with_retry(
        self,
        db: AsyncSession,
        *,
        page: DocumentPage,
        page_index: int,
        total_pages: int,
        processed_pages: int,
        succeeded_pages: list[int],
        failed_pages: list[int],
        parse_task: Any | None,
        parse_task_service: Any | None,
    ) -> list[DocumentVisualBlock]:
        """Call the provider once per attempt and persist every wait state."""
        max_attempts = max(1, int(settings.VISUAL_MODEL_MAX_ATTEMPTS))
        retry_delays = list(settings.VISUAL_MODEL_RETRY_DELAYS)
        attempt_history: list[dict[str, Any]] = []
        self._page_attempt_history[page.id] = attempt_history

        for attempt in range(1, max_attempts + 1):
            if parse_task is not None:
                parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
            await self._ensure_not_cancelled(db, parse_task, parse_task_service)
            await self._update_page_status(
                db, parse_task, parse_task_service, page_index=page_index, total_pages=total_pages,
                processed_pages=processed_pages, succeeded_pages=succeeded_pages, failed_pages=failed_pages,
                stage="VISUAL_MODEL_REQUEST",
                message=(f"正在请求Minimax M3解析第 {page_index}/{total_pages} 页" if attempt == 1 else f"正在重试第 {page_index}/{total_pages} 页"),
                attempt=attempt,
                extra_metadata=self._attempt_history_metadata(attempt_history),
                commit=True,
            )
            started_at = datetime.now(UTC)
            started_clock = asyncio.get_running_loop().time()
            try:
                blocks = await self.understanding.understand_page(
                    page,
                    attempt=attempt,
                    max_attempts=max_attempts,
                )
                finished_at = datetime.now(UTC)
                attempt_history.append(
                    self._build_attempt_history_entry(
                        attempt=attempt,
                        status="SUCCEEDED",
                        started_at=started_at,
                        finished_at=finished_at,
                        duration_ms=int((asyncio.get_running_loop().time() - started_clock) * 1000),
                        provider_metadata=self._provider_metadata_from_blocks(blocks),
                    )
                )
                self._page_attempts[page.id] = attempt
                self._record_page_retry_metadata(blocks, attempt_history=attempt_history)
                if parse_task is not None:
                    parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                await self._update_page_status(
                    db, parse_task, parse_task_service, page_index=page_index, total_pages=total_pages,
                    processed_pages=processed_pages, succeeded_pages=succeeded_pages, failed_pages=failed_pages,
                    stage="VISUAL_MODEL_REQUEST", message=f"第 {page_index}/{total_pages} 页模型响应完成",
                    attempt=attempt, extra_metadata=self._attempt_history_metadata(attempt_history), commit=True,
                )
                return blocks
            except VisualParseCancelled:
                raise
            except Exception as exc:  # noqa: BLE001 - retry classification is the provider boundary
                finished_at = datetime.now(UTC)
                error_kind, error_metadata = self._classify_page_error(exc)
                attempt_history.append(
                    self._build_attempt_history_entry(
                        attempt=attempt,
                        status="FAILED",
                        started_at=started_at,
                        finished_at=finished_at,
                        duration_ms=int((asyncio.get_running_loop().time() - started_clock) * 1000),
                        provider_metadata=dict(getattr(exc, "metadata", {}) or {}),
                        error_type=type(exc).__name__,
                        error_code=str(error_metadata.get("provider_error_code") or error_kind),
                    )
                )
                if error_kind not in {"RATE_LIMIT", "REQUEST_TIMEOUT", "MODEL_OUTPUT_INVALID"} or attempt >= max_attempts:
                    metadata = {**error_metadata, **self._attempt_history_metadata(attempt_history)}
                    metadata.update({"error_type": type(exc).__name__, "error_kind": error_kind})
                    raise ProviderResponseError(_error_text(exc), metadata=metadata) from exc

                delay = retry_delays[min(attempt - 1, len(retry_delays) - 1)]
                if error_kind == "RATE_LIMIT":
                    stage, message = "RATE_LIMIT_BACKOFF", f"Minimax M3限流，{delay} 秒后自动重试"
                elif error_kind == "REQUEST_TIMEOUT":
                    stage, message = "REQUEST_TIMEOUT_BACKOFF", f"模型请求超时，{delay} 秒后自动重试"
                else:
                    stage, message = "MODEL_OUTPUT_RETRYING", f"模型输出格式异常，{delay} 秒后自动重试"
                if parse_task is not None:
                    parse_task = await self._get_parse_task(db, parse_task.id, parse_task.tenant_id, refresh=True)
                await self._ensure_not_cancelled(db, parse_task, parse_task_service)
                await self._update_page_status(
                    db, parse_task, parse_task_service, page_index=page_index, total_pages=total_pages,
                    processed_pages=processed_pages, succeeded_pages=succeeded_pages, failed_pages=failed_pages,
                    stage=stage, message=message, attempt=attempt + 1, retry_after_seconds=delay,
                    extra_metadata={
                        **error_metadata, "last_error_type": type(exc).__name__,
                        "last_error_message": _error_text(exc)[:500],
                        **self._attempt_history_metadata(attempt_history),
                    },
                    commit=True,
                )
                await self._sleep_with_cancellation(db, parse_task, parse_task_service, delay)

        raise ProviderResponseError("page parse retry loop exhausted")

    @staticmethod
    def _record_page_retry_metadata(
        blocks: list[DocumentVisualBlock],
        *,
        attempt_history: list[dict[str, Any]],
    ) -> None:
        history_metadata = PdfVisualParseV2Service._attempt_history_metadata(attempt_history)
        for block in blocks:
            raw = json_loads(block.raw_model_output_json, {})
            if not isinstance(raw, dict):
                raw = {"raw_response": block.raw_model_output_json}
            metadata = raw.get("metadata")
            if not isinstance(metadata, dict):
                metadata = {}
            metadata.update(history_metadata)
            raw["metadata"] = metadata
            block.raw_model_output_json = json_dumps(raw)

    @staticmethod
    def _provider_metadata_from_blocks(blocks: list[DocumentVisualBlock]) -> dict[str, Any]:
        if not blocks:
            return {}
        raw = json_loads(blocks[0].raw_model_output_json, {})
        metadata = raw.get("metadata") if isinstance(raw, dict) else {}
        raw_request = metadata.get("raw_request") if isinstance(metadata, dict) else {}
        return raw_request if isinstance(raw_request, dict) else {}

    @staticmethod
    def _build_attempt_history_entry(
        *,
        attempt: int,
        status: str,
        started_at: datetime,
        finished_at: datetime,
        duration_ms: int,
        provider_metadata: dict[str, Any],
        error_type: str | None = None,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        provider_attempts = provider_metadata.get("attempts")
        provider_attempt = provider_attempts[-1] if isinstance(provider_attempts, list) and provider_attempts else {}
        image = provider_metadata.get("image") if isinstance(provider_metadata.get("image"), dict) else {}
        return {
            "attempt": attempt,
            "status": status,
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "duration_ms": max(0, duration_ms),
            "image_width": provider_attempt.get("image_width", image.get("width")),
            "image_height": provider_attempt.get("image_height", image.get("height")),
            "image_size_bytes": provider_attempt.get("image_bytes", image.get("image_bytes")),
            "image_quality": provider_attempt.get("image_quality", image.get("quality")),
            "max_tokens": provider_attempt.get("max_tokens", provider_metadata.get("max_tokens")),
            "timeout_seconds": provider_attempt.get(
                "timeout_read_seconds", provider_metadata.get("timeout_read_seconds")
            ),
            "error_type": provider_attempt.get("error_type") or error_type,
            "error_code": error_code or provider_metadata.get("provider_error_code"),
        }

    @staticmethod
    def _attempt_history_metadata(attempt_history: list[dict[str, Any]]) -> dict[str, Any]:
        stored_attempts = len(attempt_history)
        return {
            "attempt_history": list(attempt_history),
            "stored_attempts": stored_attempts,
            "retry_count": max(0, stored_attempts - 1),
            "provider_timeout_count": sum(
                1
                for item in attempt_history
                if item.get("error_code") == "REQUEST_TIMEOUT" or item.get("error_type") in {"ReadTimeout", "TimeoutError"}
            ),
            "current_attempt": attempt_history[-1]["attempt"] if attempt_history else 1,
        }

    @staticmethod
    def _classify_page_error(exc: BaseException) -> tuple[str, dict[str, Any]]:
        metadata = dict(getattr(exc, "metadata", {}) or {})
        status_code = metadata.get("http_status_code") or metadata.get("status_code")
        error_code = str(metadata.get("provider_error_code") or metadata.get("error_code") or "")
        error_message = " ".join(
            str(value or "") for value in (metadata.get("provider_error_message"), metadata.get("error_message"), str(exc))
        ).lower()
        numeric_status = int(status_code) if str(status_code).isdigit() else None
        if numeric_status == 429 or error_code == "RequestBurstTooFast" or "system protection triggered by request burst" in error_message:
            return "RATE_LIMIT", metadata
        if isinstance(exc, httpx.TimeoutException) or metadata.get("error_kind") == "REQUEST_TIMEOUT" or "timeout" in error_message:
            return "REQUEST_TIMEOUT", metadata
        if numeric_status is not None and 400 <= numeric_status < 500:
            return "PERMANENT_CLIENT_ERROR", metadata
        if (
            metadata.get("error_kind") == "MODEL_OUTPUT_INVALID"
            or "invalid json" in error_message
            or "json schema" in error_message
            or "out-of-range visual block" in error_message
        ):
            return "MODEL_OUTPUT_INVALID", metadata
        return "OTHER", metadata

    async def _update_page_status(
        self,
        db: AsyncSession,
        parse_task: Any | None,
        parse_task_service: Any | None,
        *,
        page_index: int,
        total_pages: int,
        processed_pages: int,
        succeeded_pages: list[int],
        failed_pages: list[int],
        stage: str,
        message: str,
        attempt: int,
        retry_after_seconds: int | None = None,
        extra_metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> None:
        metadata = {
            "current_page": page_index, "total_pages": total_pages, "current_attempt": attempt,
            "max_attempts": max(1, int(settings.VISUAL_MODEL_MAX_ATTEMPTS)), "stage": stage,
            "status_message": message, "retry_after_seconds": retry_after_seconds,
            "succeeded_pages": len(succeeded_pages), "failed_pages": len(failed_pages),
            "failed_page_numbers": list(failed_pages), "processed_pages": processed_pages,
        }
        if extra_metadata:
            metadata.update(extra_metadata)
        await self._update_parse_task(
            db, parse_task, parse_task_service, stage=stage,
            progress_percent=self._page_weighted_progress(25, 70, processed_pages, total_pages),
            total_pages=total_pages, processed_pages=processed_pages, message=message, metadata=metadata, commit=commit,
        )

    async def _get_task(self, db: AsyncSession, task_id: str, tenant_id: str) -> QuestionGenerationTask:
        task = await db.scalar(
            select(QuestionGenerationTask).where(
                QuestionGenerationTask.id == task_id,
                QuestionGenerationTask.tenant_id == tenant_id,
                QuestionGenerationTask.deleted_at.is_(None),
            )
        )
        if task is None:
            raise RuntimeError("question generation task disappeared during visual parse v2")
        return task

    async def _get_document(self, db: AsyncSession, document_id: str, tenant_id: str) -> SourceDocument:
        document = await db.scalar(
            select(SourceDocument).where(
                SourceDocument.id == document_id,
                SourceDocument.tenant_id == tenant_id,
                SourceDocument.deleted_at.is_(None),
            )
        )
        if document is None:
            raise RuntimeError("source document disappeared during visual parse v2")
        return document

    async def _get_page(self, db: AsyncSession, page_id: str, tenant_id: str) -> DocumentPage:
        page = await db.scalar(
            select(DocumentPage).where(
                DocumentPage.id == page_id,
                DocumentPage.tenant_id == tenant_id,
            )
        )
        if page is None:
            raise RuntimeError("document page disappeared during visual parse v2")
        return page

    async def _get_parse_task(self, db: AsyncSession, parse_task_id: str, tenant_id: str, *, refresh: bool = False) -> Any:
        from app.models.document_knowledge import DocumentParseTask

        parse_task = await db.scalar(
            select(DocumentParseTask).where(
                DocumentParseTask.id == parse_task_id,
                DocumentParseTask.tenant_id == tenant_id,
            )
        )
        if parse_task is None:
            raise RuntimeError("document parse task disappeared during visual parse v2")
        if refresh:
            await db.refresh(parse_task)
        return parse_task

    async def _sleep_with_cancellation(
        self,
        db: AsyncSession,
        parse_task: Any | None,
        parse_task_service: Any | None,
        delay: int | float,
    ) -> None:
        remaining = max(0.0, float(delay))
        while remaining > 0:
            step = min(1.0, remaining)
            await asyncio.sleep(step)
            remaining -= step
            await self._ensure_not_cancelled(db, parse_task, parse_task_service)

    async def _ensure_not_cancelled(
        self,
        db: AsyncSession,
        parse_task: Any | None,
        parse_task_service: Any | None,
    ) -> None:
        if parse_task is None:
            return
        await db.refresh(parse_task)
        metadata = json_loads(parse_task.metadata_json, {})
        if parse_task.status != "CANCELLED" and not metadata.get("cancel_requested") and not metadata.get("cancelRequested"):
            return
        if parse_task_service is not None:
            await parse_task_service.update_progress(
                db,
                parse_task,
                stage="CANCELLED",
                status="CANCELLED",
                progress_percent=parse_task.progress_percent,
                processed_pages=parse_task.processed_pages,
                message="已请求停止视觉解析，当前模型请求结束后会退出",
                error_message=parse_task.error_message or "USER_CANCELLED",
                metadata={
                    "cancel_requested": True,
                    "cancelRequested": True,
                    "error_code": "USER_CANCELLED",
                    "status_message": "已请求停止视觉解析，当前模型请求结束后会退出",
                },
                commit=True,
            )
        raise VisualParseCancelled("USER_CANCELLED")

    @staticmethod
    def _page_weighted_progress(start: int, end: int, processed_pages: int, total_pages: int) -> int:
        if total_pages <= 0:
            return start
        ratio = max(0.0, min(1.0, processed_pages / total_pages))
        return int(round(start + (end - start) * ratio))

    @classmethod
    def _visual_parse_stats(cls, visual_blocks: list[DocumentVisualBlock]) -> dict[str, Any]:
        blocks_by_page: dict[int, list[DocumentVisualBlock]] = {}
        for block in visual_blocks:
            blocks_by_page.setdefault(block.page_number, []).append(block)

        success_page_count = 0
        failed_page_count = 0
        failed_page_numbers: list[int] = []
        retry_count = 0
        provider_timeout_count = 0
        for page_blocks in blocks_by_page.values():
            if page_blocks and all(block.status == "FAILED" for block in page_blocks):
                failed_page_count += 1
                failed_page_numbers.append(page_blocks[0].page_number)
            else:
                success_page_count += 1
            page_metadata = cls._page_provider_metadata(page_blocks)
            retry_count += int(page_metadata.get("retry_count") or 0)
            provider_timeout_count += int(page_metadata.get("provider_timeout_count") or 0)
        return {
            "success_page_count": success_page_count,
            "failed_page_count": failed_page_count,
            "failed_page_numbers": failed_page_numbers,
            "retry_count": retry_count,
            "provider_timeout_count": provider_timeout_count,
        }

    @staticmethod
    def _page_provider_metadata(page_blocks: list[DocumentVisualBlock]) -> dict[str, Any]:
        for block in page_blocks:
            raw_output = json_loads(block.raw_model_output_json, {})
            metadata = raw_output.get("metadata") if isinstance(raw_output, dict) else {}
            if isinstance(metadata, dict) and (
                "retry_count" in metadata or "provider_timeout_count" in metadata or "attempts" in metadata
            ):
                return metadata
            result = raw_output.get("result") if isinstance(raw_output, dict) else {}
            result_metadata = result.get("metadata") if isinstance(result, dict) else {}
            raw_request = result_metadata.get("raw_request") if isinstance(result_metadata, dict) else {}
            if isinstance(raw_request, dict) and (
                "retry_count" in raw_request or "provider_timeout_count" in raw_request or "attempts" in raw_request
            ):
                return raw_request
        return {}

    async def _update_parse_task(
        self,
        db: AsyncSession,
        parse_task: Any | None,
        parse_task_service: Any | None,
        *,
        stage: str,
        progress_percent: int,
        status: str | None = None,
        total_pages: int | None = None,
        processed_pages: int | None = None,
        message: str | None = None,
        metadata: dict[str, Any] | None = None,
        commit: bool = False,
    ) -> None:
        if parse_task is None or parse_task_service is None:
            return
        await db.refresh(parse_task)
        metadata_snapshot = json_loads(parse_task.metadata_json, {})
        if parse_task.status == "CANCELLED" or metadata_snapshot.get("cancel_requested") or metadata_snapshot.get("cancelRequested"):
            raise VisualParseCancelled("USER_CANCELLED")
        await parse_task_service.update_progress(
            db,
            parse_task,
            stage=stage,
            progress_percent=progress_percent,
            status=status,
            total_pages=total_pages,
            processed_pages=processed_pages,
            message=message,
            metadata=metadata,
            commit=commit,
        )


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


async def knowledge_block_out(block: DocumentKnowledgeBlock, related_images: list[dict[str, Any]] | None = None) -> dict[str, Any]:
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
        "related_images": related_images or [],
        "relatedImages": related_images or [],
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
