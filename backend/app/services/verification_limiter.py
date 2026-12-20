"""验证码尝试次数限制服务

防止暴力破解验证码，5 次失败后锁定 15 分钟。

Redis Key 设计：
- verify_attempts:{email} - 失败次数 (integer, TTL: 15分钟)
- verify_lockout:{email} - 锁定标记 (存在即锁定, TTL: 15分钟)
"""

import logging
from dataclasses import dataclass

import redis.asyncio as redis

logger = logging.getLogger(__name__)

# 配置常量
MAX_VERIFY_ATTEMPTS = 5  # 最大尝试次数
LOCKOUT_SECONDS = 900  # 锁定时间（15 分钟）
ATTEMPT_WINDOW = 900  # 尝试计数窗口（15 分钟）


@dataclass
class VerifyAttemptResult:
    """验证尝试结果

    Attributes:
        is_locked: 是否被锁定
        remaining_attempts: 剩余尝试次数（锁定时为 0）
        lockout_seconds: 锁定剩余秒数（未锁定时为 0）
    """

    is_locked: bool
    remaining_attempts: int
    lockout_seconds: int


class VerificationLimiter:
    """验证码尝试限制管理器"""

    def __init__(self, redis_conn: redis.Redis):
        self._redis = redis_conn

    def _get_attempts_key(self, email: str) -> str:
        """获取尝试次数的 Redis Key"""
        return f"verify_attempts:{email.lower()}"

    def _get_lockout_key(self, email: str) -> str:
        """获取锁定状态的 Redis Key"""
        return f"verify_lockout:{email.lower()}"

    async def check_status(self, email: str) -> VerifyAttemptResult:
        """检查验证状态

        Args:
            email: 用户 Email

        Returns:
            VerifyAttemptResult: 包含锁定状态、剩余次数、锁定时间
        """
        lockout_key = self._get_lockout_key(email)
        attempts_key = self._get_attempts_key(email)

        # 检查是否被锁定
        lockout_ttl = await self._redis.ttl(lockout_key)
        if lockout_ttl > 0:
            return VerifyAttemptResult(
                is_locked=True, remaining_attempts=0, lockout_seconds=lockout_ttl
            )

        # 获取当前尝试次数
        attempts = await self._redis.get(attempts_key)
        current_attempts = int(attempts) if attempts else 0
        remaining = max(0, MAX_VERIFY_ATTEMPTS - current_attempts)

        return VerifyAttemptResult(is_locked=False, remaining_attempts=remaining, lockout_seconds=0)

    async def record_failure(self, email: str) -> VerifyAttemptResult:
        """记录验证失败

        Args:
            email: 用户 Email

        Returns:
            VerifyAttemptResult: 更新后的状态
        """
        attempts_key = self._get_attempts_key(email)
        lockout_key = self._get_lockout_key(email)

        # 使用 INCR 原子性增加失败次数
        new_count = await self._redis.incr(attempts_key)

        # 首次失败设置 TTL
        if new_count == 1:
            await self._redis.expire(attempts_key, ATTEMPT_WINDOW)

        logger.info(
            f"Verification failure recorded for {email}, attempt {new_count}/{MAX_VERIFY_ATTEMPTS}"
        )

        # 达到上限，触发锁定
        if new_count >= MAX_VERIFY_ATTEMPTS:
            await self._redis.set(lockout_key, "1", ex=LOCKOUT_SECONDS)
            # 清除尝试计数（锁定期间不需要）
            await self._redis.delete(attempts_key)
            logger.warning(f"Verification locked for {email} due to {new_count} failed attempts")

            return VerifyAttemptResult(
                is_locked=True, remaining_attempts=0, lockout_seconds=LOCKOUT_SECONDS
            )

        return VerifyAttemptResult(
            is_locked=False, remaining_attempts=MAX_VERIFY_ATTEMPTS - new_count, lockout_seconds=0
        )

    async def clear_attempts(self, email: str) -> None:
        """清除验证尝试记录（验证成功时调用）

        Args:
            email: 用户 Email
        """
        attempts_key = self._get_attempts_key(email)
        await self._redis.delete(attempts_key)
        logger.debug(f"Verification attempts cleared for {email}")
