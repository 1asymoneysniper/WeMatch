"""Token 全局失效（密码重置后使旧 Token 失效）单元测试

API 整合（修改密码后旧 Token 被拒）见 test_auth.py。
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as aioredis

from app.services.token_invalidator import INVALIDATION_TTL, TokenInvalidator


@pytest.fixture
def mock_redis(monkeypatch):
    redis = AsyncMock()
    redis.get = AsyncMock(return_value=None)
    monkeypatch.setattr(TokenInvalidator, "_redis", redis)
    return redis


@pytest.fixture
def no_redis(monkeypatch):
    monkeypatch.setattr(TokenInvalidator, "_redis", None)


class TestInvalidateAllTokens:
    async def test_records_current_utc_timestamp_with_ttl(self, mock_redis):
        """写入目前时间戳并带 TTL（7 天，略长于 refresh token 效期），否则 key 永不过期"""
        before = int(datetime.now(UTC).timestamp())

        await TokenInvalidator.invalidate_all_tokens("user-1")

        after = int(datetime.now(UTC).timestamp())
        [call] = mock_redis.set.await_args_list
        key, value = call.args
        assert key == "token_invalidated:user-1"
        assert before <= int(value) <= after
        assert call.kwargs == {"ex": INVALIDATION_TTL}
        assert INVALIDATION_TTL == 7 * 24 * 60 * 60

    async def test_without_redis_refuses(self, no_redis):
        """没有 Redis 时无法使旧 Token 失效，必须明确失败而非假装成功"""
        with pytest.raises(RuntimeError, match="^Redis is required for token invalidation$"):
            await TokenInvalidator.invalidate_all_tokens("user-1")

    async def test_redis_error_is_logged_not_raised(self, mock_redis):
        mock_redis.set.side_effect = aioredis.RedisError("down")

        await TokenInvalidator.invalidate_all_tokens("user-1")


class TestIsTokenValid:
    async def test_no_record_is_valid(self, mock_redis):
        assert await TokenInvalidator.is_token_valid("user-1", 100) is True
        mock_redis.get.assert_awaited_once_with("token_invalidated:user-1")

    @pytest.mark.parametrize(
        ("token_iat", "expected"),
        [(999, False), (1000, True), (1001, True)],
        ids=["issued-before", "same-second", "issued-after"],
    )
    async def test_compares_issued_at_with_invalidation_time(self, mock_redis, token_iat, expected):
        """失效时间之前签发的 Token 无效；同一秒内签发的新 Token 仍有效（iat 以秒为单位）"""
        mock_redis.get.return_value = "1000"

        assert await TokenInvalidator.is_token_valid("user-1", token_iat) is expected

    async def test_without_redis_rejects(self, no_redis):
        assert await TokenInvalidator.is_token_valid("user-1", 100) is False

    async def test_redis_error_rejects(self, mock_redis):
        """Redis 故障时无法确认，安全起见拒绝"""
        mock_redis.get.side_effect = aioredis.RedisError("down")

        assert await TokenInvalidator.is_token_valid("user-1", 100) is False
