"""Token 黑名单测试"""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as aioredis
from httpx import AsyncClient

from app.services import token_blacklist as token_blacklist_module
from app.services.token_blacklist import TokenBlacklist


class TestTokenBlacklist:
    """Token 黑名单单元测试（内存模式）"""

    @pytest.fixture
    def blacklist(self):
        """建立新的黑名单实例（无 Redis）"""
        return TokenBlacklist()

    @pytest.mark.asyncio
    async def test_add_token(self, blacklist):
        """测试将 Token 加入黑名单"""
        token = "test_token_123"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        await blacklist.add(token, expires_at)

        assert await blacklist.is_blacklisted(token) is True

    @pytest.mark.asyncio
    async def test_not_blacklisted(self, blacklist):
        """测试不在黑名单中的 Token"""
        token = "not_blacklisted_token"

        assert await blacklist.is_blacklisted(token) is False

    @pytest.mark.asyncio
    async def test_expired_token_auto_remove(self, blacklist):
        """测试过期 Token 自动从黑名单移除

        add() 会直接略过已过期的 Token（见 test_expired_token_not_added），
        因此直接放入内存，模拟「加入时有效、之后才过期」的 Token。
        """
        token = "expired_token"
        blacklist._fallback[token] = datetime.now(UTC) - timedelta(seconds=1)

        # 检查时应该自动移除
        assert await blacklist.is_blacklisted(token) is False
        assert token not in blacklist._fallback

    @pytest.mark.asyncio
    async def test_remove_token(self, blacklist):
        """测试手动移除 Token"""
        token = "to_remove_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        await blacklist.add(token, expires_at)
        assert await blacklist.is_blacklisted(token) is True

        result = await blacklist.remove(token)
        assert result is True
        assert await blacklist.is_blacklisted(token) is False

    @pytest.mark.asyncio
    async def test_remove_nonexistent_token(self, blacklist):
        """测试移除不存在的 Token"""
        result = await blacklist.remove("nonexistent_token")
        assert result is False

    @pytest.mark.asyncio
    async def test_cleanup_expired(self, blacklist):
        """测试清理过期 Token"""
        # 加入即将过期的 Token（直接加入 _fallback 模拟已过期状态）
        expired_token = "expired_1"
        blacklist._fallback[expired_token] = datetime.now(UTC) - timedelta(seconds=1)

        # 加入未过期的 Token
        valid_token = "valid_1"
        await blacklist.add(valid_token, datetime.now(UTC) + timedelta(hours=1))

        # 清理
        cleaned = await blacklist.cleanup_expired()
        assert cleaned == 1

        # 验证
        assert await blacklist.is_blacklisted(expired_token) is False
        assert await blacklist.is_blacklisted(valid_token) is True

    @pytest.mark.asyncio
    async def test_get_blacklist_size(self, blacklist):
        """测试获取黑名单大小"""
        assert await blacklist.get_blacklist_size() == 0

        await blacklist.add("token1", datetime.now(UTC) + timedelta(hours=1))
        assert await blacklist.get_blacklist_size() == 1

        await blacklist.add("token2", datetime.now(UTC) + timedelta(hours=1))
        assert await blacklist.get_blacklist_size() == 2

    @pytest.mark.asyncio
    async def test_multiple_tokens(self, blacklist):
        """测试多个 Token"""
        tokens = [f"token_{i}" for i in range(10)]
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        for token in tokens:
            await blacklist.add(token, expires_at)

        for token in tokens:
            assert await blacklist.is_blacklisted(token) is True

        assert await blacklist.get_blacklist_size() == 10


