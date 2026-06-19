"""Workshop-scoped statistics and Excel export."""

from io import BytesIO
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, ensure_workshop_access, require_roles
from app.database import get_db
from app.models.exam import Exam
from app.models.identity import User
from app.models.operations import ExportRecord
from app.schemas.common import success
from app.services.audit_service import add_audit_log
from app.services.statistics_service import build_statistics_workbook, exam_statistics

router = APIRouter(prefix="/exam-statistics", tags=["成绩统计"])


async def _scoped_exam(db: AsyncSession, user: User, exam_id: str) -> Exam:
    exam = await db.scalar(
        select(Exam).where(Exam.id == exam_id, Exam.tenant_id == user.tenant_id, Exam.deleted_at.is_(None))
    )
    if exam is None:
        raise HTTPException(status_code=404, detail="考试不存在")
    ensure_workshop_access(user, exam.workshop_id)
    return exam


@router.get("/{exam_id}")
async def get_exam_statistics(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    return success(await exam_statistics(db, await _scoped_exam(db, user, exam_id)))


@router.get("/{exam_id}/export")
async def export_exam_statistics(
    exam_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    exam = await _scoped_exam(db, user, exam_id)
    stats = await exam_statistics(db, exam)
    content = build_statistics_workbook(stats)
    file_name = f"{exam.name}-成绩统计.xlsx"
    record = ExportRecord(
        tenant_id=user.tenant_id,
        workshop_id=exam.workshop_id,
        exam_id=exam.id,
        export_type="EXAM_FULL",
        status="COMPLETED",
        file_name=file_name,
        row_count=len(stats["people"]),
        created_by=user.id,
    )
    db.add(record)
    await db.flush()
    add_audit_log(db, user, "export", "exam_result", exam.id, after={"export_record_id": record.id})
    return StreamingResponse(
        BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(file_name)}"},
    )
