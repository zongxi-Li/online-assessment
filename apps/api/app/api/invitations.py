"""Closed invitation, worker profile and administrator management APIs."""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUser, normalized_role, require_admin_role, require_system_admin
from app.core.errors import business_error
from app.database import get_db
from app.models.access import Invitation, InvitationWorkshopScope, WorkerProfile, WorkshopAdminScope
from app.models.identity import User
from app.models.workforce import Position, Team, Workshop
from app.schemas.common import paginate, success
from app.schemas.invitation import (
    SystemAdminInvitationCreate,
    UserDisableRequest,
    WorkerInvitationBatch,
    WorkerInvitationCreate,
    WorkerProfileCreate,
    WorkerProfileImport,
    WorkerProfileStatusUpdate,
    WorkshopAdminInvitationCreate,
    WorkshopScopeUpdate,
)
from app.services.audit_service import add_audit_log
from app.services.authorization_service import require_workshop_access, workshop_scope_ids
from app.services.invitation_service import (
    create_invitation,
    invitation_record,
    regenerate_invitation,
    revoke_invitation,
)

router = APIRouter(prefix="/admin", tags=["封闭邀请注册"])


def _ip(request: Request) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else None)


def _profile_record(row: WorkerProfile) -> dict:
    return {
        "id": row.id, "employee_no": row.employee_no, "real_name": row.real_name, "phone": row.phone,
        "workshop_id": row.workshop_id, "team_id": row.team_id, "position_id": row.position_id,
        "user_id": row.user_id, "employment_status": row.employment_status,
        "activation_status": row.activation_status, "created_at": row.created_at,
    }


async def _validate_profile_refs(db: AsyncSession, actor: User, data: WorkerProfileCreate) -> None:
    workshop = await db.scalar(
        select(Workshop).where(
            Workshop.id == data.workshop_id, Workshop.tenant_id == actor.tenant_id,
            Workshop.status == "ACTIVE", Workshop.deleted_at.is_(None),
        )
    )
    if workshop is None:
        raise business_error("WORKSHOP_NOT_FOUND", "车间不存在或已停用", 422)
    await require_workshop_access(db, actor, data.workshop_id)
    if data.team_id:
        team = await db.scalar(select(Team).where(
            Team.id == data.team_id, Team.tenant_id == actor.tenant_id,
            Team.workshop_id == data.workshop_id, Team.status == "ACTIVE", Team.deleted_at.is_(None),
        ))
        if team is None:
            raise business_error("TEAM_NOT_FOUND", "班组不存在或不属于所选车间", 422)
    if data.position_id:
        position = await db.scalar(select(Position).where(
            Position.id == data.position_id, Position.tenant_id == actor.tenant_id,
            Position.status == "ACTIVE", Position.deleted_at.is_(None),
        ))
        if position is None:
            raise business_error("POSITION_NOT_FOUND", "岗位不存在或已停用", 422)


async def _create_profile(db: AsyncSession, actor: User, data: WorkerProfileCreate) -> WorkerProfile:
    await _validate_profile_refs(db, actor, data)
    duplicate = await db.scalar(select(WorkerProfile.id).where(
        WorkerProfile.tenant_id == actor.tenant_id,
        WorkerProfile.deleted_at.is_(None),
        (WorkerProfile.employee_no == data.employee_no) | (WorkerProfile.phone == data.phone),
    ))
    if duplicate:
        raise business_error("WORKER_PROFILE_DUPLICATE", "工号或手机号已存在", 409)
    profile = WorkerProfile(
        tenant_id=actor.tenant_id, employee_no=data.employee_no, real_name=data.real_name,
        phone=data.phone, workshop_id=data.workshop_id, team_id=data.team_id,
        position_id=data.position_id, employment_status="ACTIVE",
        activation_status="PENDING_ACTIVATION", created_by=actor.id,
    )
    db.add(profile)
    await db.flush()
    return profile


