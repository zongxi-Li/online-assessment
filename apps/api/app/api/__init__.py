"""API 路由包"""

from app.api.auth import router as auth_router
from app.api.content import router as content_router
from app.api.document_images import router as document_images_router
from app.api.document_knowledge import router as document_knowledge_router
from app.api.document_questions import router as document_questions_router
from app.api.exam import router as exam_router
from app.api.exam_tasks import router as exam_tasks_router
from app.api.grading import router as grading_router
from app.api.identity import router as identity_router
from app.api.image_questions import router as image_questions_router
from app.api.invitations import router as invitations_router
from app.api.learning import router as learning_router
from app.api.media_assets import router as media_assets_router
from app.api.paper import router as paper_router
from app.api.paper_versions import router as paper_versions_router
from app.api.question import router as question_router
from app.api.statistics import router as statistics_router
from app.api.storage import router as storage_router
from app.api.system import router as system_router
from app.api.training import router as training_router
from app.api.workforce import router as workforce_router

__all__ = [
    "auth_router",
    "identity_router",
    "content_router",
    "question_router",
    "paper_router",
    "exam_router",
    "exam_tasks_router",
    "grading_router",
    "image_questions_router",
    "learning_router",
    "media_assets_router",
    "invitations_router",
    "system_router",
    "workforce_router",
    "training_router",
    "document_questions_router",
    "document_knowledge_router",
    "document_images_router",
    "paper_versions_router",
    "statistics_router",
    "storage_router",
]
