"""Training document parsing and source chunk persistence."""

import asyncio
import hashlib
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.content import Document, DocumentVersion, ParseJob
from app.models.training import DocumentChunk
from app.services.document_parser import chunk_pages, extract_pages
from app.services.storage_service import get_object


async def run_parse_job_sync(db: AsyncSession, job_id: str, tenant_id: str) -> None:
    job = await db.scalar(select(ParseJob).where(ParseJob.id == job_id, ParseJob.tenant_id == tenant_id))
    if job is None:
        return
    document = await db.scalar(
        select(Document).where(Document.id == job.document_id, Document.tenant_id == tenant_id)
    )
    version = await db.scalar(
        select(DocumentVersion).where(
            DocumentVersion.id == job.document_version_id, DocumentVersion.tenant_id == tenant_id
        )
    )
    if document is None or version is None:
        job.status = "failed"
        job.error_message = "资料或版本不存在"
        return

    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    job.stage = "extract"
    job.progress = 10
    document.status = "PARSING"
    version.parsed_status = "PARSING"
    await db.flush()

    try:
        content = await get_object(version.storage_key)
        pages = await asyncio.to_thread(extract_pages, content, document.file_type)
        chunks = chunk_pages(pages)
        if not chunks:
            raise ValueError("未从文件中识别到可用于出题的文字")

        old_chunks = (
            await db.execute(
                select(DocumentChunk).where(
                    DocumentChunk.document_version_id == version.id,
                )
            )
        ).scalars().all()
        old_by_index = {chunk.chunk_index: chunk for chunk in old_chunks}
        now = datetime.now(timezone.utc)
        for old in old_chunks:
            old.deleted_at = now
            old.updated_by = document.created_by

        for index, (page_number, text) in enumerate(chunks):
            chunk = old_by_index.get(index)
            if chunk is None:
                chunk = DocumentChunk(
                    tenant_id=tenant_id,
                    document_id=document.id,
                    document_version_id=version.id,
                    workshop_id=document.workshop_id,
                    chunk_index=index,
                    created_by=document.created_by,
                )
                db.add(chunk)
            chunk.page_number = page_number
            chunk.content = text
            chunk.content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            chunk.deleted_at = None
            chunk.updated_by = document.created_by

        extracted_text = "\n\n".join(text for _, text in pages if text.strip())
        version.extracted_text = extracted_text
        version.page_count = len(pages)
        version.parsed_status = "PARSED"
        document.parsed_text = extracted_text
        document.page_count = len(pages)
        document.status = "PARSED"
        job.progress = 100
        job.stage = "completed"
        job.status = "succeeded"
        job.message = f"解析完成，共 {len(pages)} 页、{len(chunks)} 个内容切块"
    except Exception as exc:
        document.status = "PARSE_FAILED"
        version.parsed_status = "PARSE_FAILED"
        job.status = "failed"
        job.error_code = "DOCUMENT_PARSE_FAILED"
        job.error_message = str(exc)
        job.message = "解析失败"
    finally:
        job.finished_at = datetime.now(timezone.utc)
        await db.flush()
