"""Secure invitation lifecycle and transactional registration."""

import asyncio
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import normalized_role
from app.core.errors import business_error
from app.core.permissions import role_permissions
from app.core.security import hash_password
from app.models.access import Invitation, InvitationWorkshopScope, WorkerProfile, WorkshopAdminScope
from app.models.identity import User
from app.models.platform import AuditLog
from app.models.workforce import Position, Team, Workshop
from app.schemas.invitation import InvitationRegister, normalize_employee_no
from app.services.audit_service import add_audit_log
from app.services.authorization_service import require_workshop_access

_registration_locks: dict[str, asyncio.Lock] = {}


def code_hash(raw_code: str) -> str:
    return hashlib.sha256(raw_code.encode("utf-8")).hexdigest()


def _masked_phone(phone: str) -> str:
    return f"{phone[:3]}****{phone[-4:]}"


def invitation_record(invitation: Invitation) -> dict:
    return {
        "id": invitation.id,
        "target_role": invitation.target_role,
        "target_phone": invitation.target_phone,
        "worker_profile_id": invitation.worker_profile_id,
        "inviter_user_id": invitation.inviter_user_id,
        "status": invitation.status,
        "expires_at": invitation.expires_at,
        "failed_attempts": invitation.failed_attempts,
        "max_attempts": invitation.max_attempts,
        "used_at": invitation.used_at,
        "revoked_at": invitation.revoked_at,
        "created_at": invitation.created_at,
    }


async def _phone_available(db: AsyncSession, tenant_id: str, phone: str) -> None:
    existing = await db.scalar(
        select(User.id).where(User.tenant_id == tenant_id, User.phone == phone, User.deleted_at.is_(None))
    )
    if existing:
        raise business_error("PHONE_ALREADY_EXISTS", "手机号已绑定账号", 409)


async def _active_workshops(db: AsyncSession, tenant_id: str, workshop_ids: list[str]) -> list[Workshop]:
    rows = (
        await db.execute(
            select(Workshop).where(
                Workshop.tenant_id == tenant_id,
                Workshop.id.in_(set(workshop_ids)),
                Workshop.status == "ACTIVE",
                Workshop.deleted_at.is_(None),
            )
        )
    ).scalars().all()
    if len(rows) != len(set(workshop_ids)):
        raise business_error("WORKSHOP_NOT_FOUND", "部分车间不存在或已停用", 422)
    return rows


async def create_invitation(
    db: AsyncSession,
    inviter: User,
    target_role: str,
    target_phone: str,
    expires_in_hours: int,
    request_ip: str | None,
    *,
    worker_profile: WorkerProfile | None = None,
    workshop_ids: list[str] | None = None,
) -> tuple[Invitation, str]:
    if target_role in {"SYSTEM_ADMIN", "WORKSHOP_ADMIN"}:
        if normalized_role(inviter) != "SYSTEM_ADMIN":
            raise business_error("INVITATION_ROLE_INVALID", "只有系统管理员可以邀请管理员", 403)
        await _phone_available(db, inviter.tenant_id, target_phone)
    if target_role == "WORKSHOP_ADMIN":
        if not workshop_ids:
            raise business_error("WORKSHOP_ACCESS_DENIED", "车间管理员邀请必须指定车间", 422)
        await _active_workshops(db, inviter.tenant_id, workshop_ids)
    if target_role == "WORKER":
        if worker_profile is None or worker_profile.deleted_at is not None:
            raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
        await require_workshop_access(db, inviter, worker_profile.workshop_id)
        if not worker_profile.user_id:
            raise business_error("WORKER_ACCOUNT_NOT_FOUND", "工人档案未绑定待激活账号", 409)
        account = await db.get(User, worker_profile.user_id)
        if account is None or account.tenant_id != worker_profile.tenant_id:
            raise business_error("WORKER_ACCOUNT_NOT_FOUND", "工人待激活账号不存在", 409)
        if worker_profile.activation_status != "PENDING_ACTIVATION":
            raise business_error("WORKER_ALREADY_BOUND", "工人账号已激活，不能生成初始激活邀请", 409)
        if account.status != "PENDING_ACTIVATION" or account.hashed_password:
            raise business_error("WORKER_ALREADY_BOUND", "工人账号已激活，不能生成初始激活邀请", 409)
        if normalize_employee_no(account.username or "") != worker_profile.employee_no:
            raise business_error("WORKER_ACCOUNT_MISMATCH", "工人账号与档案工号不一致", 409)
        if worker_profile.employment_status in {"DISABLED", "RESIGNED"}:
            raise business_error("WORKER_PROFILE_DISABLED", "工人档案已停用或离职", 409)
        previous = (
            await db.execute(
                select(Invitation).where(
                    Invitation.worker_profile_id == worker_profile.id,
                    Invitation.status == "UNUSED",
                )
            )
        ).scalars().all()
        now = datetime.now(timezone.utc)
        for row in previous:
            row.status = "REVOKED"
            row.revoked_at = now
    raw_code = secrets.token_urlsafe(24)
    invitation = Invitation(
        tenant_id=inviter.tenant_id,
        code_hash=code_hash(raw_code),
        target_role=target_role,
        target_phone=target_phone,
        worker_profile_id=worker_profile.id if worker_profile else None,
        inviter_user_id=inviter.id,
        status="UNUSED",
        expires_at=datetime.now(timezone.utc) + timedelta(hours=expires_in_hours),
        max_attempts=5,
        request_ip=request_ip,
    )
    db.add(invitation)
    await db.flush()
    for workshop_id in dict.fromkeys(workshop_ids or []):
        db.add(
            InvitationWorkshopScope(
                tenant_id=inviter.tenant_id,
                invitation_id=invitation.id,
                workshop_id=workshop_id,
            )
        )
    add_audit_log(
        db,
        inviter,
        "create_invitation",
        "invitation",
        invitation.id,
        after={"target_role": target_role, "target_phone": target_phone[-4:]},
        request_ip=request_ip,
    )
    return invitation, raw_code


