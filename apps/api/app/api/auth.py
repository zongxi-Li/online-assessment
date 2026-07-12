"""认证路由"""

from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import authenticate_user, get_current_user, normalized_role
from app.core.errors import business_error
from app.core.rate_limit import registration_limiter
from app.core.security import create_access_token, create_refresh_token, decode_token, hash_password, verify_password
from app.database import get_db
from app.models.access import WorkerProfile, WorkshopAdminScope
from app.models.identity import User
from app.models.workforce import Position, Team, Workshop
from app.schemas.common import success
from app.schemas.identity import LoginRequest, PasswordChangeRequest, RefreshTokenRequest, UserOut, WechatLoginRequest
from app.schemas.invitation import InvitationRegister
from app.services.audit_service import add_audit_log
from app.services.invitation_service import preview_invitation, register_with_invitation

router = APIRouter(prefix="/auth", tags=["认证"])


def _request_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    return forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")


def user_out(user: User) -> dict:
    data = UserOut.model_validate(user).model_dump()
    data["role_code"] = normalized_role(user)
    return data


def _basic_user_profile(user: User, role: str) -> dict:
    return {
        "id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "phone": user.phone,
        "email": user.email,
        "avatar": user.avatar,
        "role_code": role,
        "status": user.status,
        "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at,
        "created_at": user.created_at,
        "updated_at": user.updated_at,
    }


def _workshop_item(workshop: Workshop | None) -> dict | None:
    if workshop is None:
        return None
    return {
        "id": workshop.id,
        "name": workshop.name,
        "code": workshop.code,
        "status": workshop.status,
    }


async def _worker_profile(db: AsyncSession, user: User) -> dict | None:
    profile = await db.scalar(
        select(WorkerProfile).where(WorkerProfile.user_id == user.id, WorkerProfile.deleted_at.is_(None))
    )
    if profile is None:
        return None
    workshop = await db.get(Workshop, profile.workshop_id) if profile.workshop_id else None
    team = await db.get(Team, profile.team_id) if profile.team_id else None
    position = await db.get(Position, profile.position_id) if profile.position_id else None
    return {
        "id": profile.id,
        "employee_no": profile.employee_no,
        "real_name": profile.real_name,
        "phone": profile.phone,
        "workshop": _workshop_item(workshop),
        "team": {
            "id": team.id,
            "name": team.name,
            "code": team.code,
            "status": team.status,
        }
        if team
        else None,
        "position": {
            "id": position.id,
            "name": position.name,
            "code": position.code,
            "status": position.status,
        }
        if position
        else None,
        "employment_status": profile.employment_status,
        "activation_status": profile.activation_status,
        "created_at": profile.created_at,
        "updated_at": profile.updated_at,
    }


async def _workshop_admin_scope(db: AsyncSession, user: User) -> list[dict]:
    rows = await db.execute(
        select(Workshop)
        .join(WorkshopAdminScope, WorkshopAdminScope.workshop_id == Workshop.id)
        .where(
            WorkshopAdminScope.user_id == user.id,
            WorkshopAdminScope.tenant_id == user.tenant_id,
            Workshop.tenant_id == user.tenant_id,
            Workshop.deleted_at.is_(None),
        )
        .order_by(Workshop.name)
    )
    return [_workshop_item(workshop) for workshop in rows.scalars().all()]


