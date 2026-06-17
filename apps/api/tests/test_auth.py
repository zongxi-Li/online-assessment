"""认证与基础 API 测试"""

import pytest


@pytest.mark.asyncio
async def test_health_check(client):
    """健康检查"""
    resp = await client.get("/api/system/health")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["status"] == "healthy"
    assert data["ai_mode"] == "mock"


@pytest.mark.asyncio
async def test_root(client):
    """根路径"""
    resp = await client.get("/")
    assert resp.status_code == 200
    assert "version" in resp.json()


@pytest.mark.asyncio
async def test_login_success(client, auth_token):
    """登录成功"""
    assert auth_token is not None
    assert len(auth_token) > 10


@pytest.mark.asyncio
async def test_login_wrong_password(client):
    """登录失败 - 错误密码"""
    # 先创建用户
    from app.core.security import hash_password
    from app.database import async_session_factory
    from app.models.identity import Tenant, User

    async with async_session_factory() as session:
        tenant = Tenant(id="t1", name="T1", code="t1", status="active")
        session.add(tenant)
        await session.flush()
        user = User(
            id="u1", tenant_id="t1", username="user1", display_name="U1",
            hashed_password=hash_password("pass123"), status="active",
        )
        session.add(user)
        await session.commit()

    resp = await client.post(
        "/api/auth/login",
        json={"username": "user1", "password": "wrong"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_me_endpoint(auth_client):
    """获取当前用户信息"""
    resp = await auth_client.get("/api/auth/me")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["username"] == "admin"
    assert data["is_super_admin"] is True


@pytest.mark.asyncio
async def test_dashboard(auth_client):
    """工作台"""
    resp = await auth_client.get("/api/dashboard")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert "questions" in data
    assert "exams" in data
