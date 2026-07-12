"""Closed invitation, worker profile and administrator management APIs."""

import json
from datetime import datetime, timezone
from io import BytesIO
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import StreamingResponse

from app.core.deps import CurrentUser, normalized_role, require_admin_role, require_system_admin
from app.core.errors import business_error
from app.core.permissions import role_permissions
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
    delete_invitation,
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
    duplicate_profile = await db.scalar(select(WorkerProfile.id).where(
        (WorkerProfile.employee_no == data.employee_no)
        | ((WorkerProfile.tenant_id == actor.tenant_id) & (WorkerProfile.phone == data.phone)),
    ))
    duplicate_user = await db.scalar(select(User.id).where(
        (func.upper(func.trim(User.username)) == data.employee_no) | (User.phone == data.phone),
    ))
    if duplicate_profile or duplicate_user:
        raise business_error("WORKER_PROFILE_DUPLICATE", "工号或手机号已存在", 409)
    account = User(
        tenant_id=actor.tenant_id,
        username=data.employee_no,
        employee_no=data.employee_no,
        phone=data.phone,
        display_name=data.real_name,
        hashed_password=None,
        role_code="WORKER",
        user_type="worker",
        status="PENDING_ACTIVATION",
        permissions=json.dumps(role_permissions("WORKER")),
        is_super_admin=False,
        must_change_password=False,
        workshop_id=data.workshop_id,
        team_id=data.team_id,
        position_id=data.position_id,
        created_by=actor.id,
    )
    db.add(account)
    await db.flush()
    profile = WorkerProfile(
        tenant_id=actor.tenant_id, employee_no=data.employee_no, real_name=data.real_name,
        phone=data.phone, workshop_id=data.workshop_id, team_id=data.team_id,
        position_id=data.position_id, employment_status="ACTIVE",
        user_id=account.id, activation_status="PENDING_ACTIVATION", created_by=actor.id,
    )
    db.add(profile)
    try:
        await db.flush()
    except IntegrityError as exc:
        if "employee_no" in str(exc.orig) or "phone" in str(exc.orig) or "username" in str(exc.orig):
            raise business_error("WORKER_PROFILE_DUPLICATE", "工号或手机号已存在", 409) from exc
        raise
    return profile


IMPORT_HEADERS = ["工号", "姓名", "手机号", "车间编码", "班组编码", "岗位编码"]
IMPORT_HEADER_ALIASES = {
    "工号": "employee_no",
    "employee_no": "employee_no",
    "姓名": "real_name",
    "real_name": "real_name",
    "手机号": "phone",
    "phone": "phone",
    "车间ID": "workshop_id",
    "workshop_id": "workshop_id",
    "车间编码": "workshop_code",
    "workshop_code": "workshop_code",
    "班组ID": "team_id",
    "team_id": "team_id",
    "班组编码": "team_code",
    "team_code": "team_code",
    "岗位ID": "position_id",
    "position_id": "position_id",
    "岗位编码": "position_code",
    "position_code": "position_code",
}


def _cell_text(value) -> str:
    return "" if value is None else str(value).strip()


async def _profile_from_import_row(
    db: AsyncSession, actor: User, values: dict[str, str]
) -> WorkerProfileCreate:
    workshop_value = values.get("workshop_id") or values.get("workshop_code")
    workshop = await db.scalar(
        select(Workshop).where(
            Workshop.tenant_id == actor.tenant_id,
            or_(Workshop.id == workshop_value, Workshop.code == workshop_value),
            Workshop.status == "ACTIVE",
            Workshop.deleted_at.is_(None),
        )
    )
    if workshop is None:
        raise business_error("WORKSHOP_NOT_FOUND", "车间编码或ID不存在、已停用", 422)

    team_id = None
    team_value = values.get("team_id") or values.get("team_code")
    if team_value:
        team = await db.scalar(
            select(Team).where(
                Team.tenant_id == actor.tenant_id,
                Team.workshop_id == workshop.id,
                or_(Team.id == team_value, Team.code == team_value),
                Team.status == "ACTIVE",
                Team.deleted_at.is_(None),
            )
        )
        if team is None:
            raise business_error("TEAM_NOT_FOUND", "班组编码或ID不存在，或不属于所选车间", 422)
        team_id = team.id

    position_id = None
    position_value = values.get("position_id") or values.get("position_code")
    if position_value:
        position = await db.scalar(
            select(Position).where(
                Position.tenant_id == actor.tenant_id,
                or_(Position.id == position_value, Position.code == position_value),
                Position.status == "ACTIVE",
                Position.deleted_at.is_(None),
            )
        )
        if position is None:
            raise business_error("POSITION_NOT_FOUND", "岗位编码或ID不存在、已停用", 422)
        position_id = position.id

    return WorkerProfileCreate(
        employeeNo=values.get("employee_no", ""),
        realName=values.get("real_name", ""),
        phone=values.get("phone", ""),
        workshopId=workshop.id,
        teamId=team_id,
        positionId=position_id,
    )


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


@router.get("/workers/import-template")
async def download_worker_import_template(
    _: Annotated[User, Depends(require_admin_role)],
):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "工人导入"
    sheet.append(IMPORT_HEADERS)
    sheet.freeze_panes = "A2"
    for column, width in zip("ABCDEF", [18, 16, 18, 20, 20, 20], strict=True):
        sheet.column_dimensions[column].width = width
    output = BytesIO()
    workbook.save(output)
    workbook.close()
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename*=UTF-8''worker-import-template.xlsx"},
    )


