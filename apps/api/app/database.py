"""数据库连接和会话管理"""

from collections.abc import AsyncGenerator

from sqlalchemy import MetaData
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.config import settings

# 命名约定，便于 Alembic 自动生成迁移
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


# 开发环境使用 SQLite，生产使用 PostgreSQL
DATABASE_URL = settings.DATABASE_URL
if settings.is_dev and DATABASE_URL.startswith("postgresql"):
    # 开发时如果配置了 PostgreSQL 但不可用，回退到 SQLite
    pass

# 异步引擎
engine = create_async_engine(
    DATABASE_URL,
    echo=settings.APP_DEBUG and settings.is_dev,
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_MAX_OVERFLOW,
)

async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖：获取数据库会话"""
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_db_no_commit() -> AsyncGenerator[AsyncSession, None]:
    """获取数据库会话但不自动提交（用于只读操作）"""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
