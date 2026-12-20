"""全域 IP 速率限制测试

验证 slowapi 整合：
- 全域限制（application-level，所有端点共用 per-IP 计数）
- 认证端点独立的更严格限制（登入/注册 10 次/5 分钟）
- /health 豁免
- 429 回应格式与 headers

Note:
    conftest 的 client fixture 预设停用速率限制，
    此处透过 rate_limited_client fixture 启用并于前后重置计数。
"""

import pytest_asyncio
from httpx import AsyncClient

from app.core.config import settings
from app.core.rate_limit import limiter

# 解析设定中的全域上限（"60/minute" -> 60），测试与设定保持同步
GLOBAL_LIMIT = int(settings.RATE_LIMIT_GLOBAL.split("/")[0])
AUTH_LIMIT = int(settings.RATE_LIMIT_AUTH.split("/")[0])


@pytest_asyncio.fixture
async def rate_limited_client(client: AsyncClient):
    """启用速率限制的测试 Client（前后重置计数，避免测试间与跨次执行污染）"""
    limiter.reset()
    limiter.enabled = True
    yield client
    limiter.enabled = False
    limiter.reset()


class TestGlobalRateLimit:
    """全域 per-IP 限制（所有端点共用计数）"""

    async def test_response_contains_rate_limit_headers(self, rate_limited_client: AsyncClient):
        """正常请求回应带有 X-RateLimit-* headers"""
        response = await rate_limited_client.get("/")

        assert response.status_code == 200
        assert response.headers["X-RateLimit-Limit"] == str(GLOBAL_LIMIT)
        assert int(response.headers["X-RateLimit-Remaining"]) == GLOBAL_LIMIT - 1

    async def test_exceeding_global_limit_returns_429(self, rate_limited_client: AsyncClient):
        """超过全域限制回传 429，且计数跨端点共用"""
        for _ in range(GLOBAL_LIMIT - 1):
            response = await rate_limited_client.get("/")
            assert response.status_code == 200

        # 第 60 次改打 /openapi.json：不同端点共用同一组计数，仍可成功
        response = await rate_limited_client.get("/openapi.json")
        assert response.status_code == 200

        # 第 61 次：超限，无论打哪个端点都被拒绝
        response = await rate_limited_client.get("/")
        assert response.status_code == 429
        assert response.json() == {"detail": "请求过于频繁，请稍后再试"}
        assert "Retry-After" in response.headers
        assert response.headers["X-RateLimit-Remaining"] == "0"

    async def test_health_check_is_exempt(self, rate_limited_client: AsyncClient):
        """/health 豁免：即使全域计数已耗尽仍可存取（供监控轮询）"""
        for _ in range(GLOBAL_LIMIT):
            await rate_limited_client.get("/")

        # 全域计数已满，一般端点被拒绝
        response = await rate_limited_client.get("/")
        assert response.status_code == 429

        # /health 不受影响
        response = await rate_limited_client.get("/health")
        assert response.status_code == 200


class TestAuthRateLimit:
    """认证端点独立限制（10 次/5 分钟 per IP，与 email-based LoginLimiter 互补）"""

    async def test_login_rate_limit(self, rate_limited_client: AsyncClient):
        """登入超过 IP 限制回传 429（使用不同 email 避开 email-based 锁定）"""
        for i in range(AUTH_LIMIT):
            response = await rate_limited_client.post(
                "/api/auth/login",
                json={"email": f"rl-test-{i}@example.com", "password": "Wrong1234!"},
            )
            # 未超限前：帐号不存在 -> 401（而非 429）
            assert response.status_code == 401

        response = await rate_limited_client.post(
            "/api/auth/login",
            json={"email": "rl-test-last@example.com", "password": "Wrong1234!"},
        )
        assert response.status_code == 429
        assert response.json() == {"detail": "请求过于频繁，请稍后再试"}

    async def test_register_rate_limit(self, rate_limited_client: AsyncClient):
        """注册超过 IP 限制回传 429（使用未满 18 岁资料，不实际建立帐号）"""
        payload = {
            "email": "minor@example.com",
            "password": "Test1234!",
            "date_of_birth": "2015-01-01",
        }
        for _ in range(AUTH_LIMIT):
            response = await rate_limited_client.post("/api/auth/register", json=payload)
            assert response.status_code == 400  # 年龄验证失败，但已计入限制

        response = await rate_limited_client.post("/api/auth/register", json=payload)
        assert response.status_code == 429

    async def test_auth_limit_independent_from_global(self, rate_limited_client: AsyncClient):
        """认证端点由装饰器独立计数，不消耗全域额度"""
        response = await rate_limited_client.post(
            "/api/auth/login",
            json={"email": "independent@example.com", "password": "Wrong1234!"},
        )
        assert response.status_code == 401

        # 全域计数未被登入请求消耗
        response = await rate_limited_client.get("/")
        assert int(response.headers["X-RateLimit-Remaining"]) == GLOBAL_LIMIT - 1


class TestRateLimitDisabled:
    """停用时不限制（conftest 预设行为，其余测试依赖此特性）"""

    async def test_disabled_limiter_allows_unlimited_requests(self, client: AsyncClient):
        for _ in range(GLOBAL_LIMIT + 5):
            response = await client.get("/")
            assert response.status_code == 200
        assert "X-RateLimit-Limit" not in response.headers
