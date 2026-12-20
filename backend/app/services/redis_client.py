"""Redis 客户端服务

提供 Redis 连线管理和通用操作封装。
用于登入限制、快取等功能。
"""

import logging
from typing import Optional

import redis.asyncio as redis

from app.core.config import settings

logger = logging.getLogger(__name__)


class RedisClient:
    """Redis 客户端管理器

    使用单例模式管理 Redis 连线池。
    """

    _instance: Optional["RedisClient"] = None
    _pool: redis.ConnectionPool | None = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    async def get_connection(self) -> redis.Redis:
        """获取 Redis 连线

        Returns:
            redis.Redis: Redis 连线实例
        """
        if self._pool is None:
            self._pool = redis.ConnectionPool.from_url(
                settings.REDIS_URL,
                encoding="utf-8",
                decode_responses=True,
                max_connections=settings.REDIS_MAX_CONNECTIONS,
            )
            logger.info(f"Redis connection pool created: {settings.REDIS_URL}")
        return redis.Redis(connection_pool=self._pool)

    async def close(self):
        """关闭连线池"""
        if self._pool:
            await self._pool.disconnect()
            self._pool = None
            logger.info("Redis connection pool closed")


# 全局单例
redis_client = RedisClient()

# 快取 Key 常数
INTEREST_TAGS_CACHE_KEY = "cache:interest_tags"


async def get_redis() -> redis.Redis:
    """依赖注入用的 Redis 连线获取函数"""
    return await redis_client.get_connection()
