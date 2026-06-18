"""FastAPI 应用入口"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    auth_router,
    content_router,
    exam_router,
    grading_router,
    identity_router,
    learning_router,
    paper_router,
    question_router,
    system_router,
)
from app.config import settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动
    print(
        f"[{settings.APP_NAME}] 启动中... 环境: {settings.APP_ENV}, AI 模式: {'Mock' if settings.is_mock_ai else 'Real'}"
    )
    yield
    # 关闭
    print(f"[{settings.APP_NAME}] 已关闭")


app = FastAPI(
    title="智能出题与测评小程序 API",
    description="文档解析、AI 出题、题库管理、组卷、考试、阅卷、学习分析一体化平台",
    version="1.0.0-rc.1",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
routers = [
    (auth_router, "/api"),
    (identity_router, "/api"),
    (content_router, "/api"),
    (question_router, "/api"),
    (paper_router, "/api"),
    (exam_router, "/api"),
    (grading_router, "/api"),
    (learning_router, "/api"),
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
            "identity": "/api/organizations, /api/classes, /api/users, /api/roles",
            "content": "/api/documents, /api/knowledge-points, /api/courses",
            "question": "/api/questions, /api/question-generation-tasks, /api/style-profiles",
            "paper": "/api/paper-blueprints, /api/papers",
            "exam": "/api/exams, /api/me/exams, /api/attempts",
            "grading": "/api/grading-tasks, /api/submissions",
            "learning": "/api/me/wrong-questions, /api/me/learning-report, /api/me/recommendations",
            "system": "/api/system/health, /api/audit-logs, /api/ai/tasks",
        },
    }
