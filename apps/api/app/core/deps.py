"""FastAPI 依赖注入 - 认证、权限、租户上下文"""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_token, hash_password, verify_password
from app.database import get_db
from app.models.identity import User

security_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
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
    if user is None or user.status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]

ROLE_ALIASES = {
    "admin": "ADMIN",
    "super_admin": "ADMIN",
    "teacher": "WORKSHOP_MANAGER",
    "workshop_manager": "WORKSHOP_MANAGER",
    "student": "WORKER",
    "worker": "WORKER",
}


def normalized_role(user: User) -> str:
    if user.is_super_admin:
        return "ADMIN"
    role = (user.role_code or user.user_type or "").strip()
    return ROLE_ALIASES.get(role.lower(), role.upper())


def is_admin(user: User) -> bool:
    return normalized_role(user) == "ADMIN"


def require_roles(*roles: str):
    allowed = {role.upper() for role in roles}

    async def checker(user: CurrentUser) -> User:
        if normalized_role(user) not in allowed:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="当前角色无权执行此操作")
        return user

    return checker


def ensure_workshop_access(user: User, workshop_id: str | None) -> None:
    """ADMIN 可访问租户内全部车间，负责人只能访问其所属车间。"""
    if is_admin(user):
        return
    if normalized_role(user) != "WORKSHOP_MANAGER" or not user.workshop_id or workshop_id != user.workshop_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权访问该车间数据")


def apply_workshop_scope(query, workshop_column, user: User):
    if is_admin(user):
        return query
    if normalized_role(user) != "WORKSHOP_MANAGER" or not user.workshop_id:
        return query.where(False)
    return query.where(workshop_column == user.workshop_id)


def require_permission(*permissions: str):
    """权限检查依赖工厂"""

    async def checker(user: CurrentUser) -> User:
        # 超级管理员拥有所有权限
        if user.is_super_admin:
            return user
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
    if user is None or not verify_password(password, user.hashed_password):
        return None
    if user.status != "active":
        return None
    return user


def init_admin_password(password: str) -> str:
    return hash_password(password)
