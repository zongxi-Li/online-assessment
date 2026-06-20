"""Workshop, team, position and worker management with workshop data scope."""

import json

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    require_roles,
)
from app.core.permissions import role_permissions
from app.core.security import hash_password
from app.database import get_db
from app.models.identity import User
from app.models.workforce import Position, Team, Workshop
from app.schemas.common import paginate, success
from app.schemas.workshop_training import (
    PositionCreate,
    TeamCreate,
    WorkerBatchImport,
    WorkerCreate,
    WorkerUpdate,
    WorkshopCreate,
)
from app.services.audit_service import add_audit_log

router = APIRouter(tags=["组织与人员"])


def _record(obj) -> dict:
    return {column.name: getattr(obj, column.name) for column in obj.__table__.columns if column.name != "hashed_password"}


def _person_record(user: User) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "employee_no": user.employee_no,
        "phone": user.phone,
        "workshop_id": user.workshop_id,
        "team_id": user.team_id,
        "position_id": user.position_id,
        "role_code": user.role_code,
        "status": user.status,
        "created_at": user.created_at,
    }


async def _get_workshop(db: AsyncSession, user: User, workshop_id: str) -> Workshop:
    result = await db.execute(
        select(Workshop).where(
            Workshop.id == workshop_id,
            Workshop.tenant_id == user.tenant_id,
            Workshop.deleted_at.is_(None),
        )
    )
    workshop = result.scalar_one_or_none()
    if workshop is None:
        raise HTTPException(status_code=404, detail="车间不存在")
    ensure_workshop_access(user, workshop.id)
    return workshop


