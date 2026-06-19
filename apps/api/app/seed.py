"""Idempotent bootstrap for the workshop training platform."""

import asyncio
import json

from sqlalchemy import select

from app.config import settings
from app.core.security import hash_password
from app.database import Base, async_session_factory, engine
from app.models.identity import Organization, Role, Tenant, User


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
        organization, _ = await get_or_create(
            db,
            Organization,
            tenant_id=tenant.id,
            code="COMPANY",
            defaults={"name": "公司", "path": "/COMPANY", "org_type": "company", "status": "active"},
        )
        role_defs = [
            ("ADMIN", "系统管理员", ["*"], True),
            (
                "WORKSHOP_MANAGER",
                "车间负责人",
                [
                    "workshop.manage",
                    "content.create",
                    "content.parse",
                    "question.create",
                    "question.edit",
                    "question.generate",
                    "paper.create",
                    "paper.publish",
                    "exam.create",
                    "exam.publish",
                    "result.read",
                    "result.export",
                ],
                False,
            ),
            ("WORKER", "工人", ["exam.participate", "exam.result.read"], False),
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
                    "is_super_admin": code == "ADMIN",
                },
            )
            if not created:
                role.name = name
                role.permissions = json.dumps(permissions, ensure_ascii=False)

        admin, created = await get_or_create(
            db,
            User,
            tenant_id=tenant.id,
            username=settings.ADMIN_USERNAME,
            defaults={
                "display_name": "系统管理员",
                "email": settings.ADMIN_EMAIL,
                "hashed_password": hash_password(settings.ADMIN_PASSWORD),
                "organization_id": organization.id,
                "status": "active",
            },
        )
        admin.user_type = "admin"
        admin.role_code = "ADMIN"
        admin.is_super_admin = True
        admin.permissions = json.dumps(["*"])
        if not admin.hashed_password:
            admin.hashed_password = hash_password(settings.ADMIN_PASSWORD)
        await db.commit()
        print(f"初始化完成，管理员账号: {settings.ADMIN_USERNAME}")


if __name__ == "__main__":
    asyncio.run(seed())
