"""Document-grounded AI question generation endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.identity import User
from app.schemas.common import success
from app.schemas.workshop_training import DocumentQuestionGeneration
from app.services.audit_service import add_audit_log
from app.services.document_question_service import generate_document_paper

router = APIRouter(prefix="/ai/questions", tags=["资料智能出题"])
logger = logging.getLogger(__name__)


@router.post("/generate-from-documents")
async def generate_from_documents(
    data: DocumentQuestionGeneration,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    logger.warning(
        "LEGACY_DIRECT_QUESTION_GENERATION_DEPRECATED endpoint=/api/ai/questions/generate-from-documents "
        "reason=direct_formal_question_write"
    )
    ensure_workshop_access(user, data.workshop_id)
    paper, version, task, questions = await generate_document_paper(db, user, data)
    add_audit_log(
        db,
        user,
        "ai_generate",
        "paper_version",
        version.id,
        after={
            "paper_id": paper.id,
            "question_count": len(questions),
            "document_ids": data.document_ids,
            "deprecated": "LEGACY_DIRECT_QUESTION_GENERATION_DEPRECATED",
        },
    )
    return success(
        {
            "task_id": task.id,
            "paper_id": paper.id,
            "paper_version_id": version.id,
            "status": version.status,
            "total_score": version.total_score,
            "question_count": len(questions),
            "question_ids": [question.id for question in questions],
        }
    )
