"""Token 全局失效服务

用于密码重置等场景，使该用户所有现有 Token 失效。

Redis Key 设计：
- token_invalidated:{user_id} - 失效时间戳 (Unix timestamp, TTL: 7天)

原理：
- 密码重置时，记录当前时间戳
- Token 验证时，检查 Token 的 iat 是否早于此时间戳
- 如果 Token 是在失效时间之前创建的，则拒绝
"""

import logging
from datetime import UTC, datetime

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

# TTL 设为 7 天（略长于 refresh token 有效期）
INVALIDATION_TTL = 7 * 24 * 60 * 60  # 7 days in seconds


class TokenInvalidator:
    """Token 全局失效管理器"""

    _redis: aioredis.Redis | None = None

    @classmethod
    def set_redis(cls, redis_conn: aioredis.Redis) -> None:
        """设置 Redis 连线"""
        cls._redis = redis_conn
        logger.info("TokenInvalidator Redis connection configured")

    @classmethod
    def _get_key(cls, user_id: str) -> str:
        """获取 Redis Key"""
        return f"token_invalidated:{user_id}"

    @classmethod
    async def invalidate_all_tokens(cls, user_id: str) -> None:
        """使该用户所有 Token 失效

        Args:
            user_id: 用户 ID
        """
        if not cls._redis:
            logger.critical("TokenInvalidator: Redis not configured, cannot invalidate tokens")
            raise RuntimeError("Redis is required for token invalidation")

        key = cls._get_key(user_id)
        timestamp = int(datetime.now(UTC).timestamp())

        try:
            await cls._redis.set(key, str(timestamp), ex=INVALIDATION_TTL)
            logger.info(f"All tokens invalidated for user {user_id}")
        except aioredis.RedisError as e:
            logger.error(f"Failed to invalidate tokens for user {user_id}: {e}")

    @classmethod
    async def is_token_valid(cls, user_id: str, token_iat: int) -> bool:
        """检查 Token 是否有效（未被全局失效）

        Args:
            user_id: 用户 ID
            token_iat: Token 的 issued at 时间戳

        Returns:
            bool: True 如果 Token 有效，False 如果已被失效
        """
        if not cls._redis:
            logger.critical("TokenInvalidator: Redis not configured, rejecting token for safety")
            return False

        key = cls._get_key(user_id)

        try:
            invalidated_at = await cls._redis.get(key)
            if invalidated_at is None:
                # 没有失效记录，Token 有效
                return True

            # 如果 Token 是在失效时间之前创建的，则无效
            invalidated_timestamp = int(invalidated_at)
            if token_iat < invalidated_timestamp:
                logger.debug(
                    f"Token rejected for user {user_id}: issued at {token_iat}, invalidated at {invalidated_timestamp}"
                )
                return False

            return True
        except aioredis.RedisError as e:
            logger.critical(f"TokenInvalidator: Redis error, rejecting token for safety: {e}")
            return False


# 全局实例（供 main.py 初始化）
token_invalidator = TokenInvalidator()
