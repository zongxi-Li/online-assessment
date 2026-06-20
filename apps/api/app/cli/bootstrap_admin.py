"""Create the first SYSTEM_ADMIN from environment variables."""

import asyncio
import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.permissions import role_permissions
from app.core.security import hash_password
from app.database import async_session_factory
from app.models.identity import Tenant, User
from app.models.platform import AuditLog


def _validate_inputs(username: str, phone: str, password: str) -> None:
    missing = [name for name, value in {
        "INITIAL_ADMIN_USERNAME": username,
        "INITIAL_ADMIN_PHONE": phone,
        "INITIAL_ADMIN_PASSWORD": password,
    }.items() if not value]
    if missing:
        raise RuntimeError(f"缺少必要环境变量: {', '.join(missing)}")
    if len(password) < 12 or not all((
        any(ch.islower() for ch in password),
        any(ch.isupper() for ch in password),
        any(ch.isdigit() for ch in password),
        any(not ch.isalnum() for ch in password),
    )):
        raise RuntimeError("INITIAL_ADMIN_PASSWORD 至少 12 位，且必须包含大小写字母、数字和特殊字符")
    if len(phone) != 11 or not phone.isdigit() or not phone.startswith("1"):
        raise RuntimeError("INITIAL_ADMIN_PHONE 格式不正确")


async def bootstrap_initial_admin(
    db: AsyncSession,
    username: str,
    phone: str,
    password: str,
) -> User:
    _validate_inputs(username, phone, password)
    existing_count = await db.scalar(
        select(func.count()).select_from(User).where(
            User.role_code == "SYSTEM_ADMIN", User.status == "ACTIVE", User.deleted_at.is_(None)
        )
    ) or 0
    if existing_count:
        raise RuntimeError("系统已存在 SYSTEM_ADMIN，禁止重复初始化")
    if await db.scalar(select(User.id).where((User.username == username) | (User.phone == phone))):
        raise RuntimeError("用户名或手机号已存在")
    tenant = await db.scalar(select(Tenant).order_by(Tenant.created_at).limit(1))
    if tenant is None:
        raise RuntimeError("系统尚未初始化基础租户，请先运行 python -m app.seed")
    user = User(
        tenant_id=tenant.id,
        username=username,
        phone=phone,
        display_name=username,
        hashed_password=hash_password(password),
        role_code="SYSTEM_ADMIN",
        user_type="system_admin",
        status="ACTIVE",
        permissions=json.dumps(role_permissions("SYSTEM_ADMIN")),
        is_super_admin=False,
        must_change_password=True,
    )
    db.add(user)
    await db.flush()
    db.add(
        AuditLog(
            tenant_id=tenant.id,
            user_id=user.id,
            user_name=user.display_name,
            action="bootstrap_system_admin",
            resource_type="user",
            resource_id=user.id,
            result="SUCCESS",
            detail=json.dumps({"source": "cli"}),
        )
    )
    await db.commit()
    return user


async def main() -> None:
    async with async_session_factory() as db:
        user = await bootstrap_initial_admin(
            db,
            settings.INITIAL_ADMIN_USERNAME,
            settings.INITIAL_ADMIN_PHONE,
            settings.INITIAL_ADMIN_PASSWORD,
        )
        print(f"首个系统管理员初始化成功: {user.username}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
