"""FastAPI 应用入口"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth_router,
    content_router,
    document_knowledge_router,
    document_questions_router,
    exam_router,
    exam_tasks_router,
    grading_router,
    identity_router,
    invitations_router,
    knowledge_blocks_router,
    learning_router,
    paper_router,
    paper_versions_router,
    question_router,
    statistics_router,
    storage_router,
    system_router,
    training_router,
    visual_documents_router,
    workforce_router,
)
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.APP_ENV == "prod" and settings.APP_SECRET_KEY.startswith("change-me"):
        raise RuntimeError("生产环境必须配置高强度 APP_SECRET_KEY")
    # 启动
    print(
        f"[{settings.APP_NAME}] 启动中... 环境: {settings.APP_ENV}, AI 模式: {'Mock' if settings.is_mock_ai else 'Real'}"
    )
    from app.database import async_session_factory
    from app.services.ai_config_service import apply_model_configs_from_db

    async with async_session_factory() as db:
        await apply_model_configs_from_db(db)
    yield
    # 关闭
    print(f"[{settings.APP_NAME}] 已关闭")


app = FastAPI(
    title="生产培训智能出题与考试管理 API",
    description="培训资料解析、来源约束 AI 出题、版本化试卷、定向考试与车间成绩分析平台",
    version="1.0.0-rc.1",
    lifespan=lifespan,
    docs_url=None if settings.APP_ENV == "prod" else "/docs",
    redoc_url=None if settings.APP_ENV == "prod" else "/redoc",
    openapi_url=None if settings.APP_ENV == "prod" else "/openapi.json",
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
routers = [
    (auth_router, "/api"),
    (identity_router, "/api"),
    (workforce_router, "/api"),
    (content_router, "/api"),
    (training_router, "/api"),
    (question_router, "/api"),
    (document_knowledge_router, "/api"),
    (visual_documents_router, "/api"),
    (knowledge_blocks_router, "/api"),
    (document_questions_router, "/api"),
    (paper_router, "/api"),
    (paper_versions_router, "/api"),
    (exam_router, "/api"),
    (exam_tasks_router, "/api"),
    (statistics_router, "/api"),
    (storage_router, "/api"),
    (grading_router, "/api"),
    (learning_router, "/api"),
    (invitations_router, "/api"),
    (system_router, "/api"),
]

for router, prefix in routers:
    app.include_router(router, prefix=prefix)


@app.get("/")
async def root():
    return {
        "name": "智能出题与测评小程序 API",
        "version": "1.0.0-rc.1",
        "docs": "/docs",
        "health": "/api/system/health",
    }


@app.get("/api")
async def api_root():
    return {
        "name": "Smart Exam Platform API",
        "version": "1.0.0-rc.1",
        "endpoints": {
            "auth": "/api/auth",
            "organization": "/api/workshops, /api/teams, /api/positions, /api/admin/workers",
            "invitation": "/api/admin/invitations, /api/auth/invitation-register",
            "content": "/api/training-documents",
            "question": "/api/ai/questions/generate-from-documents, /api/questions",
            "paper": "/api/paper-versions",
            "exam": "/api/exam-tasks, /api/worker/exams",
            "statistics": "/api/exam-statistics",
            "system": "/api/system/health, /api/audit-logs, /api/ai/tasks",
        },
    }
