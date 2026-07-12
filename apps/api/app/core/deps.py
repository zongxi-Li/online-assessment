"""FastAPI 依赖注入 - 认证、权限、租户上下文"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token, hash_password, verify_password
from app.database import get_db
from app.models.identity import User

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(security_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    if creds is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未提供认证令牌")
    payload = decode_token(creds.credentials)
    if payload is None or payload.get("type") != "access":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="令牌无效或已过期")
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="令牌内容无效")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or user.status.upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    if user.must_change_password and request.url.path not in {
        "/api/auth/me",
        "/api/auth/me/profile",
        "/api/auth/change-password",
    }:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "PASSWORD_CHANGE_REQUIRED", "message": "首次登录必须先修改密码"},
        )
    from app.models.access import WorkerProfile, WorkshopAdminScope

    role = normalized_role(user)
    if role == "WORKSHOP_ADMIN":
        scope_ids = (
            await db.execute(select(WorkshopAdminScope.workshop_id).where(WorkshopAdminScope.user_id == user.id))
        ).scalars().all()
        user._workshop_scope_ids = set(scope_ids)
    elif role == "WORKER":
        profile = await db.scalar(
            select(WorkerProfile).where(WorkerProfile.user_id == user.id, WorkerProfile.deleted_at.is_(None))
        )
        if profile and profile.employment_status in {"DISABLED", "RESIGNED"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="工人档案已停用或离职")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]

ROLE_ALIASES = {
    "admin": "SYSTEM_ADMIN",
    "super_admin": "SYSTEM_ADMIN",
    "system_admin": "SYSTEM_ADMIN",
    "workshop_manager": "WORKSHOP_ADMIN",
    "workshop_admin": "WORKSHOP_ADMIN",
    "worker": "WORKER",
}

ROLE_NAME_ALIASES = {"ADMIN": "SYSTEM_ADMIN", "WORKSHOP_MANAGER": "WORKSHOP_ADMIN"}


def normalized_role(user: User) -> str:
    role = (user.role_code or user.user_type or "").strip()
    return ROLE_ALIASES.get(role.lower(), role.upper())


def is_admin(user: User) -> bool:
    return normalized_role(user) == "SYSTEM_ADMIN"


def require_roles(*roles: str):
    allowed = {ROLE_NAME_ALIASES.get(role.upper(), role.upper()) for role in roles}

    async def checker(user: CurrentUser) -> User:
        if normalized_role(user) not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="当前角色无权执行此操作")
        return user

    return checker


def ensure_workshop_access(user: User, workshop_id: str | None) -> None:
    """System admins have global scope; workshop admins use database scopes."""
    if is_admin(user):
        return
    scope_ids = getattr(user, "_workshop_scope_ids", {user.workshop_id} if user.workshop_id else set())
    if normalized_role(user) != "WORKSHOP_ADMIN" or workshop_id not in scope_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该车间数据")


def apply_workshop_scope(query, workshop_column, user: User):
    if is_admin(user):
        return query
    scope_ids = getattr(user, "_workshop_scope_ids", {user.workshop_id} if user.workshop_id else set())
    if normalized_role(user) != "WORKSHOP_ADMIN" or not scope_ids:
        return query.where(False)
    return query.where(workshop_column.in_(scope_ids))


def require_permission(*permissions: str):
    """权限检查依赖工厂"""

    async def checker(user: CurrentUser) -> User:
        user_perms = set(user.permission_list)
        if "*" in user_perms:
            return user
        for perm in permissions:
            if perm not in user_perms:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"缺少权限: {perm}",
                )
        return user

    return checker


async def authenticate_user(db: AsyncSession, username: str, password: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    user = result.scalar_one_or_none()
    if user is None:
        normalized_username = username.strip().upper()
        result = await db.execute(
            select(User).where(
                User.username == normalized_username,
                User.role_code == "WORKER",
                User.deleted_at.is_(None),
            )
        )
        user = result.scalar_one_or_none()
    if user is None or not verify_password(password, user.hashed_password):
        return None
    if user.status.upper() != "ACTIVE":
        return None
    return user


require_system_admin = require_roles("SYSTEM_ADMIN")
require_admin_role = require_roles("SYSTEM_ADMIN", "WORKSHOP_ADMIN")


def init_admin_password(password: str) -> str:
    return hash_password(password)
