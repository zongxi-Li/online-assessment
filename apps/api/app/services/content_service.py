"""Content 服务 - 文档解析、知识点提取"""

import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.gateway import gateway
from app.models.content import (
    Chapter,
    Document,
    DocumentVersion,
    KnowledgeChunk,
    KnowledgePoint,
    ParseJob,
)


async def run_parse_job_sync(db: AsyncSession, job_id: str, tenant_id: str):
    """同步执行解析任务（Mock 模式）"""
    result = await db.execute(select(ParseJob).where(ParseJob.id == job_id))
    job = result.scalar_one_or_none()
    if job is None:
        return

    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    job.progress = 10
    job.stage = "ingest"
    await db.flush()

    # 获取文档版本
    ver_result = await db.execute(
        select(DocumentVersion).where(DocumentVersion.id == job.document_version_id)
    )
    version = ver_result.scalar_one_or_none()
    if version is None:
        job.status = "failed"
        job.error_message = "文档版本不存在"
        job.finished_at = datetime.now(timezone.utc)
        return

    # Mock: 模拟提取文本
    mock_text = """
# 第一章 概述
本章介绍基本概念和原理。

## 1.1 基本概念
基本概念是学习的基础，需要深入理解。

## 1.2 核心原理
核心原理是解决问题的关键。

# 第二章 应用方法
本章介绍具体应用。

## 2.1 实践方法
实践方法包括步骤一、步骤二。

## 2.2 注意事项
注意事项包括常见错误和避免方法。
"""
    version.extracted_text = mock_text
    version.parsed_status = "extracted"
    job.progress = 30
    job.stage = "extract"
    await db.flush()

    # 章节识别
    job.progress = 50
    job.stage = "structure"
    chapters_data = [
        {"title": "第一章 概述", "level": 1, "sort": 1},
        {"title": "1.1 基本概念", "level": 2, "sort": 2},
        {"title": "1.2 核心原理", "level": 2, "sort": 3},
        {"title": "第二章 应用方法", "level": 1, "sort": 4},
        {"title": "2.1 实践方法", "level": 2, "sort": 5},
        {"title": "2.2 注意事项", "level": 2, "sort": 6},
    ]
    # 获取文档关联的课程
    doc_result = await db.execute(select(Document).where(Document.id == job.document_id))
    doc = doc_result.scalar_one_or_none()
    course_id = doc.course_id if doc else None

    if course_id:
        for ch_data in chapters_data:
            chapter = Chapter(
                tenant_id=tenant_id,
                course_id=course_id,
                document_version_id=version.id,
                title=ch_data["title"],
                level=ch_data["level"],
                sort_order=ch_data["sort"],
            )
            db.add(chapter)
    await db.flush()

    # 知识点提取
    job.progress = 70
    job.stage = "knowledge"
    knowledge_points = gateway.extract_knowledge_points(mock_text)
    if course_id:
        for kp_data in knowledge_points:
            kp = KnowledgePoint(
                tenant_id=tenant_id,
                course_id=course_id,
                name=kp_data["name"],
                description=kp_data.get("description"),
                importance=kp_data.get("importance", 3),
                cognitive_levels=json.dumps(kp_data.get("cognitive_levels", ["remember", "understand"])),
                status="confirmed",
            )
            db.add(kp)
            # 创建知识切块
            chunk = KnowledgeChunk(
                tenant_id=tenant_id,
                knowledge_point_id=kp.id,
                document_version_id=version.id,
                content=kp_data.get("description", f"关于{kp_data['name']}的内容"),
                chunk_index=0,
                page_number=1,
            )
            db.add(chunk)
    await db.flush()

    # 完成
    job.progress = 100
    job.stage = "completed"
    job.status = "succeeded"
    job.finished_at = datetime.now(timezone.utc)
    job.message = "解析完成"

    # 更新文档状态
    if doc:
        doc.status = "parsed"
        doc.page_count = 10  # Mock
    await db.flush()