async def preview_invitation(db: AsyncSession, raw_code: str) -> dict:
    invitation = await db.scalar(select(Invitation).where(Invitation.code_hash == code_hash(raw_code)))
    if invitation is None:
        raise business_error("INVITATION_NOT_FOUND", "邀请码不存在", 404)
    now = datetime.now(timezone.utc)
    expires_at = invitation.expires_at if invitation.expires_at.tzinfo else invitation.expires_at.replace(tzinfo=timezone.utc)
    preview_status = "EXPIRED" if invitation.status == "UNUSED" and expires_at <= now else invitation.status
    result = {
        "valid": preview_status == "UNUSED",
        "status": preview_status,
        "targetRole": invitation.target_role,
        "expiresAt": invitation.expires_at,
    }
    if invitation.target_role != "WORKER":
        result["maskedPhone"] = _masked_phone(invitation.target_phone)
        return result
    profile = await db.get(WorkerProfile, invitation.worker_profile_id) if invitation.worker_profile_id else None
    if profile is None or profile.deleted_at is not None:
        result.update({"valid": False, "status": "WORKER_PROFILE_NOT_FOUND"})
        return result
    workshop = await db.get(Workshop, profile.workshop_id)
    team = await db.get(Team, profile.team_id) if profile.team_id else None
    position = await db.get(Position, profile.position_id) if profile.position_id else None
    result["worker"] = {
        "realName": profile.real_name,
        "employeeNo": profile.employee_no,
        "maskedPhone": _masked_phone(profile.phone),
        "workshopName": workshop.name if workshop else "-",
        "teamName": team.name if team else "-",
        "positionName": position.name if position else "-",
    }
    return result


async def get_manageable_invitation(db: AsyncSession, actor: User, invitation_id: str) -> Invitation:
    invitation = await db.scalar(
        select(Invitation).where(Invitation.id == invitation_id, Invitation.tenant_id == actor.tenant_id)
    )
    if invitation is None:
        raise business_error("INVITATION_NOT_FOUND", "邀请不存在", 404)
    if normalized_role(actor) == "SYSTEM_ADMIN":
        return invitation
    if invitation.target_role != "WORKER" or not invitation.worker_profile_id:
        raise business_error("WORKSHOP_ACCESS_DENIED", "无权管理该邀请", 403)
    profile = await db.get(WorkerProfile, invitation.worker_profile_id)
    if profile is None:
        raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
    await require_workshop_access(db, actor, profile.workshop_id)
    return invitation


async def revoke_invitation(db: AsyncSession, actor: User, invitation_id: str, request_ip: str | None) -> Invitation:
    invitation = await get_manageable_invitation(db, actor, invitation_id)
    if invitation.status != "UNUSED":
        raise business_error("INVITATION_STATUS_INVALID", "只能撤销未使用邀请", 409)
    invitation.status = "REVOKED"
    invitation.revoked_at = datetime.now(timezone.utc)
    add_audit_log(db, actor, "revoke_invitation", "invitation", invitation.id, request_ip=request_ip)
    return invitation


