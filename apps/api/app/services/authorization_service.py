"""Database-backed role and workshop authorization."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import normalized_role
from app.core.errors import business_error
from app.models.access import WorkshopAdminScope
from app.models.identity import User


async def workshop_scope_ids(db: AsyncSession, user: User) -> set[str]:
    if normalized_role(user) == "SYSTEM_ADMIN":
        return set()
    if normalized_role(user) != "WORKSHOP_ADMIN":
        raise business_error("WORKSHOP_ACCESS_DENIED", "无权访问车间数据", 403)
    rows = await db.scalars(select(WorkshopAdminScope.workshop_id).where(WorkshopAdminScope.user_id == user.id))
    return set(rows.all())


async def require_workshop_access(db: AsyncSession, user: User, workshop_id: str) -> None:
    if normalized_role(user) == "SYSTEM_ADMIN":
        return
    if workshop_id not in await workshop_scope_ids(db, user):
        raise business_error("WORKSHOP_ACCESS_DENIED", "无权访问该车间", 403)
