"""System 路由 - 健康检查、审计、AI 任务、通知"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, apply_workshop_scope, normalized_role, require_admin_role, require_roles
from app.database import get_db
from app.models.aiops import AICall, AITask
from app.models.platform import AuditLog, Notification, SystemConfig
from app.models.question import QuestionGenerationTask
from app.schemas.ai_config import (
    AIConfigTest,
    AIConfigUpdate,
    ModelChannelConfigTest,
    ModelChannelConfigUpdate,
)
from app.schemas.common import paginate, success
from app.services.ai_config_service import (
    public_ai_config,
    public_model_configs,
    save_ai_config,
    save_model_channel_config,
    test_ai_config,
    test_model_channel_config,
)
from app.services.audit_service import add_audit_log

router = APIRouter(tags=["系统管理"])


@router.get("/system/health")
async def health_check():
    """健康检查 - 无需认证"""
    from app.config import settings

    return success(
        {
            "status": "healthy",
            "env": settings.APP_ENV,
            "ai_mode": "mock" if settings.is_mock_ai else "real",
            "version": "1.0.0-rc.1",
        }
    )


@router.get("/audit-logs")
async def list_audit_logs(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    resource_type: str | None = None,
    action: str | None = None,
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    query = select(AuditLog).where(AuditLog.tenant_id == user.tenant_id)
    if resource_type:
        query = query.where(AuditLog.resource_type == resource_type)
    if action:
        query = query.where(AuditLog.action == action)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(
        query.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    logs = result.scalars().all()
    return success(
        paginate(
            [
                {
                    "id": log.id,
                    "user_id": log.user_id,
                    "user_name": log.user_name,
                    "action": log.action,
                    "resource_type": log.resource_type,
                    "resource_id": log.resource_id,
                    "ip_address": log.ip_address,
                    "reason": log.reason,
                    "created_at": log.created_at.isoformat() if log.created_at else None,
                }
                for log in logs
            ],
            total,
            page,
            page_size,
        )
    )


@router.get("/ai/tasks")
async def list_ai_tasks(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = None,
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    common_tasks = select(
        AITask.id.label("id"), AITask.task_type.label("task_type"), AITask.status.label("status"),
        AITask.progress.label("progress"), AITask.stage.label("stage"), AITask.model_used.label("model_used"),
        (AITask.tokens_input + AITask.tokens_output).label("tokens_used"), AITask.cost.label("cost"),
        AITask.latency_ms.label("latency_ms"), AITask.error_message.label("error_message"),
        AITask.created_at.label("created_at"),
    ).where(AITask.tenant_id == user.tenant_id)
    generation_tasks = select(
        QuestionGenerationTask.id.label("id"), literal("question_generate").label("task_type"),
        QuestionGenerationTask.status.label("status"), QuestionGenerationTask.progress.label("progress"),
        QuestionGenerationTask.stage.label("stage"), QuestionGenerationTask.model_used.label("model_used"),
        QuestionGenerationTask.tokens_used.label("tokens_used"), QuestionGenerationTask.cost.label("cost"),
        literal(0).label("latency_ms"), QuestionGenerationTask.error_message.label("error_message"),
        QuestionGenerationTask.created_at.label("created_at"),
    ).where(
        QuestionGenerationTask.tenant_id == user.tenant_id,
        QuestionGenerationTask.deleted_at.is_(None),
    )
    if status:
        common_tasks = common_tasks.where(AITask.status == status)
        generation_tasks = generation_tasks.where(QuestionGenerationTask.status == status)

    combined = union_all(common_tasks, generation_tasks).subquery()
    total = await db.scalar(select(func.count()).select_from(combined)) or 0
    rows = (
        await db.execute(
            select(combined).order_by(combined.c.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
        )
    ).mappings().all()
    items = [
        {**dict(row), "created_at": row["created_at"].isoformat() if row["created_at"] else None}
        for row in rows
    ]
    return success(paginate(items, total, page, page_size))


@router.get("/ai/calls")
async def list_ai_calls(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    query = select(AICall).where(AICall.tenant_id == user.tenant_id)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.order_by(AICall.created_at.desc()).offset((page - 1) * page_size).limit(page_size))
    calls = result.scalars().all()
    # 汇总统计
    stats_result = await db.execute(
        select(
            func.sum(AICall.cost).label("total_cost"),
            func.sum(AICall.tokens_input + AICall.tokens_output).label("total_tokens"),
            func.count().label("total_calls"),
        ).where(AICall.tenant_id == user.tenant_id)
    )
    stats = stats_result.one()
    return success(
        {
            "items": [
                {
                    "id": c.id,
                    "model": c.model,
                    "task_type": c.task_type,
                    "tokens_input": c.tokens_input,
                    "tokens_output": c.tokens_output,
                    "cost": c.cost,
                    "latency_ms": c.latency_ms,
                    "status": c.status,
                    "created_at": c.created_at.isoformat() if c.created_at else None,
                }
                for c in calls
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
            "summary": {
                "total_cost": float(stats.total_cost or 0),
                "total_tokens": int(stats.total_tokens or 0),
                "total_calls": int(stats.total_calls or 0),
            },
        }
    )


@router.get("/notifications")
async def list_notifications(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    is_read: bool | None = None,
):
    query = select(Notification).where(Notification.user_id == user.id)
    if is_read is not None:
        query = query.where(Notification.is_read == is_read)
    result = await db.execute(query.order_by(Notification.created_at.desc()).limit(50))
    notifications = result.scalars().all()
    return success(
        [
            {
                "id": n.id,
                "title": n.title,
                "content": n.content,
                "notification_type": n.notification_type,
                "is_read": n.is_read,
                "link": n.link,
                "created_at": n.created_at.isoformat() if n.created_at else None,
            }
            for n in notifications
        ]
    )


@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    from datetime import datetime, timezone

    result = await db.execute(
        select(Notification).where(Notification.id == notification_id, Notification.user_id == user.id)
    )
    n = result.scalar_one_or_none()
    if n is None:
        raise HTTPException(status_code=404, detail="通知不存在")
    n.is_read = True
    n.read_at = datetime.now(timezone.utc)
    await db.flush()
    return success({"id": notification_id, "is_read": True})


@router.get("/system/configs")
async def list_configs(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    result = await db.execute(select(SystemConfig))
    configs = result.scalars().all()
    return success(
        [
            {
                "id": c.id,
                "key": c.key,
                "value": "********" if "api_key" in c.key or "token" in c.key or "secret" in c.key else c.value,
                "value_type": c.value_type,
                "description": c.description,
                "category": c.category,
            }
            for c in configs
        ]
    )


@router.get("/system/ai-config")
async def get_shared_ai_config(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    return success(await public_ai_config(db))


@router.put("/system/ai-config")
async def update_shared_ai_config(
    data: AIConfigUpdate,
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    before = await public_ai_config(db)
    result = await save_ai_config(db, data)
    forwarded = request.headers.get("x-forwarded-for")
    request_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else None)
    add_audit_log(
        db, user, "update", "ai_config", "shared", before=before, after=result, request_ip=request_ip,
    )
    return success(result)


@router.post("/system/ai-config/test")
async def test_shared_ai_config(
    data: AIConfigTest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    try:
        return success(await test_ai_config(db, data))
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"模型连接失败：{str(exc)[:300]}") from exc


@router.get("/system/model-configs")
async def get_model_configs(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    return success(await public_model_configs(db))


@router.put("/system/model-configs/{channel}")
async def update_model_config(
    channel: str,
    data: ModelChannelConfigUpdate,
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    try:
        before = (await public_model_configs(db)).get(channel)
        result = await save_model_channel_config(db, channel, data)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    forwarded = request.headers.get("x-forwarded-for")
    request_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else None)
    add_audit_log(
        db, user, "update", "ai_config", channel, before=before, after=result, request_ip=request_ip,
    )
    return success(result)


@router.post("/system/model-configs/{channel}/test")
async def test_model_config(
    channel: str,
    data: ModelChannelConfigTest,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_roles("ADMIN"))] = None,
):
    try:
        return success(await test_model_channel_config(db, channel, data))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"模型连接失败：{str(exc)[:300]}") from exc


# ===== 工作台 =====
@router.get("/dashboard")
async def dashboard(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[CurrentUser, Depends(require_admin_role)],
):
    """管理后台工作台 - 统计概览"""
    from app.models.content import Document, KnowledgePoint
    from app.models.exam import Exam
    from app.models.identity import User as UserModel
    from app.models.question import Question, QuestionGenerationTask

    # 题目统计
    question_query = apply_workshop_scope(
        select(Question).where(Question.tenant_id == user.tenant_id), Question.workshop_id, user
    )
    q_count = (
        await db.execute(
            select(func.count()).select_from(question_query.subquery())
        )
    ).scalar()
    q_published = (
        await db.execute(
            select(func.count()).select_from(
                apply_workshop_scope(
                    select(Question).where(
                        Question.tenant_id == user.tenant_id,
                        Question.status == "published",
                    ),
                    Question.workshop_id,
                    user,
                ).subquery()
            )
        )
    ).scalar()
    q_pending = (
        await db.execute(
            select(func.count()).select_from(
                apply_workshop_scope(
                    select(Question).where(
                        Question.tenant_id == user.tenant_id,
                        Question.status == "pending_review",
                    ),
                    Question.workshop_id,
                    user,
                ).subquery()
            )
        )
    ).scalar()

    # 考试统计
    exam_query = apply_workshop_scope(
        select(Exam).where(Exam.tenant_id == user.tenant_id), Exam.workshop_id, user
    )
    exam_count = (
        await db.execute(
            select(func.count()).select_from(exam_query.subquery())
        )
    ).scalar()
    exam_active = (
        await db.execute(
            select(func.count()).select_from(
                apply_workshop_scope(
                    select(Exam).where(
                        Exam.tenant_id == user.tenant_id,
                        Exam.status.in_(["published", "in_progress", "NOT_STARTED", "IN_PROGRESS"]),
                    ),
                    Exam.workshop_id,
                    user,
                ).subquery()
            )
        )
    ).scalar()

    # 文档统计
    document_query = apply_workshop_scope(
        select(Document).where(Document.tenant_id == user.tenant_id), Document.workshop_id, user
    )
    doc_count = (
        await db.execute(
            select(func.count()).select_from(document_query.subquery())
        )
    ).scalar()

    # 知识点统计
    kp_count = 0
    if normalized_role(user) == "SYSTEM_ADMIN":
        kp_count = (
            await db.execute(
                select(func.count()).select_from(
                    select(KnowledgePoint).where(KnowledgePoint.tenant_id == user.tenant_id).subquery()
                )
            )
        ).scalar()

    # 用户统计
    user_query = apply_workshop_scope(
        select(UserModel).where(UserModel.tenant_id == user.tenant_id), UserModel.workshop_id, user
    )
    user_count = (
        await db.execute(
            select(func.count()).select_from(user_query.subquery())
        )
    ).scalar()

    # AI 任务统计
    task_query = apply_workshop_scope(
        select(QuestionGenerationTask).where(
            QuestionGenerationTask.tenant_id == user.tenant_id,
            QuestionGenerationTask.status.in_(["queued", "running"]),
        ),
        QuestionGenerationTask.workshop_id,
        user,
    )
    ai_running = (
        await db.execute(
            select(func.count()).select_from(task_query.subquery())
        )
    ).scalar()

    return success(
        {
            "questions": {"total": q_count, "published": q_published, "pending_review": q_pending},
            "exams": {"total": exam_count, "active": exam_active},
            "documents": doc_count,
            "knowledge_points": kp_count,
            "users": user_count,
            "ai_tasks_running": ai_running,
        }
    )
