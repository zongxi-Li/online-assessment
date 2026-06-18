"""Identity 路由 - 租户、组织、班级、用户、角色"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, require_permission
from app.core.security import hash_password
from app.database import get_db
from app.models.identity import Class, ClassMember, Organization, Role, Tenant, User
from app.schemas.common import paginate, success
from app.schemas.identity import (
    ClassOut,
    OrganizationOut,
    RoleOut,
    TenantOut,
    UserCreate,
    UserOut,
    UserUpdate,
)

router = APIRouter(tags=["组织与用户"])


@router.get("/tenants/current")
async def get_current_tenant(user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)]):
    result = await db.execute(select(Tenant).where(Tenant.id == user.tenant_id))
    tenant = result.scalar_one_or_none()
    if tenant is None:
        raise HTTPException(status_code=404, detail="租户不存在")
    return success(TenantOut.model_validate(tenant).model_dump())


@router.get("/organizations/tree")
async def get_organization_tree(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("org.read"))],
):
    result = await db.execute(
        select(Organization).where(Organization.tenant_id == user.tenant_id).order_by(Organization.path)
    )
    orgs = result.scalars().all()
    return success([OrganizationOut.model_validate(o).model_dump() for o in orgs])


@router.post("/organizations")
async def create_organization(
    data: dict,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("org.create"))],
):
    org = Organization(
        tenant_id=user.tenant_id,
        parent_id=data.get("parent_id"),
        name=data["name"],
        code=data["code"],
        org_type=data.get("org_type", "department"),
        path=data.get("path", ""),
        created_by=user.id,
    )
    db.add(org)
    await db.flush()
    return success(OrganizationOut.model_validate(org).model_dump())


@router.get("/classes")
async def list_classes(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _: Annotated[User, Depends(require_permission("class.read"))] = None,
):
    query = select(Class).where(Class.tenant_id == user.tenant_id)
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    classes = result.scalars().all()
    return success(paginate([ClassOut.model_validate(c).model_dump() for c in classes], total, page, page_size))


@router.post("/classes/{class_id}/members/import")
async def import_class_members(
    class_id: str,
    members: list[dict],
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("class.manage"))],
):
    added = 0
    for m in members:
        member = ClassMember(
            class_id=class_id,
            user_id=m["user_id"],
            role=m.get("role", "student"),
        )
        db.add(member)
        added += 1
    return success({"imported": added})


@router.get("/users")
async def list_users(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    keyword: str | None = None,
    _: Annotated[User, Depends(require_permission("user.read"))] = None,
):
    query = select(User).where(User.tenant_id == user.tenant_id)
    if keyword:
        query = query.where(User.display_name.ilike(f"%{keyword}%") | User.username.ilike(f"%{keyword}%"))
    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar()
    result = await db.execute(query.offset((page - 1) * page_size).limit(page_size))
    users = result.scalars().all()
    items = []
    for u in users:
        d = UserOut.model_validate(u).model_dump()
        d["permissions"] = u.permission_list
        items.append(d)
    return success(paginate(items, total, page, page_size))


@router.post("/users")
async def create_user(
    data: UserCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("user.create"))],
):
    existing = await db.execute(select(User).where(User.username == data.username))
    if existing.scalar_one_or_none():
        raise HTTPException(status_code=400, detail="用户名已存在")
    # 根据角色设置权限
    role_perms = {
        "admin": ["*"],
        "teacher": ["exam.create", "exam.publish", "class.read", "class.manage", "question.read", "report.class"],
        "question_writer": [
            "content.create",
            "content.parse",
            "question.generate",
            "question.create",
            "question.edit",
            "paper.create",
        ],
        "reviewer": ["question.review", "style.evaluate", "paper.review", "grading.review"],
        "student": ["exam.participate", "learning.read", "learning.update"],
    }
    perms = role_perms.get(data.role_code or data.user_type, [])
    new_user = User(
        tenant_id=user.tenant_id,
        username=data.username,
        display_name=data.display_name,
        email=data.email,
        phone=data.phone,
        hashed_password=hash_password(data.password),
        user_type=data.user_type,
        role_code=data.role_code or data.user_type,
        organization_id=data.organization_id,
        permissions=json.dumps(perms),
    )
    db.add(new_user)
    await db.flush()
    return success(UserOut.model_validate(new_user).model_dump())


@router.patch("/users/{user_id}")
async def update_user(
    user_id: str,
    data: UserUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_permission("user.update"))] = None,
):
    result = await db.execute(select(User).where(User.id == user_id, User.tenant_id == user.tenant_id))
    target = result.scalar_one_or_none()
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(target, k, v)
    await db.flush()
    return success(UserOut.model_validate(target).model_dump())


@router.get("/roles")
async def list_roles(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    result = await db.execute(select(Role).where(Role.tenant_id == user.tenant_id))
    roles = result.scalars().all()
    items = []
    for r in roles:
        d = RoleOut.model_validate(r).model_dump()
        try:
            d["permissions"] = json.loads(r.permissions or "[]")
        except Exception:
            d["permissions"] = []
        items.append(d)
    return success(items)
