"""Email 发送速率限制服务

防止验证码/密码重置邮件滥发，60 秒冷却 + 每日上限 5 次。

Redis Key 设计：
- email_rate:{email}:cooldown - 冷却标记 (存在即冷却中, TTL: 60秒)
- email_rate:{email}:count - 今日发送次数 (integer, TTL: 到 UTC 午夜)
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import redis.asyncio as redis

logger = logging.getLogger(__name__)

# 配置常量
COOLDOWN_SECONDS = 60  # 两次发送间的冷却时间
MAX_DAILY_SENDS = 5  # 每日发送上限


@dataclass
class EmailRateLimitResult:
    """Email 速率限制检查结果

    Attributes:
        allowed: 是否允许发送
        cooldown_seconds: 冷却剩余秒数（冷却中才有值）
        daily_limit_reached: 是否达到每日上限
    """

    allowed: bool
    cooldown_seconds: int = 0
    daily_limit_reached: bool = False


def _seconds_until_utc_midnight() -> int:
    """计算距离 UTC 午夜的秒数（作为每日计数的 TTL）"""
    now = datetime.now(UTC)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((midnight - now).total_seconds()))


class EmailRateLimiter:
    """Email 发送速率限制管理器"""

    def __init__(self, redis_conn: redis.Redis):
        self._redis = redis_conn

    def _get_cooldown_key(self, email: str) -> str:
        """获取冷却标记的 Redis Key"""
        return f"email_rate:{email.lower()}:cooldown"

    def _get_count_key(self, email: str) -> str:
        """获取今日计数的 Redis Key"""
        return f"email_rate:{email.lower()}:count"

    async def check_and_record(self, email: str) -> EmailRateLimitResult:
        """检查速率限制并记录本次发送

        规则:
        - 60 秒内只能发送 1 次
        - 每天（UTC）最多发送 5 次

        Args:
            email: 用户 Email

        Returns:
            EmailRateLimitResult: 不允许时带有原因（冷却中或达每日上限）
        """
        cooldown_key = self._get_cooldown_key(email)
        count_key = self._get_count_key(email)

        # 检查 60 秒冷却期
        cooldown_ttl = await self._redis.ttl(cooldown_key)
        if cooldown_ttl > 0:
            return EmailRateLimitResult(allowed=False, cooldown_seconds=cooldown_ttl)

        # 使用 INCR 原子性增加今日计数（超限后的尝试也计入，不影响结果）
        new_count = await self._redis.incr(count_key)

        # 首次计数设置 TTL 到 UTC 午夜（隔日自动重置）
        if new_count == 1:
            await self._redis.expire(count_key, _seconds_until_utc_midnight())

        # 达到每日上限
        if new_count > MAX_DAILY_SENDS:
            logger.info(f"Email daily rate limit reached for {email}")
            return EmailRateLimitResult(allowed=False, daily_limit_reached=True)

        # 允许发送，记录冷却标记
        await self._redis.set(cooldown_key, "1", ex=COOLDOWN_SECONDS)
        return EmailRateLimitResult(allowed=True)
