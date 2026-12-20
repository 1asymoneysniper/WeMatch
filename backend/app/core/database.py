"""资料库连接配置"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import declarative_base

from app.core.config import settings

# 建立非同步引擎
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.ENVIRONMENT == "development",  # 仅开发环境显示 SQL，生产环境关闭以提升性能
    future=True,
    pool_size=settings.DB_POOL_SIZE,  # 从配置读取连接池大小
    max_overflow=settings.DB_MAX_OVERFLOW,  # 从配置读取最大溢出连接数
    pool_recycle=3600,  # 1 小时回收连接
    pool_pre_ping=True,  # 连接前先 ping，确保连接有效
)

# 建立 Session 工厂
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# 建立 Base 类别
Base = declarative_base()


async def get_db() -> AsyncGenerator[AsyncSession]:
    """取得资料库 Session（依赖注入）

    Transaction 由 handler 自行管理，需明确呼叫 await db.commit()。
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """初始化资料库（建立所有表格）"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db() -> None:
    """关闭资料库连接"""
    await engine.dispose()
