"""Async document parse task orchestration and progress helpers."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_factory
from app.models.document_knowledge import DocumentParseTask, SourceDocument
from app.models.question import QuestionGenerationTask
from app.services.pdf_visual_parse_v2_service import (
    PdfVisualParseV2Service,
    VisualParseCancelled,
    json_dumps,
    json_loads,
)

logger = logging.getLogger(__name__)

TERMINAL_PARSE_TASK_STATUSES = {"SUCCEEDED", "PARTIAL_SUCCEEDED", "FAILED", "CANCELLED"}

STAGE_STEPS = {
    "CREATED": 1,
    "LOADING_DOCUMENT": 2,
    "RENDERING_PAGES": 3,
    "VISUAL_UNDERSTANDING": 4,
    "VISUAL_MODEL_REQUEST": 4,
    "RATE_LIMIT_BACKOFF": 4,
    "REQUEST_TIMEOUT_BACKOFF": 4,
    "MODEL_OUTPUT_RETRYING": 4,
    "PAGE_SUCCEEDED": 4,
    "PAGE_FAILED": 4,
    "SAVING_VISUAL_BLOCKS": 5,
    "ASSEMBLING_KNOWLEDGE_BLOCKS": 6,
    "VALIDATING_BLOCKS": 7,
    "BINDING_IMAGES": 7,
    "COMPLETED": 8,
    "FAILED": 8,
    "CANCELLED": 8,
}

STAGE_LABELS = {
    "CREATED": "已创建解析任务",
    "LOADING_DOCUMENT": "正在加载资料",
    "RENDERING_PAGES": "正在渲染 PDF 页面",
    "VISUAL_UNDERSTANDING": "正在执行视觉理解",
    "VISUAL_MODEL_REQUEST": "正在请求视觉模型",
    "RATE_LIMIT_BACKOFF": "Minimax M3限流，等待重试",
    "REQUEST_TIMEOUT_BACKOFF": "模型请求超时，等待重试",
    "MODEL_OUTPUT_RETRYING": "模型输出格式异常，等待重试",
    "PAGE_SUCCEEDED": "页面视觉理解完成",
    "PAGE_FAILED": "页面视觉理解失败，继续下一页",
    "SAVING_VISUAL_BLOCKS": "正在保存视觉块",
    "ASSEMBLING_KNOWLEDGE_BLOCKS": "正在组装知识块",
    "VALIDATING_BLOCKS": "正在校验解析结果",
    "BINDING_IMAGES": "正在关联图片与知识块",
    "COMPLETED": "解析完成",
    "FAILED": "解析失败",
    "CANCELLED": "解析已取消",
}


def parse_task_out(task: DocumentParseTask) -> dict[str, Any]:
    metadata = json_loads(task.metadata_json, {})
    data = {
        "id": task.id,
        "task_id": task.id,
        "taskId": task.id,
        "document_id": task.document_id,
        "documentId": task.document_id,
        "parse_type": task.parse_type,
        "parseType": task.parse_type,
        "status": task.status,
        "progress_percent": task.progress_percent,
        "progressPercent": task.progress_percent,
        "current_stage": task.current_stage,
        "currentStage": task.current_stage,
        "current_stage_label": task.current_stage_label,
        "currentStageLabel": task.current_stage_label,
        "total_pages": task.total_pages,
        "totalPages": task.total_pages,
        "processed_pages": task.processed_pages,
        "processedPages": task.processed_pages,
        "total_steps": task.total_steps,
        "totalSteps": task.total_steps,
        "current_step": task.current_step,
        "currentStep": task.current_step,
        "message": task.message,
        "error_message": task.error_message,
        "errorMessage": task.error_message,
        "metadata": metadata,
        "started_at": task.started_at,
        "startedAt": task.started_at,
        "finished_at": task.finished_at,
        "finishedAt": task.finished_at,
        "created_by": task.created_by,
        "createdBy": task.created_by,
        "created_at": task.created_at,
        "createdAt": task.created_at,
        "updated_at": task.updated_at,
        "updatedAt": task.updated_at,
    }
    return data


def _error_text(exc: BaseException) -> str:
    message = str(exc).strip()
    return (message or type(exc).__name__)[:2000]


class DocumentParseTaskService:
    """Create, update and run PDF Visual Parse V2 tasks."""

    async def get_active_parse_task(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        parse_type: str = "PDF_VISUAL_PARSE_V2",
    ) -> DocumentParseTask | None:
        return await db.scalar(
            select(DocumentParseTask)
            .where(
                DocumentParseTask.tenant_id == tenant_id,
                DocumentParseTask.document_id == document_id,
                DocumentParseTask.parse_type == parse_type,
                DocumentParseTask.status.in_(("PENDING", "RUNNING")),
            )
            .order_by(DocumentParseTask.created_at.desc())
            .limit(1)
        )

    async def create_parse_task(
        self,
        db: AsyncSession,
        *,
        tenant_id: str,
        document_id: str,
        user_id: str,
        parse_type: str = "PDF_VISUAL_PARSE_V2",
        metadata: Mapping[str, Any] | None = None,
    ) -> DocumentParseTask:
        task = DocumentParseTask(
            tenant_id=tenant_id,
            document_id=document_id,
            parse_type=parse_type,
            status="PENDING",
            progress_percent=0,
            current_stage="CREATED",
            current_stage_label=STAGE_LABELS["CREATED"],
            total_steps=8,
            current_step=STAGE_STEPS["CREATED"],
            message="解析任务已创建，等待后台执行",
            metadata_json=json_dumps(dict(metadata or {})),
            created_by=user_id,
        )
        db.add(task)
        await db.flush()
        return task

    async def get_parse_task_for_user(
        self,
        db: AsyncSession,
        *,
        task_id: str,
        tenant_id: str,
    ) -> DocumentParseTask:
        task = await db.scalar(
            select(DocumentParseTask).where(
                DocumentParseTask.id == task_id,
                DocumentParseTask.tenant_id == tenant_id,
            )
        )
        if task is None:
            raise HTTPException(status_code=404, detail="解析任务不存在")
        return task

    async def update_progress(
        self,
        db: AsyncSession,
        parse_task: DocumentParseTask,
        *,
        stage: str,
        progress_percent: int | None = None,
        status: str | None = None,
        total_pages: int | None = None,
        processed_pages: int | None = None,
        message: str | None = None,
        error_message: str | None = None,
        metadata: Mapping[str, Any] | None = None,
        commit: bool = False,
    ) -> DocumentParseTask:
        stage = stage.upper()
        if parse_task.status == "CANCELLED" and stage != "CANCELLED":
            return parse_task
        parse_task.current_stage = stage
        parse_task.current_stage_label = STAGE_LABELS.get(stage, stage)
        parse_task.current_step = STAGE_STEPS.get(stage, parse_task.current_step)
        if status:
            parse_task.status = status
        elif parse_task.status == "PENDING" and stage != "CREATED":
            parse_task.status = "RUNNING"
        if parse_task.status == "RUNNING" and parse_task.started_at is None:
            parse_task.started_at = datetime.now(UTC)
        if parse_task.status in TERMINAL_PARSE_TASK_STATUSES and parse_task.finished_at is None:
            parse_task.finished_at = datetime.now(UTC)
        if progress_percent is not None:
            parse_task.progress_percent = max(0, min(100, int(progress_percent)))
        if total_pages is not None:
            parse_task.total_pages = max(0, int(total_pages))
        if processed_pages is not None:
            parse_task.processed_pages = max(0, int(processed_pages))
        if message is not None:
            parse_task.message = message
        if error_message is not None:
            parse_task.error_message = error_message[:2000]
        if metadata:
            current = json_loads(parse_task.metadata_json, {})
            current.update(dict(metadata))
            parse_task.metadata_json = json.dumps(current, ensure_ascii=False, default=str)
        await db.flush()
        if commit:
            await db.commit()
        return parse_task

    async def cancel_parse_task(
        self,
        db: AsyncSession,
        parse_task: DocumentParseTask,
        *,
        document: SourceDocument | None = None,
        generation_task: QuestionGenerationTask | None = None,
        user_id: str | None = None,
        commit: bool = False,
    ) -> DocumentParseTask:
        if parse_task.status in TERMINAL_PARSE_TASK_STATUSES and parse_task.status != "CANCELLED":
            return parse_task
        now = datetime.now(UTC)
        metadata = json_loads(parse_task.metadata_json, {})
        metadata.update(
            {
                "cancel_requested": True,
                "cancelRequested": True,
                "cancelled_by": user_id or metadata.get("cancelled_by") or parse_task.created_by,
                "cancelled_at": metadata.get("cancelled_at") or now.isoformat(),
                "error_code": "USER_CANCELLED",
                "status_message": "已请求停止视觉解析，当前模型请求结束后会退出",
            }
        )
        await self.update_progress(
            db,
            parse_task,
            stage="CANCELLED",
            status="CANCELLED",
            progress_percent=parse_task.progress_percent,
            message="已请求停止视觉解析，当前模型请求结束后会退出",
            error_message="USER_CANCELLED",
            metadata=metadata,
        )
        if document is not None:
            document.status = "CANCELLED"
            document.error_message = "USER_CANCELLED"
        if generation_task is not None and generation_task.status == "PARSING":
            generation_task.status = "PENDING_REVIEW"
            generation_task.stage = "visual_v2_cancelled"
            generation_task.error_message = "PDF Visual Parse V2 cancelled by user"
        await db.flush()
        if commit:
            await db.commit()
        return parse_task

    async def run_visual_parse_v2_task(
        self,
        parse_task_id: str,
        *,
        enable_visual: bool,
        force_reparse: bool,
    ) -> None:
        async with async_session_factory() as db:
            parse_task = await db.get(DocumentParseTask, parse_task_id)
            if parse_task is None:
                logger.warning("document parse task %s disappeared before execution", parse_task_id)
                return
            try:
                await self._run_visual_parse_v2_task(db, parse_task, enable_visual=enable_visual, force_reparse=force_reparse)
                await db.commit()
            except VisualParseCancelled:
                await db.rollback()
                async with async_session_factory() as cancel_db:
                    cancelled_task = await cancel_db.get(DocumentParseTask, parse_task_id)
                    if cancelled_task is not None:
                        document = await cancel_db.get(SourceDocument, cancelled_task.document_id)
                        generation_task = None
                        if document is not None:
                            generation_task = await cancel_db.scalar(
                                select(QuestionGenerationTask).where(
                                    QuestionGenerationTask.id == document.generation_task_id,
                                    QuestionGenerationTask.tenant_id == cancelled_task.tenant_id,
                                )
                            )
                        await self.cancel_parse_task(
                            cancel_db,
                            cancelled_task,
                            document=document,
                            generation_task=generation_task,
                            user_id=cancelled_task.created_by,
                        )
                        await cancel_db.commit()
                logger.info("PDF Visual Parse V2 task cancelled: %s", parse_task_id)
            except Exception as exc:  # noqa: BLE001 - background task boundary records failure
                await db.rollback()
                async with async_session_factory() as failure_db:
                    failure_task = await failure_db.get(DocumentParseTask, parse_task_id)
                    if failure_task is not None:
                        await self.update_progress(
                            failure_db,
                            failure_task,
                            stage="FAILED",
                            status="FAILED",
                            progress_percent=failure_task.progress_percent or 0,
                            error_message=_error_text(exc),
                            message="解析失败",
                            metadata={"failed_stage": failure_task.current_stage, "exception_type": type(exc).__name__},
                        )
                        document = await failure_db.get(SourceDocument, failure_task.document_id)
                        if document is not None:
                            document.status = "FAILED"
                            document.error_message = _error_text(exc)
                        await failure_db.commit()
                logger.exception("PDF Visual Parse V2 task failed: %s", parse_task_id)

    async def _run_visual_parse_v2_task(
        self,
        db: AsyncSession,
        parse_task: DocumentParseTask,
        *,
        enable_visual: bool,
        force_reparse: bool,
    ) -> None:
        if parse_task.status == "CANCELLED" or json_loads(parse_task.metadata_json, {}).get("cancel_requested"):
            await self.cancel_parse_task(db, parse_task, user_id=parse_task.created_by)
            return
        document = await db.scalar(
            select(SourceDocument).where(
                SourceDocument.id == parse_task.document_id,
                SourceDocument.tenant_id == parse_task.tenant_id,
                SourceDocument.deleted_at.is_(None),
            )
        )
        if document is None:
            await self.update_progress(
                db,
                parse_task,
                stage="CANCELLED",
                status="CANCELLED",
                message="源资料不可用，解析任务已取消",
                error_message="SOURCE_DOCUMENT_UNAVAILABLE",
                metadata={"error_code": "SOURCE_DOCUMENT_UNAVAILABLE"},
            )
            return
        generation_task = await db.scalar(
            select(QuestionGenerationTask).where(
                QuestionGenerationTask.id == document.generation_task_id,
                QuestionGenerationTask.tenant_id == parse_task.tenant_id,
                QuestionGenerationTask.deleted_at.is_(None),
            )
        )
        if generation_task is None:
            await self.update_progress(
                db,
                parse_task,
                stage="CANCELLED",
                status="CANCELLED",
                message="源资料所属任务不可用，解析任务已取消",
                error_message="SOURCE_DOCUMENT_UNAVAILABLE",
                metadata={"error_code": "SOURCE_DOCUMENT_UNAVAILABLE"},
            )
            return
        await PdfVisualParseV2Service().parse_document(
            db,
            task=generation_task,
            document=document,
            user_id=parse_task.created_by or "",
            enable_visual=enable_visual,
            force_reparse=force_reparse,
            parse_task=parse_task,
            parse_task_service=self,
        )


def run_visual_parse_v2_task_sync(parse_task_id: str, *, enable_visual: bool, force_reparse: bool) -> None:
    asyncio.run(
        DocumentParseTaskService().run_visual_parse_v2_task(
            parse_task_id,
            enable_visual=enable_visual,
            force_reparse=force_reparse,
        )
    )