@router.post("/invitations/system-admin")
async def invite_system_admin(
    data: SystemAdminInvitationCreate, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_system_admin)],
):
    invitation, raw = await create_invitation(db, user, "SYSTEM_ADMIN", data.phone, data.expires_in_hours, _ip(request))
    return success({**invitation_record(invitation), "invitation_code": raw})


@router.post("/invitations/workshop-admin")
async def invite_workshop_admin(
    data: WorkshopAdminInvitationCreate, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_system_admin)],
):
    invitation, raw = await create_invitation(
        db, user, "WORKSHOP_ADMIN", data.phone, data.expires_in_hours, _ip(request),
        workshop_ids=data.workshop_ids,
    )
    return success({**invitation_record(invitation), "invitation_code": raw, "workshop_ids": data.workshop_ids})


@router.post("/workers")
async def create_worker_profile(
    data: WorkerProfileCreate, user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)],
):
    profile = await _create_profile(db, user, data)
    add_audit_log(db, user, "create", "worker_profile", profile.id, after=_profile_record(profile))
    return success(_profile_record(profile))


@router.get("/workers")
async def list_worker_profiles(
    user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)], page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200), workshop_id: str | None = None,
):
    query = select(WorkerProfile).where(
        WorkerProfile.tenant_id == user.tenant_id, WorkerProfile.deleted_at.is_(None)
    )
    if normalized_role(user) == "WORKSHOP_ADMIN":
        query = query.where(WorkerProfile.workshop_id.in_(await workshop_scope_ids(db, user)))
    if workshop_id:
        await require_workshop_access(db, user, workshop_id)
        query = query.where(WorkerProfile.workshop_id == workshop_id)
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = (await db.execute(query.order_by(WorkerProfile.created_at.desc()).offset((page-1)*page_size).limit(page_size))).scalars().all()
    return success(paginate([_profile_record(row) for row in rows], total, page, page_size))


