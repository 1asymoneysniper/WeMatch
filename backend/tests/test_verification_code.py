"""验证码存储测试"""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as aioredis

from app.services.verification_code import VerificationCodeStore


class TestVerificationCodeStore:
    """验证码存储单元测试（内存模式）"""

    @pytest.fixture
    def store(self):
        """建立新的验证码存储实例（无 Redis）"""
        return VerificationCodeStore(ttl_minutes=10)

    @pytest.mark.asyncio
    async def test_set_and_get_code(self, store):
        """测试设置和获取验证码"""
        email = "test@example.com"
        code = "123456"

        await store.set(email, code)
        result = await store.get(email)

        assert result == code

    @pytest.mark.asyncio
    async def test_get_nonexistent_code(self, store):
        """测试获取不存在的验证码"""
        result = await store.get("nonexistent@example.com")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_code(self, store):
        """测试删除验证码"""
        email = "delete@example.com"
        code = "654321"

        await store.set(email, code)
        assert await store.get(email) == code

        await store.delete(email)
        assert await store.get(email) is None

    @pytest.mark.asyncio
    async def test_email_case_insensitive(self, store):
        """测试 Email 大小写不敏感"""
        email_upper = "TEST@EXAMPLE.COM"
        email_lower = "test@example.com"
        code = "111222"

        await store.set(email_upper, code)

        # 用小写应该也能取到
        result = await store.get(email_lower)
        assert result == code

    @pytest.mark.asyncio
    async def test_overwrite_code(self, store):
        """测试覆盖旧验证码"""
        email = "overwrite@example.com"
        old_code = "111111"
        new_code = "222222"

        await store.set(email, old_code)
        await store.set(email, new_code)

        result = await store.get(email)
        assert result == new_code

    @pytest.mark.asyncio
    async def test_cleanup_expired(self, store):
        """测试清理过期验证码"""
        # 手动加入过期的验证码
        expired_email = "expired@example.com"
        store._fallback[expired_email] = ("123456", datetime.now(UTC) - timedelta(seconds=1))

        valid_email = "valid@example.com"
        await store.set(valid_email, "654321")

        cleaned = await store.cleanup_expired()
        assert cleaned == 1

        assert await store.get(expired_email) is None
        assert await store.get(valid_email) == "654321"


class TestVerificationCodeStoreWithRedis:
    """验证码存储 Redis 模式测试"""

    @pytest.mark.asyncio
    async def test_set_code_to_redis(self, mock_redis):
        """测试：验证码存入 Redis"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis)
        email = "redis_test@example.com"
        code = "123456"

        await store.set(email, code)

        # 验证 Redis set 被调用
        mock_redis.set.assert_called_once()
        call_args = mock_redis.set.call_args
        assert call_args.args[0] == f"verify:{email.lower()}"
        assert call_args.kwargs["ex"] == 600  # 10 分钟
        assert call_args.args[1] == code

    @pytest.mark.asyncio
    async def test_get_code_from_redis(self, mock_redis):
        """测试：从 Redis 获取验证码"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis)
        email = "redis_get@example.com"
        code = "654321"

        await store.set(email, code)
        result = await store.get(email)

        assert result == code
        assert store.is_using_redis() is True

    @pytest.mark.asyncio
    async def test_delete_from_redis(self, mock_redis):
        """测试：从 Redis 删除验证码"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis)
        email = "redis_delete@example.com"
        code = "111222"

        await store.set(email, code)
        await store.delete(email)

        mock_redis.delete.assert_called_with(f"verify:{email.lower()}")


class TestVerificationCodeStoreFallback:
    """验证码存储回退测试（Redis 不可用时）"""

    @pytest.mark.asyncio
    async def test_fallback_on_redis_error_set(self, mock_redis_error):
        """测试：Redis 错误时回退到内存（set）"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis_error)
        email = "fallback@example.com"
        code = "999888"

        # 应该不会抛出错误，而是回退到内存
        await store.set(email, code)

        # 验证 _use_redis 被设为 False
        assert store._use_redis is False
        # 验证码在内存中
        assert email.lower() in store._fallback

    @pytest.mark.asyncio
    async def test_delete_after_fallback_skips_redis(self, mock_redis_error):
        """测试：回退后删除只动内存，不再呼叫故障的 Redis"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis_error)
        await store.set("fallback@example.com", "999888")

        await store.delete("fallback@example.com")

        assert await store.get("fallback@example.com") is None
        mock_redis_error.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_fallback_on_redis_error_get(self, mock_redis_error):
        """测试：Redis 错误时回退到内存（get）"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis_error)
        email = "fallback_get@example.com"
        code = "777666"

        # 先手动加入内存
        store._fallback[email.lower()] = (code, datetime.now(UTC) + timedelta(minutes=10))

        # 获取时会尝试 Redis，失败后回退到内存
        result = await store.get(email)

        assert result == code
        assert store._use_redis is False

    @pytest.mark.asyncio
    async def test_memory_code_still_readable_after_redis_recovers(self, mock_redis):
        """测试：Redis 故障时存进内存的验证码，Redis 恢复后仍读得到

        回退后固定使用内存；若改回去 Redis 读，会找不到验证码而让用户验证失败。
        """
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis)
        working_set = mock_redis.set.side_effect
        mock_redis.set.side_effect = aioredis.RedisError("Connection refused")
        await store.set("flaky@example.com", "123456")
        mock_redis.set.side_effect = working_set  # Redis 恢复

        assert store.is_using_redis() is False
        assert await store.get("flaky@example.com") == "123456"

        # 重寄验证码：仍写入内存（若改写 Redis，get 读内存会拿到旧码）
        await store.set("flaky@example.com", "654321")
        assert await store.get("flaky@example.com") == "654321"

    @pytest.mark.asyncio
    async def test_set_redis_enables_redis_mode(self):
        """测试：set_redis 启用 Redis 模式"""
        store = VerificationCodeStore(ttl_minutes=10)  # 初始无 Redis
        assert store.is_using_redis() is False

        mock_redis = AsyncMock()
        await store.set_redis(mock_redis)

        assert store.is_using_redis() is True

    @pytest.mark.asyncio
    async def test_delete_clears_both_redis_and_memory(self, mock_redis):
        """测试：删除同时清除 Redis 和内存"""
        store = VerificationCodeStore(ttl_minutes=10, redis_client=mock_redis)
        email = "both_delete@example.com"
        code = "555444"

        # 先加入 Redis
        await store.set(email, code)
        # 手动加入内存
        store._fallback[email.lower()] = (code, datetime.now(UTC) + timedelta(minutes=10))

        await store.delete(email)

        # 两边都应该被清除
        mock_redis.delete.assert_called()
        assert email.lower() not in store._fallback