@router.get("/workshops")
async def list_workshops(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    query = select(Workshop).where(Workshop.tenant_id == user.tenant_id, Workshop.deleted_at.is_(None))
    query = apply_workshop_scope(query, Workshop.id, user)
    rows = (await db.execute(query.order_by(Workshop.name))).scalars().all()
    return success([_record(row) for row in rows])


@router.post("/workshops")
async def create_workshop(
    data: WorkshopCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    exists = await db.scalar(
        select(func.count()).select_from(Workshop).where(
            Workshop.tenant_id == user.tenant_id, Workshop.code == data.code, Workshop.deleted_at.is_(None)
        )
    )
    if exists:
        raise HTTPException(status_code=409, detail="车间编码已存在")
    workshop = Workshop(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(workshop)
    await db.flush()
    if data.manager_id:
        manager = await db.get(User, data.manager_id)
        if manager is None or manager.tenant_id != user.tenant_id:
            raise HTTPException(status_code=400, detail="负责人不存在")
        manager.workshop_id = workshop.id
        manager.role_code = "WORKSHOP_MANAGER"
        manager.user_type = "workshop_manager"
    add_audit_log(db, user, "create", "workshop", workshop.id, after=_record(workshop))
    return success(_record(workshop))


@router.get("/teams")
async def list_teams(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
    workshop_id: str | None = None,
):
    query = select(Team).where(Team.tenant_id == user.tenant_id, Team.deleted_at.is_(None))
    query = apply_workshop_scope(query, Team.workshop_id, user)
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
        query = query.where(Team.workshop_id == workshop_id)
    rows = (await db.execute(query.order_by(Team.name))).scalars().all()
    return success([_record(row) for row in rows])


@router.post("/teams")
async def create_team(
    data: TeamCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    await _get_workshop(db, user, data.workshop_id)
    team = Team(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(team)
    await db.flush()
    add_audit_log(db, user, "create", "team", team.id, after=_record(team))
    return success(_record(team))


@router.get("/positions")
async def list_positions(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    rows = (
        await db.execute(
            select(Position).where(Position.tenant_id == user.tenant_id, Position.deleted_at.is_(None))
        )
    ).scalars().all()
    return success([_record(row) for row in rows])


@router.post("/positions")
async def create_position(
    data: PositionCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    position = Position(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(position)
    await db.flush()
    add_audit_log(db, user, "create", "position", position.id, after=_record(position))
    return success(_record(position))


async def _create_person(db: AsyncSession, actor: User, data: WorkerCreate, manager: bool = False) -> User:
    ensure_workshop_access(actor, data.workshop_id)
    if data.team_id:
        team = await db.get(Team, data.team_id)
        if team is None or team.tenant_id != actor.tenant_id or team.workshop_id != data.workshop_id:
            raise HTTPException(status_code=400, detail="班组不属于所选车间")
    if data.position_id:
        position = await db.get(Position, data.position_id)
        if position is None or position.tenant_id != actor.tenant_id:
            raise HTTPException(status_code=400, detail="岗位不存在")
    existing = await db.scalar(select(func.count()).select_from(User).where(User.username == data.username))
    if existing:
        raise HTTPException(status_code=409, detail=f"用户名 {data.username} 已存在")
    person = User(
        tenant_id=actor.tenant_id,
        username=data.username,
        display_name=data.display_name,
        employee_no=data.employee_no,
        phone=data.phone,
        hashed_password=hash_password(data.password),
        workshop_id=data.workshop_id,
        team_id=data.team_id,
        position_id=data.position_id,
        status=data.status,
        user_type="workshop_manager" if manager else "worker",
        role_code="WORKSHOP_MANAGER" if manager else "WORKER",
        permissions=json.dumps(role_permissions("WORKSHOP_MANAGER" if manager else "WORKER")),
        created_by=actor.id,
    )
    db.add(person)
    await db.flush()
    return person


@router.post("/workshop-managers")
async def create_workshop_manager(
    data: WorkerCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    manager = await _create_person(db, user, data, manager=True)
    workshop = await db.get(Workshop, data.workshop_id)
    if workshop:
        workshop.manager_id = manager.id
    add_audit_log(db, user, "create", "workshop_manager", manager.id, after=_record(manager))
    return success(_person_record(manager))


@router.get("/workshop-managers")
async def list_workshop_managers(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    query = select(User).where(
        User.tenant_id == user.tenant_id,
        User.role_code.in_(["WORKSHOP_MANAGER", "workshop_manager", "teacher"]),
        User.deleted_at.is_(None),
    )
    query = apply_workshop_scope(query, User.workshop_id, user)
    rows = (await db.execute(query.order_by(User.display_name))).scalars().all()
    return success([_person_record(row) for row in rows])


@router.get("/workers")
async def list_workers(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    workshop_id: str | None = None,
    team_id: str | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))] = None,
):
    query = select(User).where(
        User.tenant_id == user.tenant_id,
        User.role_code.in_(["WORKER", "worker", "student"]),
        User.deleted_at.is_(None),
    )
    query = apply_workshop_scope(query, User.workshop_id, user)
    if workshop_id:
        ensure_workshop_access(user, workshop_id)
        query = query.where(User.workshop_id == workshop_id)
    if team_id:
        query = query.where(User.team_id == team_id)
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.execute(query.offset((page - 1) * page_size).limit(page_size))).scalars().all()
    return success(paginate([_person_record(row) for row in rows], total, page, page_size))


@router.post("/workers")
async def create_worker(
    data: WorkerCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    worker = await _create_person(db, user, data)
    add_audit_log(db, user, "create", "worker", worker.id, after=_record(worker))
    return success(_person_record(worker))


@router.post("/workers/batch-import")
async def batch_import_workers(
    data: WorkerBatchImport,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    created = []
    for item in data.workers:
        created.append(await _create_person(db, user, item))
    add_audit_log(db, user, "batch_import", "worker", None, after={"count": len(created)})
    return success({"created": len(created), "items": [_person_record(row) for row in created]})


@router.patch("/workers/{worker_id}")
async def update_worker(
    worker_id: str,
    data: WorkerUpdate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    worker = await db.get(User, worker_id)
    if worker is None or worker.tenant_id != user.tenant_id or worker.deleted_at is not None:
        raise HTTPException(status_code=404, detail="工人不存在")
    ensure_workshop_access(user, worker.workshop_id)
    values = data.model_dump(exclude_unset=True)
    target_workshop = values.get("workshop_id", worker.workshop_id)
    ensure_workshop_access(user, target_workshop)
    if values.get("team_id"):
        team = await db.get(Team, values["team_id"])
        if team is None or team.tenant_id != user.tenant_id or team.workshop_id != target_workshop:
            raise HTTPException(status_code=400, detail="班组不属于所选车间")
    if values.get("position_id"):
        position = await db.get(Position, values["position_id"])
        if position is None or position.tenant_id != user.tenant_id:
            raise HTTPException(status_code=400, detail="岗位不存在")
    before = _record(worker)
    for key, value in values.items():
        setattr(worker, key, value)
    worker.updated_by = user.id
    add_audit_log(db, user, "update", "worker", worker.id, before=before, after=_record(worker))
    return success(_person_record(worker))