async def delete_invitation(db: AsyncSession, actor: User, invitation_id: str, request_ip: str | None) -> dict:
    invitation = await get_manageable_invitation(db, actor, invitation_id)
    if invitation.status == "USED":
        raise business_error("INVITATION_STATUS_INVALID", "已完成注册的邀请记录不能删除", 409)
    before = invitation_record(invitation)
    await db.execute(delete(InvitationWorkshopScope).where(InvitationWorkshopScope.invitation_id == invitation.id))
    await db.delete(invitation)
    add_audit_log(
        db,
        actor,
        "delete_invitation",
        "invitation",
        invitation_id,
        before=before,
        request_ip=request_ip,
    )
    return {"deleted": True, "id": invitation_id}


async def regenerate_invitation(
    db: AsyncSession, actor: User, invitation_id: str, request_ip: str | None
) -> tuple[Invitation, str]:
    old = await get_manageable_invitation(db, actor, invitation_id)
    if old.status != "UNUSED":
        raise business_error("INVITATION_STATUS_INVALID", "只能重新生成未使用邀请", 409)
    old.status = "REVOKED"
    old.revoked_at = datetime.now(timezone.utc)
    profile = await db.get(WorkerProfile, old.worker_profile_id) if old.worker_profile_id else None
    scope_ids = []
    if old.target_role == "WORKSHOP_ADMIN":
        scope_ids = list(
            (await db.scalars(select(InvitationWorkshopScope.workshop_id).where(
                InvitationWorkshopScope.invitation_id == old.id
            ))).all()
        )
    old_expires_at = old.expires_at if old.expires_at.tzinfo else old.expires_at.replace(tzinfo=timezone.utc)
    remaining = max(1, int((old_expires_at - datetime.now(timezone.utc)).total_seconds() // 3600))
    new, raw = await create_invitation(
        db, actor, old.target_role, old.target_phone, remaining, request_ip,
        worker_profile=profile, workshop_ids=scope_ids,
    )
    add_audit_log(db, actor, "regenerate_invitation", "invitation", new.id, before={"old_id": old.id}, request_ip=request_ip)
    return new, raw


async def _persist_failure(db: AsyncSession, invitation: Invitation, code: str, message: str) -> None:
    invitation.failed_attempts += 1
    if invitation.failed_attempts >= invitation.max_attempts:
        invitation.status = "LOCKED"
        code, message = "INVITATION_LOCKED", "邀请码错误次数过多，已锁定"
    await db.commit()
    raise business_error(code, message, 409)


async def _register_locked(
    db: AsyncSession, data: InvitationRegister, request_ip: str | None
) -> User:
    invitation = await db.scalar(
        select(Invitation).where(Invitation.code_hash == code_hash(data.invitation_code)).with_for_update()
    )
    if invitation is None:
        raise business_error("INVITATION_NOT_FOUND", "邀请码不存在", 404)
    if invitation.status == "USED":
        raise business_error("INVITATION_USED", "邀请码已使用", 409)
    if invitation.status == "REVOKED":
        raise business_error("INVITATION_REVOKED", "邀请码已撤销", 409)
    if invitation.status == "LOCKED":
        raise business_error("INVITATION_LOCKED", "邀请码已锁定", 409)
    now = datetime.now(timezone.utc)
    expires_at = invitation.expires_at if invitation.expires_at.tzinfo else invitation.expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= now:
        invitation.status = "EXPIRED"
        await db.commit()
        raise business_error("INVITATION_EXPIRED", "邀请码已过期", 409)
    if invitation.status != "UNUSED":
        raise business_error("INVITATION_ROLE_INVALID", "邀请状态无效", 409)
    if invitation.target_role not in {"SYSTEM_ADMIN", "WORKSHOP_ADMIN", "WORKER"}:
        raise business_error("INVITATION_ROLE_INVALID", "邀请角色无效", 409)
    inviter = await db.get(User, invitation.inviter_user_id)
    if invitation.target_role in {"SYSTEM_ADMIN", "WORKSHOP_ADMIN"} and (
        inviter is None or normalized_role(inviter) != "SYSTEM_ADMIN"
    ):
        raise business_error("INVITATION_ROLE_INVALID", "管理员邀请来源无效", 409)

    if invitation.target_role == "WORKER":
        if data.username is not None or data.phone is not None or data.employee_no is not None:
            raise business_error(
                "WORKER_INVITATION_FIELDS_NOT_ALLOWED",
                "工人激活只能提交邀请码和密码",
                422,
            )
        profile = await db.scalar(
            select(WorkerProfile).where(WorkerProfile.id == invitation.worker_profile_id).with_for_update()
        )
        if profile is None or profile.deleted_at is not None:
            raise business_error("WORKER_PROFILE_NOT_FOUND", "工人档案不存在", 404)
        if not profile.user_id:
            raise business_error("WORKER_ACCOUNT_NOT_FOUND", "工人档案未绑定待激活账号", 409)
        user = await db.scalar(select(User).where(User.id == profile.user_id).with_for_update())
        if user is None:
            raise business_error("WORKER_ACCOUNT_NOT_FOUND", "工人待激活账号不存在", 409)
        if profile.activation_status != "PENDING_ACTIVATION":
            raise business_error("WORKER_ALREADY_BOUND", "工人账号已激活", 409)
        if user.status != "PENDING_ACTIVATION" or user.hashed_password:
            raise business_error("WORKER_ALREADY_BOUND", "工人账号已激活", 409)
        if normalize_employee_no(user.username or "") != normalize_employee_no(profile.employee_no):
            raise business_error("WORKER_ACCOUNT_MISMATCH", "工人账号与档案工号不一致", 409)
        if profile.employment_status in {"DISABLED", "RESIGNED"}:
            raise business_error("WORKER_PROFILE_DISABLED", "工人档案已停用或离职", 409)
        user.hashed_password = hash_password(data.password)
        user.status = "ACTIVE"
        user.updated_by = user.id
        profile.activation_status = "ACTIVE"
        profile.updated_by = user.id
    else:
        if data.employee_no is not None:
            raise business_error("INVITATION_ROLE_INVALID", "管理员注册不能填写工号", 422)
        if not data.username or not data.phone:
            raise business_error("ADMIN_INVITATION_FIELDS_REQUIRED", "管理员注册必须填写登录账号和手机号", 422)
        if invitation.target_phone != data.phone:
            await _persist_failure(db, invitation, "INVITATION_PHONE_MISMATCH", "手机号与邀请不匹配")
        if await db.scalar(select(User.id).where(User.username == data.username)):
            raise business_error("USERNAME_ALREADY_EXISTS", "用户名已存在", 409)
        if await db.scalar(select(User.id).where(User.phone == data.phone, User.deleted_at.is_(None))):
            raise business_error("PHONE_ALREADY_EXISTS", "手机号已注册", 409)

        scope_ids: list[str] = []
        if invitation.target_role == "WORKSHOP_ADMIN":
            scope_ids = list(
                (await db.scalars(select(InvitationWorkshopScope.workshop_id).where(
                    InvitationWorkshopScope.invitation_id == invitation.id
                ))).all()
            )
            if not scope_ids:
                raise business_error("WORKSHOP_ACCESS_DENIED", "邀请未配置有效车间范围", 409)
            await _active_workshops(db, invitation.tenant_id, scope_ids)

        user = User(
            tenant_id=invitation.tenant_id,
            username=data.username,
            phone=data.phone,
            display_name=data.username,
            hashed_password=hash_password(data.password),
            role_code=invitation.target_role,
            user_type=invitation.target_role.lower(),
            status="ACTIVE",
            permissions=json.dumps(role_permissions(invitation.target_role)),
            is_super_admin=False,
            must_change_password=False,
            workshop_id=scope_ids[0] if len(scope_ids) == 1 else None,
            created_by=invitation.inviter_user_id,
        )
        db.add(user)
        await db.flush()
        for workshop_id in scope_ids:
            db.add(
                WorkshopAdminScope(
                    tenant_id=user.tenant_id,
                    user_id=user.id,
                    workshop_id=workshop_id,
                    created_by=invitation.inviter_user_id,
                )
            )
    invitation.status = "USED"
    invitation.used_at = now
    db.add(
        AuditLog(
            tenant_id=user.tenant_id,
            user_id=user.id,
            user_name=user.display_name,
            action="invitation_register",
            resource_type="user",
            resource_id=user.id,
            ip_address=request_ip,
            result="SUCCESS",
            detail=json.dumps({"invitation_id": invitation.id, "role": invitation.target_role}),
        )
    )
    await db.flush()
    await db.commit()
    return user


async def register_with_invitation(
    db: AsyncSession, data: InvitationRegister, request_ip: str | None
) -> User:
    """Serialize locally; PostgreSQL FOR UPDATE protects across processes."""
    key = code_hash(data.invitation_code)
    lock = _registration_locks.setdefault(key, asyncio.Lock())
    async with lock:
        return await _register_locked(db, data, request_ip)
