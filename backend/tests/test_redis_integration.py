"""Redis 整合测试

需要实际 Redis 服务运行。
使用 pytest 标记：@pytest.mark.integration

执行方式：
    pytest tests/test_redis_integration.py -v -m integration

注意：这些测试需要 Redis 服务运行在 localhost:6379（连不上时整个测试 skip）
"""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest
import redis.asyncio as aioredis
from httpx import AsyncClient

from app.core.config import settings
from app.services.content_moderation import ContentModerationService
from app.services.token_blacklist import TokenBlacklist
from app.services.verification_code import VerificationCodeStore

# 标记所有测试为整合测试
pytestmark = pytest.mark.integration


@pytest.fixture
async def real_redis():
    """每个测试独立的 Redis 连线

    不共用全域连线池：池中连线绑定建立时的 event loop，跨测试重用会
    Event loop is closed。只有连不上 Redis 时才 skip；断言失败必须照常失败
    （原本整段包在 except Exception: skip 内，断言失败也被当成「Redis 不可用」跳过）。
    """
    client = aioredis.from_url(settings.REDIS_URL, decode_responses=True)
    try:
        await client.ping()
    except (aioredis.ConnectionError, OSError) as e:
        await client.aclose()
        pytest.skip(f"Redis 不可用: {e}")
    yield client
    await client.aclose()


class TestRedisConnection:
    """Redis 连线测试"""

    @pytest.mark.asyncio
    async def test_redis_ping(self, real_redis):
        """测试 Redis 连线 - ping"""
        assert await real_redis.ping() is True


class TestTokenBlacklistRedisIntegration:
    """Token 黑名单 Redis 整合测试"""

    @pytest.mark.asyncio
    async def test_add_and_check_real_redis(self, real_redis):
        """测试：使用真实 Redis 的 Token 黑名单操作"""
        blacklist = TokenBlacklist(redis_client=real_redis)

        token = f"integration_test_token_{datetime.now().timestamp()}"
        expires_at = datetime.now(UTC) + timedelta(minutes=1)

        # 加入黑名单
        await blacklist.add(token, expires_at)

        # 验证在黑名单中（且确实写进 Redis，而非回退到内存）
        assert await blacklist.is_blacklisted(token) is True
        assert blacklist.is_using_redis() is True

        # 清理
        assert await blacklist.remove(token) is True
        assert await blacklist.is_blacklisted(token) is False

    @pytest.mark.asyncio
    async def test_redis_ttl_works(self, real_redis):
        """测试：Redis TTL 自动过期"""
        blacklist = TokenBlacklist(redis_client=real_redis)

        token = f"ttl_test_token_{datetime.now().timestamp()}"
        # 设置 2 秒后过期
        expires_at = datetime.now(UTC) + timedelta(seconds=2)

        await blacklist.add(token, expires_at)

        # 立即检查应该在黑名单中
        assert await blacklist.is_blacklisted(token) is True

        # 等待过期
        await asyncio.sleep(3)

        # 过期后应该不在黑名单中
        assert await blacklist.is_blacklisted(token) is False


class TestVerificationCodeRedisIntegration:
    """验证码存储 Redis 整合测试"""

    @pytest.mark.asyncio
    async def test_set_and_get_real_redis(self, real_redis):
        """测试：使用真实 Redis 的验证码操作"""
        store = VerificationCodeStore(ttl_minutes=1, redis_client=real_redis)

        email = f"integration_{datetime.now().timestamp()}@test.com"
        code = "123456"

        # 设置验证码
        await store.set(email, code)

        # 获取验证码（且确实存在 Redis，TTL 为 1 分钟）
        assert await store.get(email) == code
        assert 0 < await real_redis.ttl(f"verify:{email}") <= 60

        # 删除验证码
        await store.delete(email)
        assert await store.get(email) is None


class TestContentModerationRedisIntegration:
    """内容审核快取 Redis 整合测试"""

    @pytest.mark.asyncio
    async def test_cache_to_redis(self, test_db, real_redis, monkeypatch):
        """测试：敏感词快取到 Redis"""
        # 测试后还原 class 层级的 Redis 状态（否则后续测试会沿用这条已关闭的连线）
        monkeypatch.setattr(ContentModerationService, "_redis", None)
        monkeypatch.setattr(ContentModerationService, "_use_redis", False)
        await ContentModerationService.set_redis(real_redis)

        # 清除快取
        await ContentModerationService.clear_cache()

        # 载入敏感词（会触发快取）
        await ContentModerationService._load_sensitive_words(test_db)

        # 验证快取到 Redis
        assert await real_redis.get("moderation:words") is not None

        # 清理
        await ContentModerationService.clear_cache()


class TestLogoutEndToEnd:
    """登出端到端测试（使用 Redis）"""

    @pytest.mark.asyncio
    async def test_logout_with_redis(self, client: AsyncClient, real_redis):
        """端到端测试：登出后 Token 失效（使用 Redis）"""
        # 注册并登入
        email = f"e2e_redis_{datetime.now().timestamp()}@test.com"
        response = await client.post(
            "/api/auth/register",
            json={"email": email, "password": "Test1234", "date_of_birth": "1995-01-01"},
        )
        assert response.status_code == 201, response.text

        token = response.json()["access_token"]
        # 清除 Cookie，确保使用 Bearer Token 认证（避免 CSRF 验证）
        client.cookies.clear()

        # 登出
        response = await client.post(
            "/api/auth/logout", headers={"Authorization": f"Bearer {token}"}
        )
        assert response.status_code == 200

        # 黑名单确实写进 Redis
        assert await real_redis.exists(f"blacklist:{TokenBlacklist._hash_token(token)}") == 1

        # 验证 Token 已失效
        response = await client.get("/api/profile", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