@router.post("/workers/import")
async def import_worker_profiles(
    data: WorkerProfileImport, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    results = []
    for index, item in enumerate(data.workers, start=1):
        try:
            async with db.begin_nested():
                profile = await _create_profile(db, user, item)
                result = {"row": index, "success": True, "worker_profile": _profile_record(profile)}
                if data.generate_invitations:
                    invitation, raw = await create_invitation(
                        db, user, "WORKER", profile.phone, data.expires_in_hours, _ip(request), worker_profile=profile
                    )
                    result.update({"invitation_id": invitation.id, "invitation_code": raw})
                results.append(result)
        except Exception as exc:
            detail = getattr(exc, "detail", None)
            message = detail.get("message") if isinstance(detail, dict) else str(detail or "导入失败")
            results.append({"row": index, "success": False, "error": message})
    success_count = sum(1 for item in results if item["success"])
    add_audit_log(db, user, "import", "worker_profile", None, after={"success": success_count, "failed": len(results)-success_count}, request_ip=_ip(request))
    return success({"success_count": success_count, "failed_count": len(results)-success_count, "items": results})


@router.post("/workers/{worker_profile_id}/invitation")
async def invite_worker(
    worker_profile_id: str, data: WorkerInvitationCreate, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    profile = await db.get(WorkerProfile, worker_profile_id)
    if profile is None or profile.tenant_id != user.tenant_id:
        raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
    invitation, raw = await create_invitation(
        db, user, "WORKER", profile.phone, data.expires_in_hours, _ip(request), worker_profile=profile
    )
    return success({**invitation_record(invitation), "invitation_code": raw})


@router.patch("/workers/{worker_profile_id}/status")
async def update_worker_profile_status(
    worker_profile_id: str, data: WorkerProfileStatusUpdate, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    profile = await db.get(WorkerProfile, worker_profile_id)
    if profile is None or profile.tenant_id != user.tenant_id or profile.deleted_at is not None:
        raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
    await require_workshop_access(db, user, profile.workshop_id)
    before = profile.employment_status
    profile.employment_status = data.employment_status
    profile.updated_by = user.id
    if profile.user_id and data.employment_status in {"DISABLED", "RESIGNED"}:
        account = await db.get(User, profile.user_id)
        if account:
            account.status = "DISABLED"
    elif profile.user_id and data.employment_status == "ACTIVE":
        account = await db.get(User, profile.user_id)
        if account:
            account.status = "ACTIVE"
    add_audit_log(
        db, user, "update_status", "worker_profile", profile.id,
        before={"employment_status": before}, after={"employment_status": profile.employment_status},
        reason=data.reason, request_ip=_ip(request),
    )
    return success(_profile_record(profile))


@router.post("/workers/invitations/batch")
async def batch_invite_workers(
    data: WorkerInvitationBatch, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    results = []
    for profile_id in data.worker_profile_ids:
        try:
            async with db.begin_nested():
                profile = await db.get(WorkerProfile, profile_id)
                if profile is None or profile.tenant_id != user.tenant_id:
                    raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
                invitation, raw = await create_invitation(
                    db, user, "WORKER", profile.phone, data.expires_in_hours, _ip(request), worker_profile=profile
                )
                results.append({"worker_profile_id": profile_id, "success": True, "invitation_id": invitation.id, "invitation_code": raw})
        except Exception as exc:
            detail = getattr(exc, "detail", None)
            message = detail.get("message") if isinstance(detail, dict) else str(detail or "生成失败")
            results.append({"worker_profile_id": profile_id, "success": False, "error": message})
    success_count = sum(1 for item in results if item["success"])
    return success({"success_count": success_count, "failed_count": len(results)-success_count, "items": results})


@router.post("/invitations/{invitation_id}/revoke")
async def revoke(
    invitation_id: str, request: Request, user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)],
):
    return success(invitation_record(await revoke_invitation(db, user, invitation_id, _ip(request))))


@router.post("/invitations/{invitation_id}/regenerate")
async def regenerate(
    invitation_id: str, request: Request, user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)],
):
    invitation, raw = await regenerate_invitation(db, user, invitation_id, _ip(request))
    return success({**invitation_record(invitation), "invitation_code": raw})


@router.get("/invitations")
async def list_invitations(
    user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)], target_role: str | None = None,
    invitation_status: str | None = Query(default=None, alias="status"), created_by: str | None = None,
    workshop_id: str | None = None, phone: str | None = None,
    created_from: datetime | None = None, created_to: datetime | None = None,
):
    query = select(Invitation).where(Invitation.tenant_id == user.tenant_id)
    if normalized_role(user) == "WORKSHOP_ADMIN":
        scopes = await workshop_scope_ids(db, user)
        query = query.join(WorkerProfile, WorkerProfile.id == Invitation.worker_profile_id).where(
            Invitation.target_role == "WORKER", WorkerProfile.workshop_id.in_(scopes)
        )
    if target_role:
        query = query.where(Invitation.target_role == target_role)
    if invitation_status:
        query = query.where(Invitation.status == invitation_status)
    if created_by:
        query = query.where(Invitation.inviter_user_id == created_by)
    if phone:
        query = query.where(Invitation.target_phone == phone)
    if created_from:
        query = query.where(Invitation.created_at >= created_from)
    if created_to:
        query = query.where(Invitation.created_at <= created_to)
    if workshop_id:
        await require_workshop_access(db, user, workshop_id)
        query = query.outerjoin(WorkerProfile, WorkerProfile.id == Invitation.worker_profile_id).outerjoin(
            InvitationWorkshopScope, InvitationWorkshopScope.invitation_id == Invitation.id
        ).where(or_(WorkerProfile.workshop_id == workshop_id, InvitationWorkshopScope.workshop_id == workshop_id))
    rows = (await db.execute(query.distinct().order_by(Invitation.created_at.desc()))).scalars().all()
    now = datetime.now(timezone.utc)
    for row in rows:
        expires_at = row.expires_at if row.expires_at.tzinfo else row.expires_at.replace(tzinfo=timezone.utc)
        if row.status == "UNUSED" and expires_at <= now:
            row.status = "EXPIRED"
    return success([invitation_record(row) for row in rows])


