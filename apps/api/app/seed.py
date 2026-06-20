"""Idempotent bootstrap for the workshop training platform."""

import asyncio
import json

from sqlalchemy import select

from app.core.permissions import role_permissions
from app.database import Base, async_session_factory, engine
from app.models.identity import Organization, Role, Tenant


async def get_or_create(db, model, defaults=None, **kwargs):
    result = await db.execute(select(model).where(*[getattr(model, key) == value for key, value in kwargs.items()]))
    obj = result.scalar_one_or_none()
    if obj is not None:
        return obj, False
    obj = model(**kwargs)
    for key, value in (defaults or {}).items():
        setattr(obj, key, value)
    db.add(obj)
    await db.flush()
    return obj, True


async def seed() -> None:
    print("开始初始化生产培训考试系统...")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with async_session_factory() as db:
        tenant, _ = await get_or_create(
            db,
            Tenant,
            id="default-tenant",
            defaults={"name": "默认公司", "code": "default-company", "status": "active", "max_users": 10000},
        )
        await get_or_create(
            db,
            Organization,
            tenant_id=tenant.id,
            code="COMPANY",
            defaults={"name": "公司", "path": "/COMPANY", "org_type": "company", "status": "active"},
        )
        role_defs = [
            ("SYSTEM_ADMIN", "系统管理员", role_permissions("SYSTEM_ADMIN"), True),
            (
                "WORKSHOP_ADMIN",
                "车间管理员",
                role_permissions("WORKSHOP_ADMIN"),
                True,
            ),
            ("WORKER", "工人", role_permissions("WORKER"), True),
        ]
        for code, name, permissions, system_role in role_defs:
            role, created = await get_or_create(
                db,
                Role,
                tenant_id=tenant.id,
                code=code,
                defaults={
                    "name": name,
                    "permissions": json.dumps(permissions, ensure_ascii=False),
                    "is_system": system_role,
                    "is_super_admin": False,
                },
            )
            if not created:
                role.name = name
                role.permissions = json.dumps(permissions, ensure_ascii=False)

        await db.commit()
        print("基础租户与固定角色初始化完成")


if __name__ == "__main__":
    asyncio.run(seed())
