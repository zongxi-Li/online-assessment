"""Workshop, team, position and worker management with workshop data scope."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    CurrentUser,
    apply_workshop_scope,
    ensure_workshop_access,
    normalized_role,
    require_roles,
)
from app.database import get_db
from app.models.access import WorkerProfile, WorkshopAdminScope
from app.models.content import Document
from app.models.exam import Exam
from app.models.identity import User
from app.models.operations import ExamParticipant, PaperVersion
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
        if normalized_role(manager) != "WORKSHOP_ADMIN":
            raise HTTPException(status_code=400, detail="所选用户不是车间管理员")
        db.add(WorkshopAdminScope(
            tenant_id=user.tenant_id, user_id=manager.id, workshop_id=workshop.id, created_by=user.id
        ))
        manager.workshop_id = workshop.id
    add_audit_log(db, user, "create", "workshop", workshop.id, after=_record(workshop))
    return success(_record(workshop))


@router.delete("/workshops/{workshop_id}")
async def delete_workshop(
    workshop_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    workshop = await _get_workshop(db, user, workshop_id)
    blockers = {
        "teams": select(Team.id).where(Team.workshop_id == workshop.id, Team.deleted_at.is_(None)).limit(1),
        "documents": select(Document.id).where(Document.workshop_id == workshop.id, Document.deleted_at.is_(None)).limit(1),
        "paper_versions": select(PaperVersion.id).where(
            PaperVersion.workshop_id == workshop.id, PaperVersion.deleted_at.is_(None)
        ).limit(1),
        "exam_tasks": select(Exam.id).where(Exam.workshop_id == workshop.id, Exam.deleted_at.is_(None)).limit(1),
        "worker_profiles": select(WorkerProfile.id).where(
            WorkerProfile.workshop_id == workshop.id, WorkerProfile.deleted_at.is_(None)
        ).limit(1),
    }
    for name, query in blockers.items():
        if await db.scalar(query):
            raise HTTPException(status_code=409, detail=f"车间仍有关联数据，不能删除：{name}")
    workshop.status = "DISABLED"
    workshop.deleted_at = datetime.now(timezone.utc)
    workshop.updated_by = user.id
    add_audit_log(db, user, "delete", "workshop", workshop.id, before=_record(workshop))
    return success({"deleted": True, "id": workshop.id})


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
    exists = await db.scalar(
        select(Team.id).where(
            Team.tenant_id == user.tenant_id,
            Team.workshop_id == data.workshop_id,
            Team.code == data.code,
            Team.deleted_at.is_(None),
        )
    )
    if exists:
        raise HTTPException(status_code=409, detail="该车间的班组编码已存在")
    if data.manager_id:
        manager = await db.get(User, data.manager_id)
        if manager is None or manager.tenant_id != user.tenant_id or normalized_role(manager) != "WORKSHOP_ADMIN":
            raise HTTPException(status_code=422, detail="班组负责人必须是本租户车间管理员")
    team = Team(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(team)
    await db.flush()
    add_audit_log(db, user, "create", "team", team.id, after=_record(team))
    return success(_record(team))


@router.delete("/teams/{team_id}")
async def delete_team(
    team_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    team = await db.scalar(
        select(Team).where(Team.id == team_id, Team.tenant_id == user.tenant_id, Team.deleted_at.is_(None))
    )
    if team is None:
        raise HTTPException(status_code=404, detail="班组不存在")
    ensure_workshop_access(user, team.workshop_id)
    if await db.scalar(
        select(User.id).where(
            User.tenant_id == user.tenant_id,
            User.team_id == team.id,
            User.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="班组仍有关联账号，不能删除")
    if await db.scalar(
        select(WorkerProfile.id).where(
            WorkerProfile.team_id == team.id,
            WorkerProfile.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="班组仍有关联工人档案，不能删除")
    if await db.scalar(
        select(ExamParticipant.id).where(
            ExamParticipant.team_id == team.id,
            ExamParticipant.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="班组已有考试记录，不能删除")
    team.status = "DISABLED"
    team.deleted_at = datetime.now(timezone.utc)
    team.updated_by = user.id
    add_audit_log(db, user, "delete", "team", team.id, before=_record(team))
    return success({"deleted": True, "id": team.id})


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
    exists = await db.scalar(
        select(Position.id).where(
            Position.tenant_id == user.tenant_id,
            Position.code == data.code,
            Position.deleted_at.is_(None),
        )
    )
    if exists:
        raise HTTPException(status_code=409, detail="岗位编码已存在")
    position = Position(tenant_id=user.tenant_id, created_by=user.id, **data.model_dump())
    db.add(position)
    await db.flush()
    add_audit_log(db, user, "create", "position", position.id, after=_record(position))
    return success(_record(position))


@router.delete("/positions/{position_id}")
async def delete_position(
    position_id: str,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    position = await db.scalar(
        select(Position).where(
            Position.id == position_id,
            Position.tenant_id == user.tenant_id,
            Position.deleted_at.is_(None),
        )
    )
    if position is None:
        raise HTTPException(status_code=404, detail="岗位不存在")
    if await db.scalar(
        select(User.id).where(
            User.tenant_id == user.tenant_id,
            User.position_id == position.id,
            User.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="岗位仍有关联账号，不能删除")
    if await db.scalar(
        select(WorkerProfile.id).where(
            WorkerProfile.position_id == position.id,
            WorkerProfile.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="岗位仍有关联工人档案，不能删除")
    if await db.scalar(
        select(ExamParticipant.id).where(
            ExamParticipant.position_id == position.id,
            ExamParticipant.deleted_at.is_(None),
        ).limit(1)
    ):
        raise HTTPException(status_code=409, detail="岗位已有考试记录，不能删除")
    position.status = "DISABLED"
    position.deleted_at = datetime.now(timezone.utc)
    position.updated_by = user.id
    add_audit_log(db, user, "delete", "position", position.id, before=_record(position))
    return success({"deleted": True, "id": position.id})


@router.post("/workshop-managers")
async def create_workshop_manager(
    data: WorkerCreate,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    raise HTTPException(status_code=410, detail="直接创建车间管理员已关闭，请使用邀请注册流程")


@router.get("/workshop-managers")
async def list_workshop_managers(
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN"))],
):
    query = select(User).where(
        User.tenant_id == user.tenant_id,
        User.role_code.in_(["WORKSHOP_ADMIN", "workshop_admin"]),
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
        User.role_code.in_(["WORKER", "worker"]),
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
    raise HTTPException(status_code=410, detail="直接创建工人账号已关闭，请先创建工人档案并生成邀请")


@router.post("/workers/batch-import")
async def batch_import_workers(
    data: WorkerBatchImport,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_roles("ADMIN", "WORKSHOP_MANAGER"))],
):
    raise HTTPException(status_code=410, detail="旧导入接口已关闭，请使用 /api/admin/workers/import")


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
