"""登入失败次数限制测试

测试 LoginLimiter 服务和登入 API 整合。
"""

from unittest.mock import AsyncMock

import pytest

from app.services.login_limiter import (
    ATTEMPT_WINDOW,
    LOCKOUT_SECONDS,
    MAX_ATTEMPTS,
    LoginAttemptResult,
    LoginLimiter,
)


@pytest.fixture
def mock_redis():
    """Mock Redis 连线"""
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    redis.ttl = AsyncMock(return_value=-2)  # Key 不存在
    redis.incr = AsyncMock(return_value=1)
    redis.expire = AsyncMock()
    redis.set = AsyncMock()
    redis.delete = AsyncMock()
    return redis


@pytest.fixture
def limiter(mock_redis):
    """建立 LoginLimiter 实例"""
    return LoginLimiter(mock_redis)


class TestLoginLimiter:
    """LoginLimiter 单元测试"""

    @pytest.mark.asyncio
    async def test_check_status_not_locked(self, limiter, mock_redis):
        """测试：未锁定状态"""
        result = await limiter.check_status("test@example.com")

        assert result.is_locked is False
        assert result.remaining_attempts == MAX_ATTEMPTS
        assert result.lockout_seconds == 0

    @pytest.mark.asyncio
    async def test_check_status_locked(self, limiter, mock_redis):
        """测试：已锁定状态"""
        mock_redis.ttl.return_value = 600  # 还有 10 分钟

        result = await limiter.check_status("test@example.com")

        assert result.is_locked is True
        assert result.remaining_attempts == 0
        assert result.lockout_seconds == 600

    @pytest.mark.asyncio
    async def test_check_status_with_previous_attempts(self, limiter, mock_redis):
        """测试：有之前的失败尝试"""
        mock_redis.get.return_value = "3"  # 已失败 3 次

        result = await limiter.check_status("test@example.com")

        assert result.is_locked is False
        assert result.remaining_attempts == MAX_ATTEMPTS - 3
        assert result.lockout_seconds == 0

    @pytest.mark.asyncio
    async def test_check_status_locked_with_one_second_left(self, limiter, mock_redis):
        """测试：锁定只剩 1 秒时仍是锁定状态"""
        mock_redis.ttl.return_value = 1

        result = await limiter.check_status("test@example.com")

        assert (result.is_locked, result.lockout_seconds) == (True, 1)

    @pytest.mark.asyncio
    async def test_check_status_remaining_never_negative(self, limiter, mock_redis):
        """测试：失败次数超过上限（例如锁定刚过期）时剩余次数为 0，不会是负数或 1"""
        mock_redis.get.return_value = str(MAX_ATTEMPTS + 2)

        result = await limiter.check_status("test@example.com")

        assert (result.is_locked, result.remaining_attempts) == (False, 0)

    @pytest.mark.asyncio
    async def test_record_failure_first_attempt(self, limiter, mock_redis):
        """测试：记录第一次失败"""
        mock_redis.incr.return_value = 1

        result = await limiter.record_failure("test@example.com")

        assert result.is_locked is False
        assert result.remaining_attempts == MAX_ATTEMPTS - 1
        assert result.lockout_seconds == 0
        mock_redis.incr.assert_called_once_with("login_attempts:test@example.com")
        # 首次失败要设置 TTL（否则计数永不过期，旧的失败会一直累积）
        mock_redis.expire.assert_called_once_with("login_attempts:test@example.com", ATTEMPT_WINDOW)

    @pytest.mark.asyncio
    async def test_record_failure_subsequent_attempt(self, limiter, mock_redis):
        """测试：记录后续失败（非首次）"""
        mock_redis.incr.return_value = 3

        result = await limiter.record_failure("test@example.com")

        assert result.is_locked is False
        assert result.remaining_attempts == MAX_ATTEMPTS - 3
        mock_redis.expire.assert_not_called()  # 非首次不需设置 TTL

    @pytest.mark.asyncio
    async def test_record_failure_triggers_lockout(self, limiter, mock_redis):
        """测试：达到上限触发锁定"""
        mock_redis.incr.return_value = MAX_ATTEMPTS

        result = await limiter.record_failure("test@example.com")

        assert result.is_locked is True
        assert result.remaining_attempts == 0
        assert result.lockout_seconds == LOCKOUT_SECONDS
        # 锁定标记必须写到 check_status 会检查的 key，且带 TTL（否则永久锁死）
        mock_redis.set.assert_called_once_with(
            "login_lockout:test@example.com", "1", ex=LOCKOUT_SECONDS
        )
        mock_redis.delete.assert_called_once_with("login_attempts:test@example.com")

    @pytest.mark.asyncio
    async def test_clear_attempts(self, limiter, mock_redis):
        """测试：清除尝试记录"""
        await limiter.clear_attempts("test@example.com")

        mock_redis.delete.assert_called_once()

    @pytest.mark.asyncio
    async def test_email_case_insensitive(self, limiter, mock_redis):
        """测试：Email 大小写不敏感"""
        await limiter.check_status("Test@Example.COM")

        # 验证使用小写 key
        call_args = mock_redis.ttl.call_args[0][0]
        assert "test@example.com" in call_args


class TestLoginAttemptResult:
    """LoginAttemptResult 资料类测试"""

    def test_dataclass_creation(self):
        """测试：建立结果物件"""
        result = LoginAttemptResult(is_locked=True, remaining_attempts=0, lockout_seconds=900)

        assert result.is_locked is True
        assert result.remaining_attempts == 0
        assert result.lockout_seconds == 900