@router.post("/login")
async def login(req: LoginRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    user = await authenticate_user(db, req.username, req.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if normalized_role(user) == "WORKER":
        profile = await db.scalar(select(WorkerProfile).where(WorkerProfile.user_id == user.id))
        if profile and profile.employment_status in {"DISABLED", "RESIGNED"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="工人档案已停用或离职")
    user.last_login_at = datetime.now(timezone.utc)
    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": normalized_role(user)})
    refresh = create_refresh_token(user.id)
    return success(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "user": user_out(user),
        }
    )


@router.post("/invitation-register")
async def invitation_register(
    req: InvitationRegister,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    request_ip = _request_ip(request)
    registration_limiter.check(request_ip)
    try:
        user = await register_with_invitation(db, req, request_ip)
    except IntegrityError:
        await db.rollback()
        raise business_error("REGISTRATION_CONFLICT", "用户名、手机号或工人档案已被占用", 409)
    return success({"user": user_out(user), "registered": True})


@router.get("/invitations/preview")
async def invitation_preview(
    token: Annotated[str, Query(min_length=20, max_length=200)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return success(await preview_invitation(db, token))


@router.post("/wechat/login")
async def wechat_login(req: WechatLoginRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    """微信登录 - Mock 模式下用 code 作为 openid"""
    from app.config import settings

    openid = f"wx_{req.code}"  # Mock: code 直接转 openid
    if settings.WECHAT_APP_ID and settings.WECHAT_APP_SECRET:
        # 真实模式：调用微信 API 获取 openid
        import httpx

        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://api.weixin.qq.com/sns/jscode2session",
                params={
                    "appid": settings.WECHAT_APP_ID,
                    "secret": settings.WECHAT_APP_SECRET,
                    "js_code": req.code,
                    "grant_type": "authorization_code",
                },
            )
            data = resp.json()
            openid = data.get("openid", openid)

    # 微信身份必须由管理员预先绑定到正式工人账号，禁止产生无组织归属的临时账号。
    result = await db.execute(select(User).where(User.wechat_openid == openid))
    user = result.scalar_one_or_none()
    if user is None or user.status.upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="微信身份尚未绑定工人账号")
    if normalized_role(user) != "WORKER":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="该账号不是工人账号")

    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": normalized_role(user)})
    refresh = create_refresh_token(user.id)
    return success(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "user": user_out(user),
        }
    )


@router.post("/refresh")
async def refresh_token(req: RefreshTokenRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    payload = decode_token(req.refresh_token)
    if payload is None or payload.get("type") != "refresh":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="刷新令牌无效")
    user_id = payload.get("sub")
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None or user.status.upper() != "ACTIVE":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": normalized_role(user)})
    return success({"access_token": access, "token_type": "bearer"})


@router.post("/change-password")
async def change_password(
    data: PasswordChangeRequest,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    if not user.hashed_password or not verify_password(data.current_password, user.hashed_password):
        raise business_error("CURRENT_PASSWORD_INVALID", "当前密码不正确", 400)
    if verify_password(data.new_password, user.hashed_password):
        raise business_error("PASSWORD_UNCHANGED", "新密码不能与当前密码相同", 422)
    user.hashed_password = hash_password(data.new_password)
    user.must_change_password = False
    add_audit_log(
        db,
        user,
        "change_password",
        "user",
        user.id,
        request_ip=_request_ip(request),
    )
    await db.flush()
    return success({"id": user.id, "must_change_password": False})


@router.get("/me")
async def get_me(user: Annotated[User, Depends(get_current_user)]):
    return success(user_out(user))


@router.get("/me/profile")
async def get_my_profile(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    role = normalized_role(user)
    profile = {
        "account": _basic_user_profile(user, role),
        "role_code": role,
        "scope": {
            "type": "GLOBAL" if role == "SYSTEM_ADMIN" else role,
            "label": "全公司" if role == "SYSTEM_ADMIN" else "授权车间" if role == "WORKSHOP_ADMIN" else "本人档案",
            "workshops": [],
        },
        "worker_profile": None,
    }
    if role == "WORKSHOP_ADMIN":
        profile["scope"]["workshops"] = await _workshop_admin_scope(db, user)
    elif role == "WORKER":
        worker_profile = await _worker_profile(db, user)
        profile["worker_profile"] = worker_profile
        if worker_profile and worker_profile.get("workshop"):
            profile["scope"]["workshops"] = [worker_profile["workshop"]]
    return success(profile)
