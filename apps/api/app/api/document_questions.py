"""Document-grounded AI question generation endpoints."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import business_error
from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.identity import User
from app.schemas.workshop_training import DocumentQuestionGeneration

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
        "LEGACY_DOCUMENT_GENERATION_DISABLED endpoint=/api/ai/questions/generate-from-documents "
        "reason=direct_formal_question_write_disabled"
    )
    ensure_workshop_access(user, data.workshop_id)
    raise business_error(
        "LEGACY_DOCUMENT_GENERATION_DISABLED",
        "旧文档直接生成正式题链路已停用，请使用 PDF Visual Parse V2、知识块确认和候选题审核流程。",
        410,
    )
