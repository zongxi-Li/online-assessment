"""认证路由"""

import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import authenticate_user, get_current_user
from app.core.security import create_access_token, create_refresh_token, decode_token
from app.database import get_db
from app.models.identity import User
from app.schemas.common import success
from app.schemas.identity import LoginRequest, RefreshTokenRequest, UserOut, WechatLoginRequest

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login")
async def login(req: LoginRequest, db: Annotated[AsyncSession, Depends(get_db)]):
    user = await authenticate_user(db, req.username, req.password)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": user.role_code})
    refresh = create_refresh_token(user.id)
    return success(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "user": UserOut.model_validate(user).model_dump(),
        }
    )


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

    # 查找或创建用户
    result = await db.execute(select(User).where(User.wechat_openid == openid))
    user = result.scalar_one_or_none()
    if user is None:
        # Mock: 自动注册一个学生账号
        user = User(
            wechat_openid=openid,
            display_name=f"微信用户_{openid[-6:]}",
            user_type="student",
            role_code="student",
            tenant_id="default-tenant",
            permissions=json.dumps(["exam.participate", "learning.read", "learning.update"]),
        )
        db.add(user)
        await db.flush()

    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": user.role_code})
    refresh = create_refresh_token(user.id)
    return success(
        {
            "access_token": access,
            "refresh_token": refresh,
            "token_type": "bearer",
            "user": UserOut.model_validate(user).model_dump(),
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
    if user is None or user.status != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户不存在或已禁用")
    access = create_access_token(user.id, {"tenant": user.tenant_id, "role": user.role_code})
    return success({"access_token": access, "token_type": "bearer"})


@router.get("/me")
async def get_me(user: Annotated[User, Depends(get_current_user)]):
    return success(UserOut.model_validate(user).model_dump())
