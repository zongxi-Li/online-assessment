"""pytest 配置 - 使用 SQLite 内存数据库进行测试"""

import asyncio
import os
import sys
from pathlib import Path

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

# 设置测试环境变量
os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "sqlite+aiosqlite:///file::memory:?cache=shared&uri=true",
)
os.environ["MODEL_GATEWAY_URL"] = ""  # 强制 Mock AI
os.environ["APP_SECRET_KEY"] = "test-secret-key"

# 添加项目路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app.ai.gateway import gateway  # noqa: E402
from app.config import settings  # noqa: E402
from app.database import Base, async_session_factory, engine  # noqa: E402
from app.main import app  # noqa: E402

MODEL_RUNTIME_SETTING_NAMES = (
    "VISUAL_MODEL_PROVIDER",
    "VISUAL_MODEL_BASE_URL",
    "VISUAL_MODEL_API_KEY",
    "VISUAL_MODEL_NAME",
    "VISUAL_MODEL_TIMEOUT_SECONDS",
    "VISUAL_MODEL_READ_TIMEOUT_SECONDS",
    "QUESTION_MODEL_PROVIDER",
    "QUESTION_MODEL_BASE_URL",
    "QUESTION_MODEL_API_KEY",
    "QUESTION_MODEL_NAME",
    "QUESTION_MODEL_TIMEOUT_SECONDS",
    "REVIEW_MODEL_PROVIDER",
    "REVIEW_MODEL_BASE_URL",
    "REVIEW_MODEL_API_KEY",
    "REVIEW_MODEL_NAME",
    "REVIEW_MODEL_TIMEOUT_SECONDS",
)


@pytest.fixture(scope="session")
def event_loop():
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(autouse=True)
async def setup_database():
    model_runtime_snapshot = {
        name: getattr(settings, name) for name in MODEL_RUNTIME_SETTING_NAMES
    }
    gateway.real = None
    """每个测试前重建数据库"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from app.core.rate_limit import registration_limiter
    registration_limiter.clear()
    yield
    gateway.real = None
    for name, value in model_runtime_snapshot.items():
        setattr(settings, name, value)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def client():
    """HTTP 客户端"""
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def db_session():
    """数据库会话"""
    async with async_session_factory() as session:
        yield session


@pytest_asyncio.fixture
async def auth_token(client):
    """获取认证令牌 - 先创建管理员"""
    from app.core.security import hash_password
    from app.models.identity import Tenant, User

    async with async_session_factory() as session:
        # 创建租户
        tenant = Tenant(id="test-tenant", name="测试机构", code="test", status="active")
        session.add(tenant)
        await session.flush()
        # 创建管理员
        admin = User(
            id="test-admin-id",
            tenant_id="test-tenant",
            username="admin",
            display_name="管理员",
            hashed_password=hash_password("admin123"),
            user_type="system_admin",
            role_code="SYSTEM_ADMIN",
            is_super_admin=False,
            permissions='["*"]',
            status="ACTIVE",
        )
        session.add(admin)
        await session.commit()

    # 登录获取令牌
    resp = await client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "admin123"},
    )
    assert resp.status_code == 200, f"登录失败: {resp.text}"
    token = resp.json()["data"]["access_token"]
    return token


@pytest_asyncio.fixture
async def auth_client(client, auth_token):
    """带认证的 HTTP 客户端"""
    client.headers["Authorization"] = f"Bearer {auth_token}"
    return client