@router.put("/workshop-admins/{user_id}/scopes")
async def update_admin_scopes(
    user_id: str, data: WorkshopScopeUpdate, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_system_admin)],
):
    target = await db.get(User, user_id)
    if target is None or target.tenant_id != user.tenant_id or normalized_role(target) != "WORKSHOP_ADMIN":
        raise business_error("USER_NOT_FOUND", "车间管理员不存在", 404)
    await _validate_workshop_ids(db, user, data.workshop_ids)
    current = list((await db.scalars(select(WorkshopAdminScope).where(WorkshopAdminScope.user_id == target.id))).all())
    before = [row.workshop_id for row in current]
    for row in current:
        await db.delete(row)
    for workshop_id in dict.fromkeys(data.workshop_ids):
        db.add(WorkshopAdminScope(tenant_id=user.tenant_id, user_id=target.id, workshop_id=workshop_id, created_by=user.id))
    target.workshop_id = data.workshop_ids[0] if len(data.workshop_ids) == 1 else None
    add_audit_log(db, user, "update_scope", "user", target.id, before=before, after=data.workshop_ids, request_ip=_ip(request))
    return success({"user_id": target.id, "workshop_ids": data.workshop_ids})


async def _validate_workshop_ids(db: AsyncSession, actor: User, ids: list[str]) -> None:
    rows = (await db.scalars(select(Workshop.id).where(
        Workshop.tenant_id == actor.tenant_id, Workshop.id.in_(set(ids)),
        Workshop.status == "ACTIVE", Workshop.deleted_at.is_(None),
    ))).all()
    if len(rows) != len(set(ids)):
        raise business_error("WORKSHOP_NOT_FOUND", "部分车间不存在或已停用", 422)


@router.post("/users/{user_id}/disable")
async def disable_user(
    user_id: str, data: UserDisableRequest, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    target = await db.get(User, user_id)
    if target is None or target.tenant_id != user.tenant_id:
        raise business_error("USER_NOT_FOUND", "用户不存在", 404)
    target_role = normalized_role(target)
    if normalized_role(user) == "WORKSHOP_ADMIN":
        if target_role != "WORKER":
            raise business_error("WORKSHOP_ACCESS_DENIED", "无权停用管理员", 403)
        profile = await db.scalar(select(WorkerProfile).where(WorkerProfile.user_id == target.id))
        if profile is None:
            raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
        await require_workshop_access(db, user, profile.workshop_id)
        profile.employment_status = data.worker_status
    elif target_role == "SYSTEM_ADMIN":
        active_count = await db.scalar(select(func.count()).select_from(User).where(
            User.tenant_id == user.tenant_id, User.role_code == "SYSTEM_ADMIN", User.status == "ACTIVE",
            User.deleted_at.is_(None),
        )) or 0
        if active_count <= 1:
            raise business_error("LAST_SYSTEM_ADMIN_CANNOT_DISABLE", "不能停用最后一个有效系统管理员", 409)
    if target.id == user.id:
        raise business_error("CANNOT_DISABLE_SELF", "不能停用当前登录账号", 409)
    if target_role == "WORKER":
        profile = await db.scalar(select(WorkerProfile).where(WorkerProfile.user_id == target.id))
        if profile:
            profile.employment_status = data.worker_status
    target.status = "DISABLED"
    add_audit_log(db, user, "disable", "user", target.id, reason=data.reason, request_ip=_ip(request))
    return success({"id": target.id, "status": target.status})
