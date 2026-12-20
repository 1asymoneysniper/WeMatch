"""Email 验证码存储服务"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class VerificationCodeStore:
    """带过期机制的验证码存储

    支援 Redis 存储（优先）和内存回退。
    当 Redis 不可用时，自动回退到内存存储并记录警告。

    Redis Key 设计：
    - verify:{email} - 验证码 (value: 6 位数码, TTL: 600 秒)
    """

    def __init__(self, ttl_minutes: int = 10, redis_client: aioredis.Redis | None = None):
        """初始化验证码存储

        Args:
            ttl_minutes: 验证码过期时间（分钟）
            redis_client: Redis 连线（可选，不提供时使用纯内存模式）
        """
        self._redis: aioredis.Redis | None = redis_client
        self._use_redis: bool = redis_client is not None
        # 内存回退存储: email -> (code, expires_at)
        self._fallback: dict[str, tuple[str, datetime]] = {}
        self._lock = asyncio.Lock()
        self._ttl = timedelta(minutes=ttl_minutes)
        self._ttl_seconds = ttl_minutes * 60

    async def set_redis(self, redis_client: aioredis.Redis) -> None:
        """设置或更新 Redis 连线

        Args:
            redis_client: Redis 连线
        """
        self._redis = redis_client
        self._use_redis = True
        logger.info("VerificationCodeStore Redis connection configured")

    async def set(self, email: str, code: str) -> None:
        """设置验证码，带过期时间

        Args:
            email: 用户 Email
            code: 6 位数验证码
        """
        key = f"verify:{email.lower()}"

        # 尝试 Redis
        if self._redis and self._use_redis:
            try:
                await self._redis.set(key, code, ex=self._ttl_seconds)
                logger.debug(f"Verification code stored in Redis for {email}")
                return
            except aioredis.RedisError as e:
                logger.warning(
                    f"Redis unavailable for verification code, falling back to memory: {e}"
                )
                self._use_redis = False

        # 内存回退
        async with self._lock:
            expires_at = datetime.now(UTC) + self._ttl
            self._fallback[email.lower()] = (code, expires_at)
            logger.debug(f"Verification code stored in memory (fallback) for {email}")

    async def get(self, email: str) -> str | None:
        """获取验证码，自动检查过期

        Args:
            email: 用户 Email

        Returns:
            验证码，如果不存在或已过期返回 None
        """
        key = f"verify:{email.lower()}"

        # 尝试 Redis
        if self._redis and self._use_redis:
            try:
                return await self._redis.get(key)
            except aioredis.RedisError as e:
                logger.warning(
                    f"Redis unavailable for verification code get, falling back to memory: {e}"
                )
                self._use_redis = False

        # 内存回退
        async with self._lock:
            email_lower = email.lower()
            if email_lower not in self._fallback:
                return None

            code, expires_at = self._fallback[email_lower]

            # 检查是否过期
            if datetime.now(UTC) > expires_at:
                del self._fallback[email_lower]
                return None

            return code

    async def delete(self, email: str) -> None:
        """删除验证码

        Args:
            email: 用户 Email
        """
        key = f"verify:{email.lower()}"

        # 尝试从 Redis 删除
        if self._redis and self._use_redis:
            try:
                await self._redis.delete(key)
            except aioredis.RedisError as e:
                logger.warning(f"Redis unavailable for verification code delete: {e}")

        # 同时从内存删除
        async with self._lock:
            self._fallback.pop(email.lower(), None)

    async def cleanup_expired(self) -> int:
        """清理过期的内存验证码（Redis 有自动 TTL）

        Returns:
            清理的验证码数量
        """
        async with self._lock:
            now = datetime.now(UTC)
            expired_keys = [
                email for email, (_, expires_at) in self._fallback.items() if now > expires_at
            ]

            for email in expired_keys:
                del self._fallback[email]

            if expired_keys:
                logger.info(
                    f"Cleaned up {len(expired_keys)} expired verification codes from memory"
                )

            return len(expired_keys)

    def is_using_redis(self) -> bool:
        """检查是否正在使用 Redis

        Returns:
            bool: True 如果使用 Redis，False 如果使用内存回退
        """
        return self._use_redis and self._redis is not None


# 验证码储存（10 分钟过期）
# 初始无 Redis，在 main.py lifespan 中设置
verification_codes = VerificationCodeStore(ttl_minutes=10)
