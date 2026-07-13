"""Document-grounded AI question generation endpoints."""

import logging
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends

from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.core.errors import business_error
from app.models.identity import User

router = APIRouter(prefix="/ai/questions", tags=["资料智能出题"])
logger = logging.getLogger(__name__)


@router.post("/generate-from-documents")
async def generate_from_documents(
    user: CurrentUser,
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    data: Annotated[dict[str, Any] | None, Body()] = None,
):
    logger.warning(
        "LEGACY_DOCUMENT_GENERATION_DISABLED endpoint=/api/ai/questions/generate-from-documents "
        "reason=direct_formal_question_write_disabled"
    )
    if isinstance(data, dict):
        workshop_id = data.get("workshop_id") or data.get("workshopId")
        if workshop_id:
            ensure_workshop_access(user, str(workshop_id))
    raise business_error(
        "LEGACY_DOCUMENT_GENERATION_DISABLED",
        "旧文档直接生成正式题链路已停用，请使用 PDF Visual Parse V2、知识块确认和候选题审核流程。",
        410,
    )
