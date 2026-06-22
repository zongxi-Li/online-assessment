"""Content 路由 - 文档、解析、知识点"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    require_admin_role,
    require_permission,
)
from app.database import get_db
from app.models.content import (
    Chapter,
    Course,
    Document,
    DocumentVersion,
    KnowledgePoint,
    ParseJob,
)
from app.schemas.common import paginate, success
from app.schemas.content import (
    ChapterOut,
    CourseCreate,
    CourseOut,
    DocumentCreate,
    DocumentOut,
    KnowledgePointCreate,
    KnowledgePointMerge,
    KnowledgePointOut,
    KnowledgePointUpdate,
    ParseJobOut,
)

router = APIRouter(tags=["内容中心"], dependencies=[Depends(require_admin_role)])


# ===== 课程 =====
@router.get("/courses")
async def list_courses(user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(Course).where(Course.tenant_id == user.tenant_id))
    courses = result.scalars().all()
    return success([CourseOut.model_validate(c).model_dump() for c in courses])


@router.post("/courses")
async def create_course(
    data: CourseCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.create"))],
):
    course = Course(
        tenant_id=user.tenant_id,
        name=data.name,
        code=data.code,
        description=data.description,
        created_by=user.id,
    )
    db.add(course)
    await db.flush()
    return success(CourseOut.model_validate(course).model_dump())


# ===== 文档 =====
@router.get("/documents")
async def list_documents(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    course_id: str | None = None,
):
    query = select(Document).where(Document.tenant_id == user.tenant_id, Document.deleted_at.is_(None))
    query = apply_workshop_scope(query, Document.workshop_id, user)
    if course_id:
        query = query.where(Document.course_id == course_id)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    docs = result.scalars().all()
    return success(paginate([DocumentOut.model_validate(d).model_dump() for d in docs], total, page, page_size))


@router.post("/documents")
async def create_document(
    data: DocumentCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.create"))],
):
    doc = Document(
        tenant_id=user.tenant_id,
        workshop_id=user.workshop_id,
        course_id=data.course_id,
        title=data.title,
        file_type=data.file_type,
        file_size=data.file_size,
        file_hash=data.file_hash,
        original_filename=data.original_filename,
        storage_key=data.storage_key,
        created_by=user.id,
    )
    db.add(doc)
    await db.flush()
    # 创建初始版本
    version = DocumentVersion(
        tenant_id=user.tenant_id,
        document_id=doc.id,
        version_number=1,
        storage_key=data.storage_key,
        file_hash=data.file_hash,
    )
    db.add(version)
    return success(DocumentOut.model_validate(doc).model_dump())


@router.post("/documents/{document_id}/parse")
async def parse_document(
    document_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.parse"))],
):
    result = await db.execute(
        select(Document).where(Document.id == document_id, Document.tenant_id == user.tenant_id)
    )
    doc = result.scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    ensure_workshop_access(user, doc.workshop_id)
    # 获取最新版本
    ver_result = await db.execute(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == document_id)
        .order_by(DocumentVersion.version_number.desc())
        .limit(1)
    )
    version = ver_result.scalar_one_or_none()
    if version is None:
        raise HTTPException(status_code=400, detail="文档版本不存在")
    # 创建解析任务
    job = ParseJob(
        tenant_id=user.tenant_id,
        document_id=document_id,
        document_version_id=version.id,
        status="queued",
        idempotency_key=f"parse-{document_id}-{version.version_number}",
    )
    db.add(job)
    await db.flush()
    doc.status = "parsing"
    # 异步执行解析（Mock 模式同步执行）
    from app.services.content_service import run_parse_job_sync

    await run_parse_job_sync(db, job.id, user.tenant_id)
    return success(ParseJobOut.model_validate(job).model_dump())


@router.get("/parse-jobs/{job_id}")
async def get_parse_job(
    job_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(ParseJob).where(ParseJob.id == job_id))
    job = result.scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="解析任务不存在")
    document = await db.get(Document, job.document_id)
    if document is None or document.tenant_id != user.tenant_id:
        raise HTTPException(status_code=404, detail="解析任务不存在")
    ensure_workshop_access(user, document.workshop_id)
    return success(ParseJobOut.model_validate(job).model_dump())


# ===== 章节 =====
@router.get("/courses/{course_id}/chapters")
async def list_chapters(
    course_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(
        select(Chapter)
        .where(Chapter.tenant_id == user.tenant_id, Chapter.course_id == course_id)
        .order_by(Chapter.sort_order)
    )
    chapters = result.scalars().all()
    return success([ChapterOut.model_validate(c).model_dump() for c in chapters])


# ===== 知识点 =====
@router.get("/knowledge-points")
async def list_knowledge_points(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    course_id: str | None = None,
    chapter_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
):
    query = select(KnowledgePoint).where(KnowledgePoint.tenant_id == user.tenant_id)
    if course_id:
        query = query.where(KnowledgePoint.course_id == course_id)
    if chapter_id:
        query = query.where(KnowledgePoint.chapter_id == chapter_id)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    points = result.scalars().all()
    items = []
    for p in points:
        d = KnowledgePointOut.model_validate(p).model_dump()
        try:
            d["cognitive_levels"] = json.loads(p.cognitive_levels or "[]")
            d["prerequisites"] = json.loads(p.prerequisites or "[]")
            d["tags"] = json.loads(p.tags or "[]")
        except Exception:
            pass
        items.append(d)
    return success(paginate(items, total, page, page_size))


@router.post("/knowledge-points")
async def create_knowledge_point(
    data: KnowledgePointCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.create"))],
):
    kp = KnowledgePoint(
        tenant_id=user.tenant_id,
        course_id=data.course_id,
        chapter_id=data.chapter_id,
        name=data.name,
        canonical_name=data.canonical_name,
        description=data.description,
        importance=data.importance,
        cognitive_levels=json.dumps(data.cognitive_levels),
        prerequisites=json.dumps(data.prerequisites),
        tags=json.dumps(data.tags),
    )
    db.add(kp)
    await db.flush()
    return success(KnowledgePointOut.model_validate(kp).model_dump())


@router.patch("/knowledge-points/{kp_id}")
async def update_knowledge_point(
    kp_id: str,
    data: KnowledgePointUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.edit"))],
):
    result = await db.execute(
        select(KnowledgePoint).where(KnowledgePoint.id == kp_id, KnowledgePoint.tenant_id == user.tenant_id)
    )
    kp = result.scalar_one_or_none()
    if kp is None:
        raise HTTPException(status_code=404, detail="知识点不存在")
    if data.name is not None:
        kp.name = data.name
    if data.description is not None:
        kp.description = data.description
    if data.importance is not None:
        kp.importance = data.importance
    if data.cognitive_levels is not None:
        kp.cognitive_levels = json.dumps(data.cognitive_levels)
    if data.status is not None:
        kp.status = data.status
    if data.tags is not None:
        kp.tags = json.dumps(data.tags)
    kp.version += 1
    await db.flush()
    return success(KnowledgePointOut.model_validate(kp).model_dump())


@router.post("/knowledge-points/merge")
async def merge_knowledge_points(
    data: KnowledgePointMerge,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_permission("content.edit"))],
):
    for src_id in data.source_ids:
        result = await db.execute(
            select(KnowledgePoint).where(
                KnowledgePoint.id == src_id,
                KnowledgePoint.tenant_id == user.tenant_id,
            )
        )
        kp = result.scalar_one_or_none()
        if kp:
            kp.status = "deprecated"
    return success({"merged": len(data.source_ids)})
