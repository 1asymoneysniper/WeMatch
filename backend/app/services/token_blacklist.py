"""Token 黑名单服务

用于在登出时将 Token 加入黑名单，防止已登出的 Token 被继续使用。

支援 Redis 存储（生产环境推荐）和内存回退（Redis 不可用时自动切换）。

Redis Key 设计：
- blacklist:{token_hash} - Token 黑名单标记 (value: "1", TTL: Token 剩余有效期)
- 使用 SHA256 hash 缩短 Key（原始 JWT 约 300+ 字元）
"""

import asyncio
import contextlib
import hashlib
import logging
from datetime import UTC, datetime

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class TokenBlacklist:
    """Token 黑名单管理器

    支援 Redis 存储（优先）和内存回退。
    当 Redis 不可用时，自动回退到内存存储并记录警告。

    Attributes:
        _redis: Redis 连线（可选）
        _use_redis: Redis 是否可用的标记
        _fallback: 内存回退存储
        _lock: 并发安全锁
    """

    def __init__(self, redis_client: aioredis.Redis | None = None):
        """初始化 Token 黑名单管理器

        Args:
            redis_client: Redis 连线（可选，不提供时使用纯内存模式）
        """
        self._redis: aioredis.Redis | None = redis_client
        self._use_redis: bool = redis_client is not None
        # 内存回退存储: token -> 过期时间
        self._fallback: dict[str, datetime] = {}
        self._lock = asyncio.Lock()
        self._cleanup_task: asyncio.Task | None = None

    async def set_redis(self, redis_client: aioredis.Redis) -> None:
        """设置或更新 Redis 连线

        Args:
            redis_client: Redis 连线
        """
        self._redis = redis_client
        self._use_redis = True
        logger.info("Token blacklist Redis connection configured")

    @staticmethod
    def _hash_token(token: str) -> str:
        """将 Token 转为短 hash（避免 Redis Key 过长）

        Args:
            token: JWT Token

        Returns:
            str: 32 字元的 SHA256 hash
        """
        return hashlib.sha256(token.encode()).hexdigest()[:32]

    async def add(self, token: str, expires_at: datetime) -> None:
        """将 Token 加入黑名单

        Args:
            token: JWT Token
            expires_at: Token 的原始过期时间（用于计算 TTL）
        """
        # 计算 TTL（秒）
        ttl = int((expires_at - datetime.now(UTC)).total_seconds())
        if ttl <= 0:
            # Token 已过期，无需加入黑名单
            logger.debug("Token already expired, skipping blacklist")
            return

        token_hash = self._hash_token(token)

        # 尝试 Redis
        if self._redis and self._use_redis:
            try:
                await self._redis.set(f"blacklist:{token_hash}", "1", ex=ttl)
                logger.info(f"Token added to Redis blacklist, TTL: {ttl}s")
                return
            except aioredis.RedisError as e:
                logger.warning(f"Redis unavailable for blacklist add, falling back to memory: {e}")
                self._use_redis = False

        # 内存回退
        async with self._lock:
            self._fallback[token] = expires_at
            logger.info(f"Token added to memory blacklist (fallback), expires at {expires_at}")

    async def is_blacklisted(self, token: str) -> bool:
        """检查 Token 是否在黑名单中

        Args:
            token: JWT Token

        Returns:
            bool: True 如果在黑名单中
        """
        token_hash = self._hash_token(token)

        # 尝试 Redis
        if self._redis and self._use_redis:
            try:
                result = await self._redis.exists(f"blacklist:{token_hash}")
                return result > 0
            except aioredis.RedisError as e:
                logger.warning(
                    f"Redis unavailable for blacklist check, falling back to memory: {e}"
                )
                self._use_redis = False

        # 内存回退检查
        async with self._lock:
            if token in self._fallback:
                expires_at = self._fallback[token]
                if expires_at < datetime.now(UTC):
                    # Token 已过期，从内存移除
                    del self._fallback[token]
                    return False
                return True
            return False

    async def remove(self, token: str) -> bool:
        """从黑名单移除 Token（通常用于测试）

        Args:
            token: JWT Token

        Returns:
            bool: True 如果成功移除
        """
        token_hash = self._hash_token(token)
        removed = False

        # 尝试从 Redis 移除
        if self._redis and self._use_redis:
            try:
                result = await self._redis.delete(f"blacklist:{token_hash}")
                removed = result > 0
            except aioredis.RedisError as e:
                logger.warning(f"Redis unavailable for blacklist remove: {e}")

        # 同时从内存移除
        async with self._lock:
            if token in self._fallback:
                del self._fallback[token]
                removed = True

        return removed

    async def cleanup_expired(self) -> int:
        """清理已过期的内存 Token（Redis 有自动 TTL）

        Returns:
            int: 清理的 Token 数量
        """
        async with self._lock:
            now = datetime.now(UTC)
            expired_tokens = [
                token for token, expires_at in self._fallback.items() if expires_at < now
            ]

            for token in expired_tokens:
                del self._fallback[token]

            if expired_tokens:
                logger.info(
                    f"Cleaned up {len(expired_tokens)} expired tokens from memory blacklist"
                )

            return len(expired_tokens)

    async def start_cleanup_task(self):
        """启动定期清理任务（用于内存回退时的清理）"""
        if self._cleanup_task is None:
            self._cleanup_task = asyncio.create_task(self._periodic_cleanup())
            logger.info("Started token blacklist cleanup task")

    async def stop_cleanup_task(self):
        """停止定期清理任务"""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._cleanup_task
            self._cleanup_task = None
            logger.info("Stopped token blacklist cleanup task")

    async def _periodic_cleanup(self):
        """定期清理过期 Token（每 5 分钟执行一次）"""
        while True:
            try:
                await asyncio.sleep(300)  # 5 分钟
                await self.cleanup_expired()
            except asyncio.CancelledError:
                logger.info("Token blacklist cleanup task cancelled")
                break
            except Exception as e:
                logger.error(f"Error in token blacklist cleanup: {e}", exc_info=True)

    async def get_blacklist_size(self) -> int:
        """获取黑名单大小（用于监控）

        Returns:
            int: 黑名单中的 Token 数量（仅计算内存，Redis 需另行查询）
        """
        async with self._lock:
            return len(self._fallback)

    def is_using_redis(self) -> bool:
        """检查是否正在使用 Redis

        Returns:
            bool: True 如果使用 Redis，False 如果使用内存回退
        """
        return self._use_redis and self._redis is not None


# 全局单例实例（初始无 Redis，在 main.py lifespan 中设置）
token_blacklist = TokenBlacklist()