@router.post("/workers/import-file")
async def import_worker_profiles_file(
    request: Request,
    user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)],
    file: Annotated[UploadFile, File()],
    generate_invitations: Annotated[bool, Form()] = False,
    expires_in_hours: Annotated[int, Form(ge=1, le=168)] = 72,
):
    filename = file.filename or ""
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=415, detail="仅支持 .xlsx 格式的工人名单")
    payload = await file.read(5 * 1024 * 1024 + 1)
    await file.close()
    if not payload:
        raise HTTPException(status_code=422, detail="上传文件为空")
    if len(payload) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="工人名单不能超过 5MB")
    if not payload.startswith(b"PK"):
        raise HTTPException(status_code=422, detail="文件不是有效的 Excel 工作簿")
    try:
        workbook = load_workbook(BytesIO(payload), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Excel 文件损坏或无法读取") from exc
    try:
        sheet = workbook.active
        header_values = [_cell_text(value) for value in next(sheet.iter_rows(values_only=True), ())]
        header_map = {
            index: IMPORT_HEADER_ALIASES[value]
            for index, value in enumerate(header_values)
            if value in IMPORT_HEADER_ALIASES
        }
        present = set(header_map.values())
        if not {"employee_no", "real_name", "phone"}.issubset(present) or not (
            {"workshop_id", "workshop_code"} & present
        ):
            raise HTTPException(status_code=422, detail="表头必须包含工号、姓名、手机号和车间ID或车间编码")
        parsed_rows: list[tuple[int, dict[str, str]]] = []
        for row_number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
            values = {field: _cell_text(row[index] if index < len(row) else None) for index, field in header_map.items()}
            if not any(values.values()):
                continue
            parsed_rows.append((row_number, values))
            if len(parsed_rows) > 1000:
                raise HTTPException(status_code=413, detail="单次最多导入 1000 名工人")
    finally:
        workbook.close()
    if not parsed_rows:
        raise HTTPException(status_code=422, detail="Excel 中没有可导入的数据")

    results = []
    for row_number, values in parsed_rows:
        try:
            async with db.begin_nested():
                data = await _profile_from_import_row(db, user, values)
                profile = await _create_profile(db, user, data)
                result = {"row": row_number, "success": True, "worker_profile": _profile_record(profile)}
                if generate_invitations:
                    invitation, raw = await create_invitation(
                        db,
                        user,
                        "WORKER",
                        profile.phone,
                        expires_in_hours,
                        _ip(request),
                        worker_profile=profile,
                    )
                    result.update({"invitation_id": invitation.id, "invitation_code": raw})
                results.append(result)
        except Exception as exc:
            detail = getattr(exc, "detail", None)
            message = detail.get("message") if isinstance(detail, dict) else str(detail or "导入失败")
            results.append({"row": row_number, "success": False, "error": message})
    success_count = sum(1 for item in results if item["success"])
    add_audit_log(
        db,
        user,
        "import_excel",
        "worker_profile",
        None,
        after={"success": success_count, "failed": len(results) - success_count},
        request_ip=_ip(request),
    )
    return success(
        {"success_count": success_count, "failed_count": len(results) - success_count, "items": results}
    )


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
            account.status = "ACTIVE" if profile.activation_status == "ACTIVE" else "PENDING_ACTIVATION"
    add_audit_log(
        db, user, "update_status", "worker_profile", profile.id,
        before={"employment_status": before}, after={"employment_status": profile.employment_status},
        reason=data.reason, request_ip=_ip(request),
    )
    return success(_profile_record(profile))


@router.delete("/workers/{worker_profile_id}")
async def delete_worker_profile(
    worker_profile_id: str, request: Request, user: CurrentUser,
    db: Annotated[AsyncSession, Depends(get_db)], _: Annotated[User, Depends(require_admin_role)],
):
    profile = await db.get(WorkerProfile, worker_profile_id)
    if profile is None or profile.tenant_id != user.tenant_id or profile.deleted_at is not None:
        raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
    await require_workshop_access(db, user, profile.workshop_id)
    account = await db.get(User, profile.user_id) if profile.user_id else None
    if profile.activation_status == "ACTIVE" or (account and account.status == "ACTIVE"):
        raise business_error("WORKER_ALREADY_BOUND", "已激活账号的工人档案不能删除，请改为停用或离职", 409)
    before = _profile_record(profile)
    now = datetime.now(timezone.utc)
    profile.employment_status = "DISABLED"
    profile.activation_status = "DISABLED"
    profile.deleted_at = now
    profile.updated_by = user.id
    invitations = (
        await db.scalars(
            select(Invitation).where(
                Invitation.worker_profile_id == profile.id,
                Invitation.status == "UNUSED",
            )
        )
    ).all()
    for invitation in invitations:
        invitation.status = "REVOKED"
        invitation.revoked_at = now
    if account:
        profile.user_id = None
        await db.flush()
        await db.delete(account)
    add_audit_log(
        db, user, "delete", "worker_profile", profile.id,
        before=before, after={"revoked_invitations": len(invitations)},
        request_ip=_ip(request),
    )
    return success({"deleted": True, "id": profile.id, "revoked_invitations": len(invitations)})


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


@router.delete("/invitations/{invitation_id}")
async def delete_invitation_record(
    invitation_id: str, request: Request, user: CurrentUser, db: Annotated[AsyncSession, Depends(get_db)],
    _: Annotated[User, Depends(require_admin_role)],
):
    return success(await delete_invitation(db, user, invitation_id, _ip(request)))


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
