"""Email 发送速率限制测试

测试 EmailRateLimiter 服务。
"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.services import email_rate_limiter
from app.services.email_rate_limiter import (
    COOLDOWN_SECONDS,
    MAX_DAILY_SENDS,
    EmailRateLimiter,
    _seconds_until_utc_midnight,
)


@pytest.fixture
def mock_redis():
    """Mock Redis 连线"""
    redis = AsyncMock()
    redis.ttl = AsyncMock(return_value=-2)  # Key 不存在
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock()
    redis.set = AsyncMock()
    return redis


@pytest.fixture
def limiter(mock_redis):
    """建立 EmailRateLimiter 实例"""
    return EmailRateLimiter(mock_redis)


class TestEmailRateLimiter:
    """EmailRateLimiter 单元测试"""

    @pytest.mark.asyncio
    async def test_first_send_allowed(self, limiter, mock_redis):
        """测试：首次发送允许，并设置计数 TTL 与冷却标记"""
        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is True
        assert result.cooldown_seconds == 0
        assert result.daily_limit_reached is False
        mock_redis.expire.assert_called_once()  # 首次计数设置 TTL 到午夜
        mock_redis.set.assert_called_once()  # 记录 60 秒冷却
        assert mock_redis.set.call_args.kwargs["ex"] == COOLDOWN_SECONDS

    @pytest.mark.asyncio
    async def test_cooldown_blocks_send(self, limiter, mock_redis):
        """测试：冷却期内拒绝发送，回报剩余秒数"""
        mock_redis.ttl.return_value = 30

        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is False
        assert result.cooldown_seconds == 30
        assert result.daily_limit_reached is False
        mock_redis.incr.assert_not_called()  # 冷却中不计入今日次数

    @pytest.mark.asyncio
    async def test_daily_limit_reached(self, limiter, mock_redis):
        """测试：达到每日上限拒绝发送，且不记录冷却"""
        mock_redis.incr.return_value = MAX_DAILY_SENDS + 1

        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is False
        assert result.daily_limit_reached is True
        mock_redis.set.assert_not_called()

    @pytest.mark.asyncio
    async def test_last_send_of_the_day_allowed(self, limiter, mock_redis):
        """测试：第 MAX_DAILY_SENDS 次仍允许（上限是「最多 5 次」而非「少于 5 次」）"""
        mock_redis.incr.return_value = MAX_DAILY_SENDS

        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is True
        assert result.daily_limit_reached is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("ttl", "allowed"), [(1, False), (0, True), (-2, True)])
    async def test_cooldown_boundary(self, limiter, mock_redis, ttl, allowed):
        """测试：冷却剩 1 秒仍挡下；TTL 0（即将过期）或 -2（不存在）放行"""
        mock_redis.ttl.return_value = ttl

        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is allowed
        assert result.cooldown_seconds == (ttl if not allowed else 0)

    @pytest.mark.asyncio
    async def test_subsequent_send_keeps_count_ttl(self, limiter, mock_redis):
        """测试：非首次发送不重设计数 TTL"""
        mock_redis.incr.return_value = 2

        result = await limiter.check_and_record("test@example.com")

        assert result.allowed is True
        mock_redis.expire.assert_not_called()

    @pytest.mark.asyncio
    async def test_email_case_insensitive(self, limiter, mock_redis):
        """测试：Email 大小写不敏感（Key 统一小写）"""
        await limiter.check_and_record("Test@Example.com")

        assert mock_redis.incr.call_args[0][0] == "email_rate:test@example.com:count"
        assert mock_redis.ttl.call_args[0][0] == "email_rate:test@example.com:cooldown"
        assert mock_redis.set.call_args[0][0] == "email_rate:test@example.com:cooldown"


def test_seconds_until_utc_midnight_range():
    """测试：距 UTC 午夜秒数在合理范围内"""
    seconds = _seconds_until_utc_midnight()
    assert 1 <= seconds <= 86400


@pytest.fixture
def freeze_now(monkeypatch):
    """冻结 email_rate_limiter 内的 datetime.now

    模拟部署在台湾时区（UTC+8）的主机：now() 不带 tz 时回传当地时间，
    确保「UTC 午夜」真的以 UTC 计算（在 UTC 主机上两者无从区分）。
    """

    def _freeze(frozen: datetime) -> None:
        class _FrozenDatetime(datetime):
            @classmethod
            def now(cls, tz=None):
                if tz is None:
                    return (frozen + timedelta(hours=8)).replace(tzinfo=None)
                return frozen.astimezone(tz)

        monkeypatch.setattr(email_rate_limiter, "datetime", _FrozenDatetime)

    return _freeze


@pytest.mark.parametrize(
    ("frozen", "expected"),
    [
        (datetime(2026, 1, 1, 12, 0, tzinfo=UTC), 12 * 3600),
        # 29.000001 秒 → 距午夜 30.999999 秒，无条件舍去为 30
        (datetime(2026, 1, 1, 23, 59, 29, 1, tzinfo=UTC), 30),
        # 不足 1 秒时至少回传 1（Redis TTL 不能为 0）
        (datetime(2026, 1, 1, 23, 59, 59, 1, tzinfo=UTC), 1),
    ],
)
def test_seconds_until_utc_midnight(freeze_now, frozen, expected):
    """测试：以 UTC 计算到下一个午夜的秒数"""
    freeze_now(frozen)
    assert _seconds_until_utc_midnight() == expected