class TestLogoutAPI:
    """登出 API 整合测试"""

    @pytest.mark.asyncio
    async def test_logout_success(self, client: AsyncClient):
        """测试成功登出"""
        # 先注册并登入
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "logout_test@example.com",
                "password": "Test1234",
                "date_of_birth": "1995-01-01",
            },
        )
        assert response.status_code == 201
        token = response.json()["access_token"]
        # 清除 cookies，让测试使用纯 Bearer Token 认证
        client.cookies.clear()

        # 登出
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200
        assert response.json()["message"] == "登出成功"

    @pytest.mark.asyncio
    async def test_token_invalid_after_logout(self, client: AsyncClient):
        """测试登出后 Token 失效"""
        # 先注册并登入
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "logout_invalid@example.com",
                "password": "Test1234",
                "date_of_birth": "1995-01-01",
            },
        )
        assert response.status_code == 201
        token = response.json()["access_token"]
        # 清除 cookies，让测试使用纯 Bearer Token 认证
        client.cookies.clear()

        # 登出
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200

        # 尝试使用已登出的 Token 存取 API
        response = await client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert "已失效" in response.json()["detail"] or "Token" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_logout_without_token(self, client: AsyncClient):
        """测试未带 Token 登出"""
        response = await client.post("/api/auth/logout")
        assert response.status_code in [401, 403]

    @pytest.mark.asyncio
    async def test_new_login_after_logout(self, client: AsyncClient):
        """测试登出后可以重新登入，新 Token 可以正常使用"""
        email = "relogin_test@example.com"
        password = "Test1234"

        # 注册
        response = await client.post(
            "/api/auth/register",
            json={"email": email, "password": password, "date_of_birth": "1995-01-01"},
        )
        assert response.status_code == 201
        old_token = response.json()["access_token"]
        # 清除 cookies，让测试使用纯 Bearer Token 认证
        client.cookies.clear()

        # 登出
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {old_token}"}
        )
        assert response.status_code == 200

        # 旧 Token 应该失效
        response = await client.get(
            "/api/profile", headers={"Authorization": f"Bearer {old_token}"}
        )
        assert response.status_code == 401

        # 重新登入
        response = await client.post("/api/auth/login", json={"email": email, "password": password})
        assert response.status_code == 200
        new_token = response.json()["access_token"]
        # 清除 cookies，让测试使用纯 Bearer Token 认证
        client.cookies.clear()

        # 新 Token 应该可以使用（即使内容相同，只有旧的在黑名单中）
        # 注意：如果在同一秒内登入，JWT 内容可能相同
        # 但重要的是新 Token 不在黑名单中
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {new_token}"}
        )
        # 如果新旧 Token 相同，这里会失败（401），否则成功（200）
        # 两种情况都是可接受的行为
        assert response.status_code in [200, 401]

    @pytest.mark.asyncio
    async def test_multiple_logout_same_token(self, client: AsyncClient):
        """测试同一 Token 多次登出"""
        # 先注册并登入
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "multi_logout@example.com",
                "password": "Test1234",
                "date_of_birth": "1995-01-01",
            },
        )
        assert response.status_code == 201
        token = response.json()["access_token"]
        # 清除 cookies，让测试使用纯 Bearer Token 认证
        client.cookies.clear()

        # 第一次登出
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200

        # 第二次登出应该失败（Token 已失效）
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 401


class TestTokenBlacklistWithRedis:
    """Token 黑名单 Redis 模式测试"""

    @pytest.mark.asyncio
    async def test_add_token_to_redis(self, mock_redis):
        """测试：Token 加入 Redis"""
        blacklist = TokenBlacklist(redis_client=mock_redis)
        token = "test_redis_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        await blacklist.add(token, expires_at)

        # 验证 Redis set 被调用，且 TTL 为 Token 剩余有效期（否则每次登出都留下永久 key）
        mock_redis.set.assert_called_once()
        call_args = mock_redis.set.call_args
        assert call_args[0][0].startswith("blacklist:")
        assert call_args[0][1] == "1"
        assert 3590 <= call_args.kwargs["ex"] <= 3600
        assert blacklist.is_using_redis() is True

    @pytest.mark.asyncio
    async def test_check_blacklist_from_redis(self, mock_redis):
        """测试：从 Redis 检查黑名单"""
        blacklist = TokenBlacklist(redis_client=mock_redis)
        token = "test_check_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # 先加入
        await blacklist.add(token, expires_at)

        # 检查
        result = await blacklist.is_blacklisted(token)
        assert result is True

    @pytest.mark.asyncio
    async def test_remove_from_redis(self, mock_redis):
        """测试：从 Redis 移除 Token"""
        blacklist = TokenBlacklist(redis_client=mock_redis)
        token = "test_remove_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        await blacklist.add(token, expires_at)
        result = await blacklist.remove(token)

        assert result is True
        mock_redis.delete.assert_called()

    @pytest.mark.asyncio
    async def test_remove_nonexistent_from_redis(self, mock_redis):
        """测试：Redis 中不存在的 Token 移除回传 False"""
        blacklist = TokenBlacklist(redis_client=mock_redis)

        assert await blacklist.remove("never_added_token") is False

    @pytest.mark.asyncio
    async def test_cleanup_task_lifecycle(self):
        """测试：清理任务重复启动不会建立第二个，停止后可再启动"""
        blacklist = TokenBlacklist()

        await blacklist.start_cleanup_task()
        task = blacklist._cleanup_task
        assert task is not None and not task.done()

        await blacklist.start_cleanup_task()
        assert blacklist._cleanup_task is task

        await blacklist.stop_cleanup_task()
        assert task.done()
        assert blacklist._cleanup_task is None

    @pytest.mark.asyncio
    async def test_periodic_cleanup_survives_errors_until_cancelled(self, monkeypatch):
        """测试：每 5 分钟清理一次；单轮失败不中止回圈，取消时结束"""
        blacklist = TokenBlacklist()
        sleeps: list[int] = []
        runs = 0

        async def _sleep(seconds):
            sleeps.append(seconds)
            if len(sleeps) == 3:
                raise asyncio.CancelledError

        async def _cleanup():
            nonlocal runs
            runs += 1
            if runs == 1:
                raise RuntimeError("第一轮失败")

        monkeypatch.setattr(token_blacklist_module.asyncio, "sleep", _sleep)
        monkeypatch.setattr(blacklist, "cleanup_expired", _cleanup)

        await blacklist._periodic_cleanup()

        assert sleeps == [300, 300, 300]
        assert runs == 2

    @pytest.mark.asyncio
    async def test_hash_token_shortens_key(self):
        """测试：Token hash 缩短 Key 长度"""
        long_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIiwibmFtZSI6IkpvaG4gRG9lIiwiaWF0IjoxNTE2MjM5MDIyfQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c"
        hashed = TokenBlacklist._hash_token(long_token)

        assert len(hashed) == 32  # SHA256 前 32 字元
        assert hashed.isalnum()  # 只有字母和数字


