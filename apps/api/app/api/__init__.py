"""API 路由包"""

from app.api.auth import router as auth_router
from app.api.content import router as content_router
from app.api.exam import router as exam_router
from app.api.grading import router as grading_router
from app.api.identity import router as identity_router
from app.api.learning import router as learning_router
from app.api.paper import router as paper_router
from app.api.question import router as question_router
from app.api.system import router as system_router

__all__ = [
    "auth_router",
    "identity_router",
    "content_router",
    "question_router",
    "paper_router",
    "exam_router",
    "grading_router",
    "learning_router",
    "system_router",
]