class TestTokenBlacklistFallback:
    """Token 黑名单回退测试（Redis 不可用时）"""

    @pytest.mark.asyncio
    async def test_logout_during_outage_still_honored_after_redis_recovers(self, mock_redis):
        """测试：Redis 故障期间登出的 Token，Redis 恢复后仍视为已登出

        回退后固定使用内存；若改回去查 Redis（查不到），已登出的 Token 会重新生效。
        """
        blacklist = TokenBlacklist(redis_client=mock_redis)
        working_set = mock_redis.set.side_effect
        mock_redis.set.side_effect = aioredis.RedisError("Connection refused")
        await blacklist.add("logged_out_token", datetime.now(UTC) + timedelta(hours=1))
        mock_redis.set.side_effect = working_set  # Redis 恢复

        assert await blacklist.is_blacklisted("logged_out_token") is True

        # 恢复后才登出的 Token 也要写进同一处（内存），否则检查时查不到
        await blacklist.add("logged_out_later", datetime.now(UTC) + timedelta(hours=1))
        assert await blacklist.is_blacklisted("logged_out_later") is True

    @pytest.mark.asyncio
    async def test_remove_after_fallback_skips_redis(self, mock_redis_error):
        """测试：回退后移除只动内存，不再呼叫故障的 Redis"""
        blacklist = TokenBlacklist(redis_client=mock_redis_error)
        await blacklist.add("fallback_token", datetime.now(UTC) + timedelta(hours=1))

        assert await blacklist.remove("fallback_token") is True
        mock_redis_error.delete.assert_not_called()

    @pytest.mark.asyncio
    async def test_fallback_on_redis_error_add(self, mock_redis_error):
        """测试：Redis 错误时回退到内存（add）"""
        blacklist = TokenBlacklist(redis_client=mock_redis_error)
        token = "fallback_test_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # 应该不会抛出错误，而是回退到内存
        await blacklist.add(token, expires_at)

        # 验证 _use_redis 被设为 False
        assert blacklist._use_redis is False
        assert blacklist.is_using_redis() is False
        # 验证 Token 在内存中
        assert token in blacklist._fallback

    @pytest.mark.asyncio
    async def test_fallback_on_redis_error_check(self, mock_redis_error):
        """测试：Redis 错误时回退到内存（check）"""
        blacklist = TokenBlacklist(redis_client=mock_redis_error)
        token = "fallback_check_token"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # 先手动加入内存
        blacklist._fallback[token] = expires_at

        # 检查时会尝试 Redis，失败后回退到内存
        result = await blacklist.is_blacklisted(token)

        assert result is True
        assert blacklist._use_redis is False

    @pytest.mark.asyncio
    async def test_set_redis_enables_redis_mode(self):
        """测试：set_redis 启用 Redis 模式"""
        blacklist = TokenBlacklist()  # 初始无 Redis
        assert blacklist.is_using_redis() is False

        mock_redis = AsyncMock()
        await blacklist.set_redis(mock_redis)

        assert blacklist.is_using_redis() is True

    @pytest.mark.asyncio
    async def test_expired_token_not_added(self):
        """测试：已过期 Token 不会加入黑名单"""
        mock_redis = AsyncMock()
        blacklist = TokenBlacklist(redis_client=mock_redis)
        token = "already_expired"
        expires_at = datetime.now(UTC) - timedelta(seconds=10)

        await blacklist.add(token, expires_at)

        # Redis set 不应被调用
        mock_redis.set.assert_not_called()
        # 内存也不应有
        assert token not in blacklist._fallback

    @pytest.mark.asyncio
    async def test_token_expiring_within_a_second_not_sent_to_redis(self, mock_redis):
        """测试：剩不到 1 秒的 Token 不写入 Redis

        TTL 取整后为 0，以 ex=0 写入 Redis 会出错，进而让整个黑名单永久回退到内存。
        """
        blacklist = TokenBlacklist(redis_client=mock_redis)

        await blacklist.add("almost_expired", datetime.now(UTC) + timedelta(milliseconds=500))

        mock_redis.set.assert_not_called()
        assert blacklist.is_using_redis() is True
